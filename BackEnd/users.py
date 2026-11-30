import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, Request, status
from fastapi.responses import JSONResponse
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin, exceptions
from fastapi_users.authentication import AuthenticationBackend, BearerTransport, JWTStrategy
from fastapi_users.db import SQLAlchemyUserDatabase
from fastapi_users.jwt import generate_jwt

from db import User, get_user_db
from schemas import BearerResponseWithRefresh

load_dotenv(Path(__file__).resolve().parent / ".env")
SECRET = os.environ.get("JWT_SECRET", "")
REFRESH_SECRET = os.environ.get("JWT_REFRESH_SECRET", "")
if len(SECRET) < 32 or len(REFRESH_SECRET) < 32 or SECRET == REFRESH_SECRET:
    raise RuntimeError("Configure two distinct JWT secrets in backend/.env")

# Только для локального MVP: отзыв access-токенов в памяти процесса.
revoked_tokens: set[str] = set()


class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def validate_password(self, password: str, user) -> None:
        if len(password) < 8:
            raise exceptions.InvalidPasswordException(reason="Password must contain at least 8 characters")

    async def on_after_register(self, user: User, request: Request | None = None):
        print(f"User {user.id} has registered.")


async def get_user_manager(user_db: SQLAlchemyUserDatabase = Depends(get_user_db)):
    yield UserManager(user_db)


class AccessJWTStrategy(JWTStrategy):
    async def write_token(self, user: User) -> str:
        # jti делает токены разных входов уникальными.
        return generate_jwt(
            {"sub": str(user.id), "aud": self.token_audience, "jti": str(uuid.uuid4())},
            self.encode_key,
            self.lifetime_seconds,
            algorithm=self.algorithm,
        )

    async def read_token(self, token, user_manager):
        if token is None or token in revoked_tokens:
            return None
        return await super().read_token(token, user_manager)

    async def destroy_token(self, token: str, user: User) -> None:
        revoked_tokens.add(token)


def get_access_strategy() -> AccessJWTStrategy:
    return AccessJWTStrategy(secret=SECRET, lifetime_seconds=3600, token_audience=["gocase:access"])


def get_refresh_strategy() -> JWTStrategy:
    return JWTStrategy(secret=REFRESH_SECRET, lifetime_seconds=86400 * 30, token_audience=["gocase:refresh"])


class BearerTransportWithRefresh(BearerTransport):
    @staticmethod
    def get_openapi_login_responses_success():
        return {status.HTTP_200_OK: {"model": BearerResponseWithRefresh}}


class AuthenticationBackendWithRefresh(AuthenticationBackend):
    async def login(self, strategy, user: User):
        access_token = await strategy.write_token(user)
        refresh_token = await get_refresh_strategy().write_token(user)
        return JSONResponse(
            BearerResponseWithRefresh(access_token=access_token, refresh_token=refresh_token).model_dump()
        )


bearer_transport = BearerTransportWithRefresh(tokenUrl="auth/jwt/login")
auth_backend = AuthenticationBackendWithRefresh(
    name="jwt", transport=bearer_transport, get_strategy=get_access_strategy
)
fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [auth_backend])
current_active_user = fastapi_users.current_user(active=True)
