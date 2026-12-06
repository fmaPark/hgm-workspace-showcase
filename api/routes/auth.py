import secrets

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import RedirectResponse
from dataclasses import asdict
from sqlalchemy.orm import Session

from api import schemas, auth, discord_auth
from core import get_user_repo
from core.persistence.database import get_db
from core.persistence.registration_repo import PostgresRegistrationRepository
from core.persistence.models import RegistrationStatus
from core.repositories import UserRepository

import os
from dotenv import load_dotenv

load_dotenv()

router = APIRouter()
FRONTEND_BASE_URL = os.getenv("FRONTEND_BASE_URL")


OAUTH_STATE_COOKIE = "discord_oauth_state"
OAUTH_STATE_MAX_AGE_SECONDS = 10 * 60


def _set_oauth_state_cookie(response: Response, state: str) -> None:
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        state,
        max_age=OAUTH_STATE_MAX_AGE_SECONDS,
        httponly=True,
        # 디스코드에서 돌아오는 top-level 이동에도 실려야 하므로 lax.
        samesite="lax",
        secure=discord_auth.ENV != "dev",
        path="/",
    )


@router.get("/login/discord")
async def login_discord():
    """Redirects the user to Discord for authentication."""
    state = discord_auth.generate_oauth_state()
    response = RedirectResponse(url=discord_auth.get_discord_auth_url(state=state))
    _set_oauth_state_cookie(response, state)
    return response


@router.get("/auth/discord/callback")
async def auth_discord_callback(
    code: str,
    state: str | None = None,
    discord_oauth_state: str | None = Cookie(default=None),
):
    """
    Discord OAuth callback endpoint.
    Redirects the received code to the frontend's exchange page.
    """
    frontend_exchange_path = "/auth/callback"

    # state 미검증이면 제3자가 자기 코드로 남의 브라우저에 흐름을 심을 수 있다.
    if not state or not discord_oauth_state or not secrets.compare_digest(state, discord_oauth_state):
        return RedirectResponse(url=f"{FRONTEND_BASE_URL}/login?error=invalid_oauth_state")

    response = RedirectResponse(url=f"{FRONTEND_BASE_URL}{frontend_exchange_path}?code={code}")
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/")
    return response


@router.post("/auth/discord/exchange-code", response_model=schemas.DiscordAuthResult)
async def exchange_discord_code(
    request: schemas.DiscordCodeExchangeRequest,
    user_repo: UserRepository = Depends(get_user_repo),
    db: Session = Depends(get_db),
):
    """디스코드 코드를 교환하고 가입 상태에 따라 분기한다.

    가입 완료면 서비스 토큰을, 미가입·신청중이면 가입 티켓을 돌려준다.
    미가입을 401로 막으면 신규 가입 자체가 불가능해진다.
    """
    code = request.code

    try:
        token_data = await discord_auth.exchange_code_for_token(code)
    except HTTPException as e:
        raise HTTPException(status_code=e.status_code, detail=f"Failed to get token from Discord: {e.detail}")

    access_token = token_data.get("access_token")
    if not access_token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Discord did not return an access token.")

    try:
        discord_user_info = await discord_auth.get_discord_user_info(access_token)
    except HTTPException as e:
        raise HTTPException(status_code=e.status_code, detail=f"Failed to get user info from Discord: {e.detail}")

    discord_id = discord_user_info.get("id")
    if not discord_id:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not fetch Discord user ID.")

    user = user_repo.get_user_by_discord_id(discord_id)
    if user:
        app_access_token = auth.create_access_token(data={"sub": str(user.id)})
        app_refresh_token = auth.create_refresh_token(data={"sub": str(user.id)})
        return schemas.DiscordAuthResult(
            state=schemas.RegistrationState.REGISTERED,
            access_token=app_access_token,
            refresh_token=app_refresh_token,
            token_type="bearer",
            user=schemas.User.model_validate(asdict(user)),
        )

    # 탈퇴 회원은 discord_id가 지워져 여기로 오고, 과거 신청서도 WITHDRAWN이라
    # 아래 조회에 걸리지 않는다. 결과적으로 미가입으로 판정되어 재가입이 열린다.
    application = PostgresRegistrationRepository(db).find_latest_by_discord_id(discord_id)
    state = (
        schemas.RegistrationState.APPLICANT
        if application is not None and application.status == RegistrationStatus.UNDER_REVIEW
        else schemas.RegistrationState.NEW
    )

    return schemas.DiscordAuthResult(
        state=state,
        registration_ticket=auth.create_registration_ticket(
            discord_id=str(discord_id),
            discord_email=discord_user_info.get("email"),
        ),
    )


@router.post("/token/refresh", response_model=schemas.LoginResponse, openapi_extra={"security": [{"bearerAuth": []}]})
def refresh_access_token(current_user: schemas.User = Depends(auth.get_current_user_from_refresh_token), user_repo: UserRepository = Depends(get_user_repo)):
    user = user_repo.get_user_by_id(current_user.id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = auth.create_access_token(data={"sub": str(user.id)})
    refresh_token = auth.create_refresh_token(data={"sub": str(user.id)})
    return {"access_token": access_token, "refresh_token": refresh_token, "token_type": "bearer", "user": schemas.User.model_validate(asdict(user))}


@router.get(
    "/auth/me",
    response_model=schemas.User,
    openapi_extra={"security": [{"bearerAuth": []}]},
)
def get_current_session_user(
    current_user: schemas.User = Depends(auth.get_current_active_user),
):
    """현재 DB 상태에서 다시 계산된 사용자·역할·권한을 반환한다."""
    return current_user
