import uuid
from typing import Optional
from fastapi_users import schemas


# Что отдаем клиенту (для чтения)
class UserRead(schemas.BaseUser[uuid.UUID]):
    full_name: Optional[str] = None


# Что принимаем при регистрации
class UserCreate(schemas.BaseUserCreate):
    full_name: Optional[str] = None


# Что можно обновить в профиле (пункт 6)
class UserUpdate(schemas.BaseUserUpdate):
    # Мы явно разрешаем менять только имя.
    # Email и пароль меняются через отдельные эндпоинты или методы.
    full_name: Optional[str] = None


# Схема для смены пароля (пункт 7)
from pydantic import BaseModel, Field


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., description="Текущий пароль")
    new_password: str = Field(
        ..., min_length=8, description="Новый пароль (мин. 8 символов)"
    )
