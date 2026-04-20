from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.middleware.auth import get_current_user
from app.models.post import Post, PostCreate
from app.models.user import User
from app.services.post_service import PostService
from app.services.user_service import ServiceError

router = APIRouter(prefix="/posts", tags=["posts"])

_post_service: Optional[PostService] = None


def get_post_service() -> PostService:
    global _post_service
    if _post_service is None:
        _post_service = PostService()
    return _post_service


@router.get("/feed", response_model=list[Post])
async def get_feed(service: PostService = Depends(get_post_service)) -> list[Post]:
    return service.get_feed()


@router.post("/", response_model=Post, status_code=201)
async def create_post(
    data: PostCreate,
    current_user: User = Depends(get_current_user),
    service: PostService = Depends(get_post_service),
) -> Post:
    try:
        return service.create_post(data, requester=current_user)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/{post_id}", response_model=Post)
async def get_post(
    post_id: int,
    current_user: Optional[User] = Depends(get_current_user),
    service: PostService = Depends(get_post_service),
) -> Post:
    try:
        return service.get_post(post_id, viewer=current_user)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/{post_id}/publish", response_model=Post)
async def publish_post(
    post_id: int,
    current_user: User = Depends(get_current_user),
    service: PostService = Depends(get_post_service),
) -> Post:
    try:
        return service.publish_post(post_id, requester=current_user)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
