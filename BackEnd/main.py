
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.middleware.cors import CORSMiddleware
from fastapi_users import exceptions

from db import User, create_db_and_tables, engine, get_async_session
from files_api import router as files_router
from export_api import router as export_router
from editor_api import router as editor_router
from search_api import router as search_router
from versions_api import router as versions_router

from schemas import (
    BearerResponseWithRefresh,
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
    rotate_refresh,
    revoke_refresh,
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


# Do not echo passwords, tokens or non-finite JSON numbers in validation errors.
@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    detail = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.exception_handler(IntegrityError)
async def integrity_error(request: Request, exc: IntegrityError):
    # The request-scoped session is closed/rolled back by get_async_session.
    # Do not expose SQL statements or database parameters to the client.
    return JSONResponse(status_code=409, content={"detail": "Resource conflicts with existing data"})


# Подключение API редактора
app.include_router(editor_router)
app.include_router(files_router)
app.include_router(export_router)
app.include_router(search_router)
app.include_router(versions_router)


# Настройка CORS для локальной разработки Flutter Web
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Range", "Accept-Ranges"],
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
@app.post("/auth/jwt/refresh", tags=["auth"], response_model=BearerResponseWithRefresh)
async def refresh_token(data: RefreshTokenRequest, response: Response, db: AsyncSession = Depends(get_async_session)):
    pair = await rotate_refresh(db, data.refresh_token)
    response.headers["Cache-Control"] = "no-store"
    return pair


# Allows logout even when the access token has expired.
@app.post("/auth/jwt/revoke", tags=["auth"], status_code=204)
async def revoke_session(data: RefreshTokenRequest, db: AsyncSession = Depends(get_async_session)):
    await revoke_refresh(db, data.refresh_token)
    return Response(status_code=204)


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
