"""Auth Pydantic schemas"""
from typing import Any
from pydantic import BaseModel, EmailStr, field_validator


# ------------------------------------------------------------------ #
# Request
# ------------------------------------------------------------------ #

class LoginRequest(BaseModel):
    userName: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    email: str | None = None
    nickname: str | None = None


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def pwd_min_length(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("密码至少 6 位")
        return v


class UpdateProfileRequest(BaseModel):
    real_name: str | None = None
    gender: str | None = None
    mobile: str | None = None
    address: str | None = None
    bio: str | None = None
    tags: list[str] | None = None


class UserProfileResponse(BaseModel):
    real_name: str | None = None
    gender: str | None = None
    mobile: str | None = None
    address: str | None = None
    bio: str | None = None
    tags: list[str] = []


# ------------------------------------------------------------------ #
# Response
# ------------------------------------------------------------------ #

class TokenResponse(BaseModel):
    token: str
    refreshToken: str


class PermissionOut(BaseModel):
    id: int
    code: str
    name: str
    type: str

    model_config = {"from_attributes": True}


class RoleOut(BaseModel):
    id: int
    code: str
    name: str
    permissions: list[PermissionOut] = []

    model_config = {"from_attributes": True}


class UserInfoResponse(BaseModel):
    """art-design-pro 要求的用户信息格式"""
    userId: int
    userName: str
    email: str | None = None
    avatar: str | None = None
    roles: list[str]        # ["R_SUPER", ...]
    buttons: list[str]      # ["B_STOCK_READ", ...]
    nickname: str | None = None

    model_config = {"from_attributes": True}


class UserListItem(BaseModel):
    id: int
    username: str
    email: str | None = None
    nickname: str | None = None
    is_active: bool
    is_superuser: bool
    roles: list[str]
    created_at: str

    model_config = {"from_attributes": True}


class CreateUserRequest(BaseModel):
    username: str
    password: str
    email: str | None = None
    nickname: str | None = None
    role_codes: list[str] = []
    is_superuser: bool = False


class UpdateUserRequest(BaseModel):
    email: str | None = None
    nickname: str | None = None
    is_active: bool | None = None
    role_codes: list[str] | None = None


class CockpitLayoutPayload(BaseModel):
    """用户驾驶舱自定义版面与偏好"""
    version: int = 1
    activeTab: str = "core"
    tabLayouts: dict[str, list[dict[str, Any]]] = {}
    favoriteBoards: list[str] = []
    watchlist: list[dict[str, str]] | None = None
