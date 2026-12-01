from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.database import get_db
from app.models.user import HRProfile, User
from app.schemas.auth import (
    HRChangePasswordRequest,
    HRLoginRequest,
    HRProfileResponse,
    HRProfileUpdateResponse,
    TokenPairResponse,
    TokenRefreshRequest,
    TokenRefreshResponse,
)
from app.services.auth_service import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    is_hr_user,
    require_hr_user,
    validate_password_strength,
    verify_password,
)
from app.services.recruitment_files import (
    delete_profile_picture,
    get_hr_profiles_dir,
    validate_and_save_profile_picture,
)


router = APIRouter(tags=["HR Auth & Profile"])


def _build_profile_picture_url(request: Request, stored_path: str | None) -> str | None:
    if not stored_path:
        return None
    normalized = stored_path.replace("\\", "/").lstrip("/")
    if normalized.startswith("hr_profiles/"):
        filename = normalized.split("/", 1)[1]
    else:
        filename = Path(normalized).name
    base = str(request.base_url).rstrip("/")
    return f"{base}/media/hr_profiles/{filename}"


def _serialize_hr_profile(request: Request, user: User, db: Session) -> dict:
    profile = db.query(HRProfile).filter(HRProfile.user_id == user.id).first()
    if profile is None:
        profile = HRProfile(user_id=user.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)

    return {
        "id": user.id,
        "username": user.username,
        "first_name": user.first_name or "",
        "last_name": user.last_name or "",
        "email": user.email or "",
        "profile_picture": _build_profile_picture_url(request, profile.profile_picture),
    }


@router.post("/api/hr/login/", response_model=TokenPairResponse)
def hr_login(payload: HRLoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username).first()

    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password. Please try again.",
        )

    if not is_hr_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only HR users can log in.",
        )

    return TokenPairResponse(
        access=create_access_token(user),
        refresh=create_refresh_token(user),
    )


@router.post("/api/token/refresh/", response_model=TokenRefreshResponse)
def token_refresh(payload: TokenRefreshRequest, db: Session = Depends(get_db)):
    decoded = decode_token(payload.refresh, expected_type="refresh")
    user_id = decoded.get("user_id") or decoded.get("sub")
    try:
        uid = int(user_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        ) from exc

    user = db.query(User).filter(User.id == uid).first()
    if not user or not is_hr_user(user):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or unauthorized.",
        )

    return TokenRefreshResponse(access=create_access_token(user))


@router.get("/api/hr/profile/", response_model=HRProfileResponse)
def get_hr_profile(
    request: Request,
    current_user: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    return _serialize_hr_profile(request, current_user, db)


@router.patch("/api/hr/profile/", response_model=HRProfileUpdateResponse)
async def update_hr_profile(
    request: Request,
    current_user: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "").lower()

    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    remove_picture = False
    uploaded_picture: UploadFile | None = None

    if content_type.startswith("multipart/form-data") or content_type.startswith(
        "application/x-www-form-urlencoded"
    ):
        form = await request.form()
        if "first_name" in form:
            first_name = str(form.get("first_name", "")).strip()
        if "last_name" in form:
            last_name = str(form.get("last_name", "")).strip()
        if "email" in form:
            email = str(form.get("email", "")).strip()
        remove_picture = str(form.get("remove_profile_picture", "")).lower() == "true"
        candidate_file = form.get("profile_picture")
        if isinstance(candidate_file, UploadFile) and candidate_file.filename:
            uploaded_picture = candidate_file
    elif content_type.startswith("application/json") or not content_type:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if isinstance(body, dict):
            if "first_name" in body:
                first_name = str(body.get("first_name") or "").strip()
            if "last_name" in body:
                last_name = str(body.get("last_name") or "").strip()
            if "email" in body:
                email = str(body.get("email") or "").strip()
            remove_picture = str(body.get("remove_profile_picture", "")).lower() == "true"
    else:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported content type.",
        )

    if email is not None and email != "":
        from pydantic import BaseModel, EmailStr

        class _EmailCheck(BaseModel):
            email: EmailStr

        try:
            _EmailCheck(email=email)
        except ValidationError as exc:
            raise HTTPException(
                status_code=400,
                detail={"email": ["Enter a valid email address."]},
            ) from exc

    new_picture_path: str | None = None
    if uploaded_picture is not None:
        new_picture_path = await validate_and_save_profile_picture(uploaded_picture)

    profile = db.query(HRProfile).filter(HRProfile.user_id == current_user.id).first()
    if profile is None:
        profile = HRProfile(user_id=current_user.id)
        db.add(profile)
        db.flush()

    old_picture_path: str | None = None
    try:
        if first_name is not None:
            current_user.first_name = first_name[:150]
        if last_name is not None:
            current_user.last_name = last_name[:150]
        if email is not None:
            current_user.email = email[:254]

        if remove_picture:
            old_picture_path = profile.profile_picture
            profile.profile_picture = None
        elif new_picture_path is not None:
            old_picture_path = profile.profile_picture
            profile.profile_picture = new_picture_path

        db.commit()
        db.refresh(current_user)
    except Exception as exc:
        db.rollback()
        if new_picture_path:
            delete_profile_picture(new_picture_path)
        raise HTTPException(
            status_code=500,
            detail="Unable to update HR profile.",
        ) from exc

    if old_picture_path and old_picture_path != profile.profile_picture:
        delete_profile_picture(old_picture_path)

    data = _serialize_hr_profile(request, current_user, db)
    return {
        "message": "Profile updated successfully.",
        **data,
    }


@router.post("/api/hr/change-password/")
def change_hr_password(
    payload: HRChangePasswordRequest,
    current_user: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.old_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "Current password is incorrect."},
        )

    strength_errors = validate_password_strength(payload.new_password, user=current_user)
    if strength_errors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": strength_errors},
        )

    current_user.password_hash = hash_password(payload.new_password)
    db.commit()

    return {"message": "Password changed successfully."}


@router.get("/media/hr_profiles/{filename}")
def get_hr_profile_picture(filename: str):
    profiles_dir = get_hr_profiles_dir().resolve()
    target = (profiles_dir / filename).resolve()
    try:
        target.relative_to(profiles_dir)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Profile image not found.") from exc

    if not target.is_file():
        raise HTTPException(status_code=404, detail="Profile image not found.")

    return FileResponse(target)
