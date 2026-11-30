
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi_users import exceptions

from db import User, create_db_and_tables, engine
from editor_api import router as editor_router

from schemas import (
    ChangePasswordRequest,
    RefreshTokenRequest,
    UserCreate,
    UserRead,
    UserUpdate,
)

from users import (
    auth_backend,
    current_active_user,
    fastapi_users,
    get_access_strategy,
    get_refresh_strategy,
    get_user_manager,
)


# Жизненный цикл приложения
@asynccontextmanager
async def lifespan(app: FastAPI):
    if engine.dialect.name == "sqlite":
        await create_db_and_tables()

    try:
        yield
    finally:
        await engine.dispose()


# Создание приложения
app = FastAPI(
    title="Gocase API",
    lifespan=lifespan
)


# Подключение API редактора
app.include_router(editor_router)


# Настройка CORS для локальной разработки Flutter Web
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Проверка состояния сервера
@app.get("/health", tags=["system"])
async def health_check():
    return {
        "status": "ok",
        "service": "Gocase API"
    }


# Авторизация и выход
app.include_router(
    fastapi_users.get_auth_router(auth_backend),
    prefix="/auth/jwt",
    tags=["auth"]
)


# Регистрация
app.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate),
    prefix="/auth",
    tags=["auth"]
)


# Восстановление пароля
app.include_router(
    fastapi_users.get_reset_password_router(),
    prefix="/auth",
    tags=["auth"]
)


# Подтверждение аккаунта
app.include_router(
    fastapi_users.get_verify_router(UserRead),
    prefix="/auth",
    tags=["auth"]
)


# Обновление access-токена
@app.post("/auth/jwt/refresh", tags=["auth"])
async def refresh_token(
    data: RefreshTokenRequest,
    user_manager=Depends(get_user_manager)
):
    user = await get_refresh_strategy().read_token(
        data.refresh_token,
        user_manager
    )

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Invalid refresh token"
        )

    access_token = await get_access_strategy().write_token(user)

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }


# Изменение пароля
@app.post("/users/change-password", tags=["users"])
async def change_password(
    data: ChangePasswordRequest,
    user: User = Depends(current_active_user),
    user_manager=Depends(get_user_manager),
):
    valid, _ = user_manager.password_helper.verify_and_update(
        data.current_password,
        user.hashed_password
    )

    if not valid:
        raise HTTPException(
            status_code=400,
            detail="Invalid current password"
        )

    try:
        await user_manager.update(
            UserUpdate(password=data.new_password),
            user,
            safe=True
        )

    except exceptions.InvalidPasswordException as exc:
        raise HTTPException(
            status_code=400,
            detail=exc.reason
        ) from exc

    return {
        "message": "Password updated successfully"
    }


# Управление пользователями
app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"]
)


# Проверка авторизации
@app.get("/authenticated-route", tags=["auth"])
async def authenticated_route(
    user: User = Depends(current_active_user)
):
    return {
        "message": f"Hello {user.email}!"
    }
