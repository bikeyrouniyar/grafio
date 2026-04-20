from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.middleware.auth import get_current_user, get_user_service, require_admin
from app.models.user import User, UserCreate, UserRole
from app.services.user_service import ServiceError, UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.post("/", response_model=User, status_code=201)
async def create_user(
    data: UserCreate,
    service: UserService = Depends(get_user_service),
) -> User:
    try:
        return service.create_user(data)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/", response_model=list[User])
async def list_users(
    role: Optional[UserRole] = None,
    service: UserService = Depends(get_user_service),
) -> list[User]:
    return service.list_users(role=role)


@router.get("/me", response_model=User)
async def get_current(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/{user_id}", response_model=User)
async def get_user(
    user_id: int,
    service: UserService = Depends(get_user_service),
) -> User:
    try:
        return service.get_user(user_id)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    service: UserService = Depends(get_user_service),
) -> None:
    try:
        service.delete_user(user_id, requester=admin)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
