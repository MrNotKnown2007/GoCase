import uuid

from fastapi_users import schemas
from pydantic import BaseModel, Field, ConfigDict, StringConstraints, field_validator, model_validator
from typing import Annotated

Password = Annotated[str, StringConstraints(min_length=8, max_length=32)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


def validate_text(value):
    if value is not None:
        if "\x00" in value:
            raise ValueError("NUL characters are not supported")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("Invalid Unicode string") from exc
    return value


class UserRead(schemas.BaseUser[uuid.UUID]):
    full_name: str | None = None


class UserCreate(schemas.BaseUserCreate):
    model_config = ConfigDict(extra="forbid")
    password: Password
    full_name: FullName | None = None

    @field_validator("full_name")
    @classmethod
    def valid_name(cls, value):
        return validate_text(value)


class UserUpdate(schemas.BaseUserUpdate):
    model_config = ConfigDict(extra="forbid")
    password: Password | None = None
    full_name: FullName | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_nulls(cls, value):
        if isinstance(value, dict) and any(value.get(k) is None for k in value if k != "full_name"):
            raise ValueError("Only full_name may be null")
        return value

    @field_validator("full_name")
    @classmethod
    def valid_name(cls, value):
        return validate_text(value)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: Password


class RefreshTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(min_length=1, max_length=4096)


class BearerResponseWithRefresh(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
