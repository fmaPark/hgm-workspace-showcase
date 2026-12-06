"""JWT 발급·검증과 현재 사용자 인증 의존성. 기능별 접근 정책은 포함하지 않는다."""

from datetime import datetime, timedelta, timezone
from typing import NamedTuple, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from dotenv import load_dotenv
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# from utils.db_manager import PostgresUserRepository
from core import get_user_repo
from api import schemas

load_dotenv()

# --- 설정 ---
SECRET_KEY = os.getenv("MY_API_KEY")  # 매우 중요! 실제로는 .env 파일에서 읽어오세요.
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 120
REFRESH_TOKEN_EXPIRE_MINUTES = 14 * 24 * 60
ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"
REGISTRATION_TOKEN_TYPE = "registration"
REGISTRATION_TICKET_EXPIRE_MINUTES = 30

if SECRET_KEY is None:
    raise ValueError("SECRET_KEY 환경 변수가 설정되지 않았습니다.")

bearer_scheme = HTTPBearer()


# --- 함수 ---
def _credentials_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def create_token(data: dict, token_type: str, expires_delta: timedelta) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + expires_delta
    to_encode.update({"exp": expire, "token_type": token_type})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    expires_delta = expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return create_token(data=data, token_type=ACCESS_TOKEN_TYPE, expires_delta=expires_delta)


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    expires_delta = expires_delta or timedelta(minutes=REFRESH_TOKEN_EXPIRE_MINUTES)
    return create_token(data=data, token_type=REFRESH_TOKEN_TYPE, expires_delta=expires_delta)


def create_registration_ticket(discord_id: str, discord_email: Optional[str] = None) -> str:
    """가입 신청 전용 단기 티켓.

    OAuth로 확인한 discord_id를 서명해 전달한다. 신청 API는 이 티켓에서만
    discord_id를 꺼내므로 클라이언트가 남의 discord_id로 신청할 수 없다.
    """
    return create_token(
        data={"sub": discord_id, "email": discord_email},
        token_type=REGISTRATION_TOKEN_TYPE,
        expires_delta=timedelta(minutes=REGISTRATION_TICKET_EXPIRE_MINUTES),
    )


def decode_token(token: str, expected_token_type: str) -> dict:
    credentials_exception = _credentials_exception()
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise credentials_exception

    subject: str = payload.get("sub")
    token_type: str = payload.get("token_type")
    if subject is None or token_type != expected_token_type:
        raise credentials_exception
    return payload


def _get_user_from_token(token: str, expected_token_type: str, user_repo) -> schemas.User:
    payload = decode_token(token, expected_token_type=expected_token_type)
    # sub는 고유한 user id다. username은 동명이인(수동 등록 회원)이 있을 수 있어 식별자로 쓰지 않는다.
    # sub가 username이던 구버전 토큰은 int 변환에 실패하므로 401로 처리해 재로그인을 유도한다.
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        raise _credentials_exception()
    user_db = user_repo.get_user_by_id(user_id)
    if user_db is None:
        raise _credentials_exception()
    return schemas.User.model_validate(user_db)


# --- 의존성 (API 엔드포인트 보호용) ---
async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme), user_repo=Depends(get_user_repo)) -> schemas.User:  # repo 주입
    return _get_user_from_token(credentials.credentials, ACCESS_TOKEN_TYPE, user_repo)


async def get_current_user_from_refresh_token(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme), user_repo=Depends(get_user_repo)) -> schemas.User:
    return _get_user_from_token(credentials.credentials, REFRESH_TOKEN_TYPE, user_repo)


class RegistrationTicket(NamedTuple):
    discord_id: str
    discord_email: Optional[str]


async def require_registration_ticket(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> RegistrationTicket:
    """가입 티켓을 검증한다.

    아직 users 행이 없는 신청자용이라 _get_user_from_token(유저 조회 포함)을 쓰지 않는다.
    """
    payload = decode_token(credentials.credentials, expected_token_type=REGISTRATION_TOKEN_TYPE)
    return RegistrationTicket(discord_id=str(payload["sub"]), discord_email=payload.get("email"))


# (선택) 활성 사용자인지 확인하는 의존성
async def get_current_active_user(current_user: schemas.User = Depends(get_current_user)):
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user
