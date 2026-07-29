import pytest
from unittest.mock import AsyncMock

from app.models import User
from app.schemas import UserCreate
from app.services.auth import login_user


@pytest.mark.asyncio
async def test_login_user_returns_token_for_valid_credentials(monkeypatch):
    user = User(id="11111111-1111-1111-1111-111111111111", email="demo@example.com")
    user.password_hash = "$2b$12$Z3bQx9/6w3jvQ4Q6sP2M3e0Q6mP4C6r8xHh9Q3YxZ9vW6z4P7k6O"

    class FakeDB:
        async def scalar(self, *_args, **_kwargs):
            return user

    async def fake_verify_password(password, hashed):
        return password == "secret"

    monkeypatch.setattr("app.services.auth.verify_password", fake_verify_password)
    monkeypatch.setattr("app.services.auth.create_access_token", lambda sub: "token")

    result = await login_user(db=FakeDB(), email="demo@example.com", password="secret")

    assert result == {"access_token": "token", "token_type": "bearer"}
