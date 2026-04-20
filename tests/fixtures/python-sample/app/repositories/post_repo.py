from datetime import datetime
from typing import Optional

from app.models.post import Post, PostCreate, PostStatus
from app.utils.logger import get_logger, log_operation

logger = get_logger("post_repo")


class PostRepository:
    def __init__(self) -> None:
        self._posts: dict[int, dict] = {}
        self._next_id: int = 1

    def create(self, data: PostCreate) -> Post:
        post_id = self._next_id
        self._next_id += 1
        record = {
            "id": post_id,
            "title": data.title,
            "content": data.content,
            "status": data.status,
            "author_id": data.author_id,
            "created_at": datetime.utcnow(),
            "updated_at": None,
        }
        self._posts[post_id] = record
        log_operation(logger, "create_post", post_id)
        return Post(**record)

    def get_by_id(self, post_id: int) -> Optional[Post]:
        record = self._posts.get(post_id)
        return Post(**record) if record else None

    def list_by_author(self, author_id: int) -> list[Post]:
        return [
            Post(**r) for r in self._posts.values()
            if r["author_id"] == author_id
        ]

    def list_published(self) -> list[Post]:
        return [
            Post(**r) for r in self._posts.values()
            if r["status"] == PostStatus.PUBLISHED
        ]

    def update_status(self, post_id: int, status: PostStatus) -> Optional[Post]:
        record = self._posts.get(post_id)
        if record is None:
            return None
        record["status"] = status
        record["updated_at"] = datetime.utcnow()
        log_operation(logger, f"update_post_status:{status.value}", post_id)
        return Post(**record)

    def delete(self, post_id: int) -> bool:
        if post_id in self._posts:
            del self._posts[post_id]
            log_operation(logger, "delete_post", post_id)
            return True
        return False
