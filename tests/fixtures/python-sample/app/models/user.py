from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class UserRole(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"

    def has_write_access(self) -> bool:
        return self in (UserRole.ADMIN, UserRole.EDITOR)


class UserBase(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=50)
    role: UserRole = UserRole.VIEWER


class UserCreate(UserBase):
    password: str = Field(min_length=8)


class User(UserBase):
    id: int
    created_at: datetime
    is_active: bool = True
    display_name: Optional[str] = None

    model_config = {"from_attributes": True}

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN

    def can_edit_post(self, post_author_id: int) -> bool:
        if self.is_admin:
            return True
        return self.role.has_write_access() and self.id == post_author_id
