from typing import Optional

from app.models.post import Post, PostCreate, PostStatus
from app.models.user import User
from app.repositories.post_repo import PostRepository
from app.services.user_service import UserService, ServiceError
from app.utils.logger import get_logger

logger = get_logger("post_service")


class PostService:
    def __init__(
        self,
        post_repo: Optional[PostRepository] = None,
        user_service: Optional[UserService] = None,
    ) -> None:
        self.post_repo = post_repo or PostRepository()
        self.user_service = user_service or UserService()

    def create_post(self, data: PostCreate, requester: User) -> Post:
        if data.author_id != requester.id and not requester.is_admin:
            raise ServiceError("Cannot create posts for other users", 403)
        # Verify author exists
        self.user_service.get_user(data.author_id)
        logger.info("Creating post '%s' by user %d", data.title, data.author_id)
        return self.post_repo.create(data)

    def get_post(self, post_id: int, viewer: Optional[User] = None) -> Post:
        post = self.post_repo.get_by_id(post_id)
        if post is None:
            raise ServiceError(f"Post {post_id} not found", 404)
        if not post.is_visible_to(viewer):
            raise ServiceError("Post not accessible", 403)
        return post

    def publish_post(self, post_id: int, requester: User) -> Post:
        post = self.post_repo.get_by_id(post_id)
        if post is None:
            raise ServiceError(f"Post {post_id} not found", 404)
        if not requester.can_edit_post(post.author_id):
            raise ServiceError("Not authorized to publish this post", 403)
        logger.info("Publishing post %d", post_id)
        return self.post_repo.update_status(post_id, PostStatus.PUBLISHED)

    def get_user_posts(self, author_id: int) -> list[Post]:
        self.user_service.get_user(author_id)
        return self.post_repo.list_by_author(author_id)

    def get_feed(self) -> list[Post]:
        posts = self.post_repo.list_published()
        return sorted(posts, key=lambda p: p.created_at, reverse=True)
