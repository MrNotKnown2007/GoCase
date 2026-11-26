from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi_users import exceptions

from db import User, create_db_and_tables, engine
from editor_api import router as editor_router
from schemas import ChangePasswordRequest, RefreshTokenRequest, UserCreate, UserRead, UserUpdate
from users import auth_backend, current_active_user, fastapi_users, get_access_strategy, get_refresh_strategy, get_user_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    if engine.dialect.name == 'sqlite':
        await create_db_and_tables()
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Gocase API", lifespan=lifespan)
app.include_router(editor_router)

# Flutter Web запускаем на порту 3000.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["system"])
async def health_check():
    return {"status": "ok", "service": "Gocase API"}


# Роутер уже содержит login и logout; дублировать logout не нужно.
app.include_router(fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"])
app.include_router(fastapi_users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_reset_password_router(), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_verify_router(UserRead), prefix="/auth", tags=["auth"])


@app.post("/auth/jwt/refresh", tags=["auth"])
async def refresh_token(data: RefreshTokenRequest, user_manager=Depends(get_user_manager)):
    user = await get_refresh_strategy().read_token(data.refresh_token, user_manager)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    access_token = await get_access_strategy().write_token(user)
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/users/change-password", tags=["users"])
async def change_password(
    data: ChangePasswordRequest,
    user: User = Depends(current_active_user),
    user_manager=Depends(get_user_manager),
):
    valid, _ = user_manager.password_helper.verify_and_update(data.current_password, user.hashed_password)
    if not valid:
        raise HTTPException(status_code=400, detail="Invalid current password")
    try:
        # Менеджер сам валидирует и хеширует пароль.
        await user_manager.update(UserUpdate(password=data.new_password), user, safe=True)
    except exceptions.InvalidPasswordException as exc:
        raise HTTPException(status_code=400, detail=exc.reason) from exc
    return {"message": "Password updated successfully"}


app.include_router(fastapi_users.get_users_router(UserRead, UserUpdate), prefix="/users", tags=["users"])


@app.get("/authenticated-route", tags=["auth"])
async def authenticated_route(user: User = Depends(current_active_user)):
    return {"message": f"Hello {user.email}!"}
