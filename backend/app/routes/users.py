"""User profile endpoints (protected)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.responses import ok
from app.dependencies import CurrentUser, get_current_user
from app.schemas.auth_schema import ChangePasswordModel, UpdateProfileModel
from app.services import auth_service

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/profile")
def get_profile(current_user: CurrentUser = Depends(get_current_user)) -> dict:
    return ok({"profile": auth_service.fetch_user(current_user)})


@router.patch("/profile")
def update_profile(
    data: UpdateProfileModel,
    current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    attributes = data.model_dump(exclude_unset=True)
    profile = auth_service.update_profile(current_user, attributes)
    return ok({"profile": profile}, message="Profile updated")


@router.post("/change-password")
def change_password(
    data: ChangePasswordModel,
    current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    auth_service.change_password(current_user, data.current_password, data.new_password)
    return ok({"updated": True}, message="Password updated")
