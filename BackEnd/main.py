from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, status, APIRouter, Request
from fastapi.middleware.cors import CORSMiddleware
from db import create_db_and_tables, User
from schemas import UserCreate, UserRead, UserUpdate, ChangePasswordRequest
from users import (
    auth_backend,
    current_active_user,
    fastapi_users,
    get_access_strategy,
    get_refresh_strategy,
    get_user_manager,
    revoked_tokens,
)
from fastapi.security import OAuth2PasswordBearer

@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_db_and_tables()
    yield

app = FastAPI(lifespan=lifespan)

# Локальный Flutter Web может работать на случайном порту localhost.
# Это разрешает браузерный доступ только с локального компьютера.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Стандартные роутеры ---
app.include_router(fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"])
app.include_router(fastapi_users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_reset_password_router(), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_verify_router(UserRead), prefix="/auth", tags=["auth"])
app.include_router(fastapi_users.get_users_router(UserRead, UserUpdate), prefix="/users", tags=["users"])

# --- Кастомный эндпоинт Refresh ---
refresh_router = APIRouter()

@refresh_router.post("/auth/jwt/refresh")
async def refresh_token(
    refresh_token: str,
    user_manager=Depends(get_user_manager),
):
    if refresh_token in revoked_tokens:
        raise HTTPException(status_code=401, detail="Token revoked")

    refresh_strategy = get_refresh_strategy()
    try:
        user = await refresh_strategy.read_token(refresh_token, user_manager)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    if user is None:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    access_strategy = get_access_strategy()
    new_access_token = await access_strategy.write_token(user)

    return {"access_token": new_access_token, "token_type": "bearer"}

app.include_router(refresh_router, tags=["auth"])

# --- Пункт 7: Кастомный эндпоинт смены пароля ---
@app.post("/users/change-password")
async def change_password(
    data: ChangePasswordRequest,
    user: User = Depends(current_active_user),
    user_manager=Depends(get_user_manager),
):
    # Проверяем текущий пароль
    is_valid = user_manager.password_helper.verify_and_update(data.current_password, user.hashed_password)
    if not is_valid[0]:  # verify_and_update возвращает кортеж (is_valid, updated_hash)
        raise HTTPException(status_code=400, detail="Invalid current password")
    
    # Хешируем и сохраняем новый пароль
    hashed_password = user_manager.password_helper.hash(data.new_password)
    await user_manager.update(user, {"password": hashed_password})
    
    return {"message": "Password updated successfully"}

# --- Пункт 8: Кастомный логаут (отзыв токенов на сервере) ---
# В JWT логаут на сервере - это добавление токена в черный список.
# Но так как текущий access-токен мы не можем достать из запроса стандартным способом без костылей,
# мы сделаем так: логаут будет принимать токен в заголовке и добавлять его в revoked_tokens.

@app.post("/auth/jwt/logout")
async def custom_logout(request: Request):
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1]
        revoked_tokens.add(token)
    return {"message": "Successfully logged out"}

# --- Проверка того, что токен не отозван ---
# ВАЖНО: чтобы логаут работал реально, текущий current_active_user должен проверять revoked_tokens.
# В fastapi-users нельзя легко переопределить проверку токена, 
# поэтому мы добавим зависимость, которая просто проверит, есть ли токен в списке.

@app.get("/authenticated-route")
async def authenticated_route(request: Request, user: User = Depends(current_active_user)):
    # Проверяем blacklist
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1]
        if token in revoked_tokens:
             raise HTTPException(status_code=401, detail="Token has been revoked")
             
    return {"message": f"Hello {user.email}!"}
