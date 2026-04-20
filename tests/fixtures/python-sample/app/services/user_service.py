from typing import Optional

from app.models.user import User, UserCreate, UserRole
from app.repositories.user_repo import UserRepository
from app.utils.logger import get_logger

logger = get_logger("user_service")


class ServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class UserService:
    def __init__(self, repo: Optional[UserRepository] = None) -> None:
        self.repo = repo or UserRepository()

    def create_user(self, data: UserCreate) -> User:
        existing = self.repo.get_by_email(data.email)
        if existing is not None:
            raise ServiceError(f"Email {data.email} already registered", 409)
        logger.info("Creating user: %s", data.username)
        return self.repo.create(data)

    def get_user(self, user_id: int) -> User:
        user = self.repo.get_by_id(user_id)
        if user is None:
            raise ServiceError(f"User {user_id} not found", 404)
        return user

    def list_users(self, role: Optional[UserRole] = None) -> list[User]:
        return self.repo.list_all(role=role)

    def delete_user(self, user_id: int, requester: User) -> bool:
        if not requester.is_admin:
            raise ServiceError("Only admins can delete users", 403)
        target = self.get_user(user_id)
        if target.is_admin:
            raise ServiceError("Cannot delete admin users", 403)
        return self.repo.delete(user_id)

    def promote_user(self, user_id: int, new_role: UserRole, requester: User) -> User:
        if not requester.is_admin:
            raise ServiceError("Only admins can promote users", 403)
        user = self.get_user(user_id)
        if user.role == new_role:
            raise ServiceError(f"User already has role {new_role.value}")
        logger.info("Promoting user %d to %s", user_id, new_role.value)
        # In a real app this would update the repo; return updated model
        return user.model_copy(update={"role": new_role})
