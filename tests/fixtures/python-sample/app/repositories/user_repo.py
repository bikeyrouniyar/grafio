from datetime import datetime
from typing import Optional

from app.models.user import User, UserCreate, UserRole
from app.utils.logger import get_logger, log_operation

logger = get_logger("user_repo")


class UserRepository:
    def __init__(self) -> None:
        self._users: dict[int, dict] = {}
        self._next_id: int = 1

    def create(self, data: UserCreate) -> User:
        user_id = self._next_id
        self._next_id += 1
        record = {
            "id": user_id,
            "email": data.email,
            "username": data.username,
            "role": data.role,
            "password_hash": self._hash_password(data.password),
            "created_at": datetime.utcnow(),
            "is_active": True,
            "display_name": None,
        }
        self._users[user_id] = record
        log_operation(logger, "create_user", user_id)
        return User(**record)

    def get_by_id(self, user_id: int) -> Optional[User]:
        record = self._users.get(user_id)
        if record is None:
            return None
        return User(**{k: v for k, v in record.items() if k != "password_hash"})

    def get_by_email(self, email: str) -> Optional[User]:
        for record in self._users.values():
            if record["email"] == email:
                return User(**{k: v for k, v in record.items() if k != "password_hash"})
        return None

    def list_all(self, role: Optional[UserRole] = None) -> list[User]:
        results = []
        for record in self._users.values():
            if role is not None and record["role"] != role:
                continue
            results.append(User(**{k: v for k, v in record.items() if k != "password_hash"}))
        return results

    def delete(self, user_id: int) -> bool:
        if user_id in self._users:
            del self._users[user_id]
            log_operation(logger, "delete_user", user_id)
            return True
        return False

    @staticmethod
    def _hash_password(password: str) -> str:
        import hashlib
        return hashlib.sha256(password.encode()).hexdigest()
