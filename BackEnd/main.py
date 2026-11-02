from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, status, APIRouter
from db import create_db_and_tables, User
from schemas import UserCreate, UserRead, UserUpdate
from users import (
    auth_backend,
    current_active_user,
    fastapi_users,
    get_access_strategy,
    get_refresh_strategy,
    get_user_manager,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_db_and_tables()
    yield

app = FastAPI(lifespan=lifespan)

app.include_router(fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"])
app.include_router(fastapi_users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_reset_password_router(), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_verify_router(UserRead), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_users_router(UserRead, UserUpdate), prefix="/users", tags=["users"])

refresh_router = APIRouter()

@refresh_router.post("/auth/jwt/refresh")
async def refresh_token(
    refresh_token: str,
    user_manager=Depends(get_user_manager),
):
    refresh_strategy = get_refresh_strategy()
    try:
        user = await refresh_strategy.read_token(refresh_token, user_manager)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    access_strategy = get_access_strategy()
    new_access_token = await access_strategy.write_token(user)

    return {"access_token": new_access_token, "token_type": "bearer"}

app.include_router(refresh_router, tags=["auth"])

@app.get("/authenticated-route")
async def authenticated_route(user: User = Depends(current_active_user)):
    return {"message": f"Hello {user.email}!"}