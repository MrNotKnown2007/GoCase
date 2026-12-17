import hashlib
import os
import time
import uuid
from pathlib import Path

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin, exceptions
from fastapi_users.authentication import AuthenticationBackend, BearerTransport, JWTStrategy
from fastapi_users.db import SQLAlchemyUserDatabase
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from db import AuthSession, User, get_async_session, get_user_db
from schemas import BearerResponseWithRefresh

load_dotenv(Path(__file__).resolve().parent / ".env")
SECRET = os.environ.get("JWT_SECRET", "")
REFRESH_SECRET = os.environ.get("JWT_REFRESH_SECRET", "")
if len(SECRET) < 32 or len(REFRESH_SECRET) < 32 or SECRET == REFRESH_SECRET:
    raise RuntimeError("Configure two distinct JWT secrets in BackEnd/.env")

ACCESS_TTL = 3600
SESSION_TTL = 30 * 86400
ACCESS_AUD = "gocase:access"
REFRESH_AUD = "gocase:refresh"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def claims(token: str | None, *, refresh: bool = False):
    if not token:
        return None
    try:
        payload = jwt.decode(
            token, REFRESH_SECRET if refresh else SECRET,
            algorithms=["HS256"], audience=REFRESH_AUD if refresh else ACCESS_AUD,
            options={"require": ["sub", "sid", "jti", "exp", "aud"]},
        )
        return uuid.UUID(payload["sub"]), uuid.UUID(payload["sid"])
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        return None


def issue_pair(user_id: uuid.UUID, session_id: uuid.UUID, expires_at: int) -> BearerResponseWithRefresh:
    base = {"sub": str(user_id), "sid": str(session_id)}
    access = jwt.encode({**base, "aud": ACCESS_AUD, "jti": str(uuid.uuid4()),
                         "exp": min(int(time.time()) + ACCESS_TTL, expires_at)}, SECRET, algorithm="HS256")
    refresh = jwt.encode({**base, "aud": REFRESH_AUD, "jti": str(uuid.uuid4()),
                          "exp": expires_at}, REFRESH_SECRET, algorithm="HS256")
    return BearerResponseWithRefresh(access_token=access, refresh_token=refresh)


class UserManager(UUIDIDMixin, BaseUserManager[User, uuid.UUID]):
    reset_password_token_secret = SECRET
    verification_token_secret = SECRET

    async def validate_password(self, password: str, user) -> None:
        if not 8 <= len(password) <= 32:
            raise exceptions.InvalidPasswordException(reason="Password must contain 8 to 32 characters")

    async def on_after_register(self, user: User, request: Request | None = None):
        print(f"User {user.id} has registered.")

    async def on_after_update(self, user, update_dict, request=None):
        # Revocation on deactivation/password changes; password_marker also protects
        # against a password change between concurrent requests or a failed hook.
        if update_dict.get("password") is not None or update_dict.get("is_active") is False:
            await self.user_db.session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
            await self.user_db.session.commit()

    async def on_after_reset_password(self, user, request=None):
        await self.user_db.session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        await self.user_db.session.commit()


async def get_user_manager(user_db: SQLAlchemyUserDatabase = Depends(get_user_db)):
    yield UserManager(user_db)


class AccessJWTStrategy(JWTStrategy):
    def __init__(self, db: AsyncSession):
        super().__init__(secret=SECRET, lifetime_seconds=ACCESS_TTL, token_audience=[ACCESS_AUD])
        self.db = db

    async def create_session(self, user: User) -> BearerResponseWithRefresh:
        now = int(time.time())
        session_id = uuid.uuid4()
        pair = issue_pair(user.id, session_id, now + SESSION_TTL)
        await self.db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at <= now))
        self.db.add(AuthSession(id=session_id, user_id=user.id, refresh_hash=digest(pair.refresh_token),
                                password_marker=digest(user.hashed_password), expires_at=now + SESSION_TTL))
        await self.db.commit()
        return pair

    async def write_token(self, user: User) -> str:
        return (await self.create_session(user)).access_token

    async def read_token(self, token, user_manager):
        parsed = claims(token)
        if parsed is None:
            return None
        user_id, session_id = parsed
        user = await super().read_token(token, user_manager)
        if user is None or not user.is_active:
            return None
        session_id_found = await self.db.scalar(select(AuthSession.id).where(
            AuthSession.id == session_id, AuthSession.user_id == user_id,
            AuthSession.expires_at > int(time.time()),
            AuthSession.password_marker == digest(user.hashed_password),
        ))
        return user if session_id_found is not None else None

    async def destroy_token(self, token: str, user: User) -> None:
        parsed = claims(token)
        if parsed is not None and parsed[0] == user.id:
            await self.db.execute(delete(AuthSession).where(AuthSession.id == parsed[1], AuthSession.user_id == user.id))
            await self.db.commit()


def get_access_strategy(db: AsyncSession = Depends(get_async_session)) -> AccessJWTStrategy:
    return AccessJWTStrategy(db)


async def rotate_refresh(db: AsyncSession, token: str) -> BearerResponseWithRefresh:
    parsed = claims(token, refresh=True)
    if parsed is None:
        raise HTTPException(401, "Invalid refresh token")
    user_id, session_id = parsed
    user = await db.get(User, user_id)
    session = await db.get(AuthSession, session_id)
    now = int(time.time())
    if user is None or not user.is_active or session is None or session.user_id != user_id or session.expires_at <= now:
        raise HTTPException(401, "Invalid refresh token")
    pair = issue_pair(user_id, session_id, session.expires_at)
    # Compare-and-swap: simultaneous refresh requests cannot both succeed.
    result = await db.execute(update(AuthSession).where(
        AuthSession.id == session_id, AuthSession.user_id == user_id,
        AuthSession.refresh_hash == digest(token), AuthSession.expires_at > now,
        AuthSession.password_marker == digest(user.hashed_password),
    ).values(refresh_hash=digest(pair.refresh_token)))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(401, "Invalid refresh token")
    await db.commit()
    return pair


async def revoke_refresh(db: AsyncSession, token: str) -> None:
    parsed = claims(token, refresh=True)
    if parsed is None:
        raise HTTPException(401, "Invalid refresh token")
    user_id, session_id = parsed
    result = await db.execute(delete(AuthSession).where(
        AuthSession.id == session_id, AuthSession.user_id == user_id,
        AuthSession.refresh_hash == digest(token),
    ))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(401, "Invalid refresh token")
    await db.commit()


class BearerTransportWithRefresh(BearerTransport):
    @staticmethod
    def get_openapi_login_responses_success():
        return {status.HTTP_200_OK: {"model": BearerResponseWithRefresh}}


class AuthenticationBackendWithRefresh(AuthenticationBackend):
    async def login(self, strategy, user: User):
        pair = await strategy.create_session(user)
        return JSONResponse(pair.model_dump(), headers={"Cache-Control": "no-store"})


bearer_transport = BearerTransportWithRefresh(tokenUrl="auth/jwt/login")
auth_backend = AuthenticationBackendWithRefresh(
    name="jwt", transport=bearer_transport, get_strategy=get_access_strategy
)
fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [auth_backend])
current_active_user = fastapi_users.current_user(active=True)
