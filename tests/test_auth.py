import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch, AsyncMock
from datetime import datetime, timedelta

from api.main import app
from api import schemas
from api.routes import auth as auth_routes
from core.repositories import UserRepository
from core.schemas import User
from api import auth

@pytest.fixture
def client():
    return TestClient(app)

@pytest.fixture
def mock_user_repo():
    return MagicMock(spec=UserRepository)

@pytest.fixture
def mock_user():
    return User(
        id=1,
        username="testuser",
        email="test@test.com",
        is_active=True,
        is_verified=True,
        created_at=datetime.now(),
        updated_at=datetime.now(),
        last_login_at=None,
        roles=[],
        permissions=[]
    )

@pytest.mark.asyncio
async def test_exchange_discord_code(client, mock_user_repo, mock_user):
    # Arrange
    code = "test_code"
    discord_token_data = {"access_token": "discord_access_token"}
    discord_user_info = {"id": "12345", "username": "discord_user", "email": "discord@test.com"}

    app.dependency_overrides[auth_routes.get_user_repo] = lambda: mock_user_repo

    with patch('api.routes.auth.discord_auth.exchange_code_for_token', new_callable=AsyncMock) as mock_exchange, \
         patch('api.routes.auth.discord_auth.get_discord_user_info', new_callable=AsyncMock) as mock_get_user, \
         patch('api.routes.auth.auth.create_access_token') as mock_create_token:

        mock_exchange.return_value = discord_token_data
        mock_get_user.return_value = discord_user_info
        mock_user_repo.get_user_by_discord_id.return_value = mock_user
        mock_create_token.return_value = "test_app_access_token"
        with patch('api.routes.auth.auth.create_refresh_token') as mock_create_refresh_token:
            mock_create_refresh_token.return_value = "test_app_refresh_token"

            # Act
            response = client.post("/auth/discord/exchange-code", json={"code": code})

            # Assert
            assert response.status_code == 200
            response_data = response.json()
            assert response_data['access_token'] == "test_app_access_token"
            assert response_data['refresh_token'] == "test_app_refresh_token"
            assert response_data['token_type'] == "bearer"
            assert response_data['user']['username'] == "testuser"

            mock_exchange.assert_awaited_once_with(code)
            mock_get_user.assert_awaited_once_with("discord_access_token")
            mock_user_repo.get_user_by_discord_id.assert_called_once_with("12345")
            mock_create_token.assert_called_once()
            mock_create_refresh_token.assert_called_once()

    app.dependency_overrides = {}


def test_refresh_access_token(client, mock_user_repo, mock_user):
    # Arrange
    app.dependency_overrides[auth.get_current_user_from_refresh_token] = lambda: mock_user
    app.dependency_overrides[auth_routes.get_user_repo] = lambda: mock_user_repo

    mock_user_repo.get_user_by_id.return_value = mock_user

    with patch('api.routes.auth.auth.create_access_token') as mock_create_token, \
         patch('api.routes.auth.auth.create_refresh_token') as mock_create_refresh_token:
        mock_create_token.return_value = "new_access_token"
        mock_create_refresh_token.return_value = "new_refresh_token"

        # Act
        response = client.post("/token/refresh")

        # Assert
        assert response.status_code == 200
        response_data = response.json()
        assert response_data['access_token'] == "new_access_token"
        assert response_data['refresh_token'] == "new_refresh_token"
        assert response_data['token_type'] == "bearer"
        assert response_data['user']['username'] == "testuser"

        mock_user_repo.get_user_by_id.assert_called_once_with(mock_user.id)
        mock_create_token.assert_called_once()
        mock_create_refresh_token.assert_called_once()

    app.dependency_overrides = {}


def test_get_current_session_user_returns_latest_permissions(client, mock_user_repo, mock_user):
    mock_user.permissions = ["approval:read", "approval:create"]
    mock_user_repo.get_user_by_id.return_value = mock_user
    app.dependency_overrides[auth_routes.get_user_repo] = lambda: mock_user_repo
    access_token = auth.create_access_token(data={"sub": str(mock_user.id)})

    try:
        response = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    finally:
        app.dependency_overrides.pop(auth_routes.get_user_repo, None)

    assert response.status_code == 200
    mock_user_repo.get_user_by_id.assert_called_once_with(mock_user.id)
    assert response.json()["id"] == mock_user.id
    assert response.json()["permissions"] == ["approval:read", "approval:create"]
