"""Authentication identity route."""

from fastapi import APIRouter, Depends

from ..core.auth import AuthUser, get_current_user
from .datasets import list_user_datasets

router = APIRouter(prefix="/auth")


@router.get("/me")
def get_me(user: AuthUser = Depends(get_current_user)) -> dict:
    return {
        "uid": user.uid,
        "email": user.email,
        "email_verified": user.email_verified,
        "available_datasets": list_user_datasets(user.uid),
    }
