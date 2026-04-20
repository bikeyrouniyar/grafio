from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from app.models.user import User


class PostStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class PostBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str
    status: PostStatus = PostStatus.DRAFT


class PostCreate(PostBase):
    author_id: int


class Post(PostBase):
    id: int
    author_id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}

    def is_visible_to(self, viewer: Optional[User]) -> bool:
        if self.status == PostStatus.PUBLISHED:
            return True
        if viewer is None:
            return False
        return viewer.is_admin or viewer.id == self.author_id

    def word_count(self) -> int:
        return len(self.content.split())
