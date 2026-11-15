import uuid
from typing import Optional, Set
from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin
from fastapi_users.authentication import (
    AuthenticationBackend,
    BearerTransport,
    JWTStrategy,
)
from fastapi_users.db import SQLAlchemyUserDatabase
from db import User, get_user_db

SECRET = "CHANGE_ME_TO_A_RANDOM_SECRET"

# Хранилище для отозванных токенов (MVP-версия, в памяти)
revoked_tokens: Set[str] = set()

class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def on_after_register(self, user: User, request: Optional[Request] = None):
        print(f"User {user.id} has registered.")

    # Метод для проверки текущего пароля (для пункта 7)
    async def validate_password(self, password: str, user: User) -> None:
        # Вызываем базовую валидацию (длина и т.д.)
        await super().validate_password(password, user)
        # Дополнительно можно проверять, чтобы новый пароль не совпадал со старым
        # Но для этого нужен доступ к хешу, поэтому просто оставим базовую логику.

async def get_user_manager(user_db: SQLAlchemyUserDatabase = Depends(get_user_db)):
    yield UserManager(user_db)

class BearerResponseWithRefresh(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

def get_access_strategy() -> JWTStrategy:
    return JWTStrategy(secret=SECRET, lifetime_seconds=3600)

def get_refresh_strategy() -> JWTStrategy:
    return JWTStrategy(secret=SECRET, lifetime_seconds=86400 * 30)

class BearerTransportWithRefresh(BearerTransport):
    async def get_login_response(self, token: str, refresh_token: str) -> JSONResponse:
        return JSONResponse(
            BearerResponseWithRefresh(
                access_token=token,
                refresh_token=refresh_token,
            ).dict()
        )

class AuthenticationBackendWithRefresh(AuthenticationBackend):
    def __init__(self, name, transport, get_strategy, get_refresh_strategy):
        super().__init__(name, transport, get_strategy)
        self.get_refresh_strategy = get_refresh_strategy

    async def login(self, strategy, user) -> JSONResponse:
        access_token = await strategy.write_token(user)
        refresh_strategy = self.get_refresh_strategy()
        refresh_token = await refresh_strategy.write_token(user)
        return await self.transport.get_login_response(access_token, refresh_token)

bearer_transport = BearerTransportWithRefresh(tokenUrl="auth/jwt/login")

auth_backend = AuthenticationBackendWithRefresh(
    name="jwt",
    transport=bearer_transport,
    get_strategy=get_access_strategy,
    get_refresh_strategy=get_refresh_strategy,
)

fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [auth_backend])
current_active_user = fastapi_users.current_user(active=True)