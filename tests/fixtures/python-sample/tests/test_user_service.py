from datetime import datetime

import pytest

from app.models.user import User, UserCreate, UserRole
from app.repositories.user_repo import UserRepository
from app.services.user_service import ServiceError, UserService


@pytest.fixture
def repo() -> UserRepository:
    return UserRepository()


@pytest.fixture
def service(repo: UserRepository) -> UserService:
    return UserService(repo=repo)


@pytest.fixture
def admin_user(service: UserService) -> User:
    data = UserCreate(
        email="admin@example.com", username="admin", password="securepass1", role=UserRole.ADMIN,
    )
    return service.create_user(data)


@pytest.fixture
def regular_user(service: UserService) -> User:
    data = UserCreate(
        email="user@example.com", username="regularuser", password="securepass2",
    )
    return service.create_user(data)


class TestCreateUser:
    def test_creates_user_with_defaults(self, service: UserService) -> None:
        data = UserCreate(email="new@example.com", username="newuser", password="password123")
        user = service.create_user(data)
        assert user.email == "new@example.com"
        assert user.role == UserRole.VIEWER
        assert user.is_active is True

    def test_rejects_duplicate_email(self, service: UserService, regular_user: User) -> None:
        duplicate = UserCreate(
            email="user@example.com", username="another", password="password123",
        )
        with pytest.raises(ServiceError, match="already registered"):
            service.create_user(duplicate)


class TestGetUser:
    def test_returns_existing_user(self, service: UserService, regular_user: User) -> None:
        found = service.get_user(regular_user.id)
        assert found.username == regular_user.username

    def test_raises_for_missing_user(self, service: UserService) -> None:
        with pytest.raises(ServiceError, match="not found"):
            service.get_user(999)


class TestDeleteUser:
    def test_admin_can_delete_viewer(
        self, service: UserService, admin_user: User, regular_user: User,
    ) -> None:
        result = service.delete_user(regular_user.id, requester=admin_user)
        assert result is True
        with pytest.raises(ServiceError, match="not found"):
            service.get_user(regular_user.id)

    def test_non_admin_cannot_delete(self, service: UserService, regular_user: User) -> None:
        with pytest.raises(ServiceError, match="Only admins"):
            service.delete_user(regular_user.id, requester=regular_user)

    def test_cannot_delete_admin(
        self, service: UserService, admin_user: User,
    ) -> None:
        with pytest.raises(ServiceError, match="Cannot delete admin"):
            service.delete_user(admin_user.id, requester=admin_user)


class TestPromoteUser:
    def test_admin_can_promote(
        self, service: UserService, admin_user: User, regular_user: User,
    ) -> None:
        promoted = service.promote_user(regular_user.id, UserRole.EDITOR, requester=admin_user)
        assert promoted.role == UserRole.EDITOR

    def test_rejects_same_role(
        self, service: UserService, admin_user: User, regular_user: User,
    ) -> None:
        with pytest.raises(ServiceError, match="already has role"):
            service.promote_user(regular_user.id, UserRole.VIEWER, requester=admin_user)
