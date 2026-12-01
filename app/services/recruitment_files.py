from io import BytesIO
from pathlib import Path
import re
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from PIL import Image

from app.config import settings


BASE_DIR = Path(__file__).resolve().parents[2]
MAX_RESUME_SIZE = 5 * 1024 * 1024  # 5 MB
MAX_PROFILE_IMAGE_SIZE = 2 * 1024 * 1024  # 2 MB

ALLOWED_RESUME_EXTENSIONS = {".pdf", ".doc", ".docx"}
ALLOWED_RESUME_CONTENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/octet-stream",
}

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def get_public_uploads_root() -> Path:
    return (BASE_DIR / settings.PUBLIC_UPLOAD_DIR).resolve()


def get_hr_profiles_dir() -> Path:
    return get_public_uploads_root() / "hr_profiles"


def get_private_media_root() -> Path:
    return (BASE_DIR / settings.PRIVATE_MEDIA_DIR).resolve()


def get_private_resumes_dir() -> Path:
    return get_private_media_root() / "resumes"


def sanitize_filename(filename: str) -> str:
    base = Path(filename or "file").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return cleaned or "file"


def _has_valid_resume_signature(extension: str, content: bytes) -> bool:
    if extension == ".pdf":
        return content.startswith(b"%PDF")
    if extension == ".docx":
        return content.startswith(b"PK")
    if extension == ".doc":
        return content.startswith(b"\xd0\xcf\x11\xe0") or content.startswith(b"PK")
    return False


async def validate_and_save_resume(file: UploadFile) -> str:
    """Validate PDF/DOC/DOCX resume and store it outside public uploads."""
    if not file or not file.filename:
        raise HTTPException(
            status_code=400,
            detail={"resume": ["Resume file is required."]},
        )

    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_RESUME_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail={"resume": ["Only PDF, DOC, and DOCX files are allowed."]},
        )

    if file.content_type and file.content_type.lower() not in ALLOWED_RESUME_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail={"resume": ["Uploaded file format is not accepted. Please upload a PDF, DOC, or DOCX file."]},
        )

    content = await file.read(MAX_RESUME_SIZE + 1)
    await file.close()

    if len(content) == 0:
        raise HTTPException(
            status_code=400,
            detail={"resume": ["Empty files are not allowed."]},
        )

    if len(content) > MAX_RESUME_SIZE:
        raise HTTPException(
            status_code=400,
            detail={"resume": ["Resume size must not exceed 5 MB."]},
        )

    if not _has_valid_resume_signature(extension, content[:8]):
        raise HTTPException(
            status_code=400,
            detail={"resume": ["File content does not match a valid PDF, DOC, or DOCX file."]},
        )

    resumes_dir = get_private_resumes_dir()
    resumes_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(sanitize_filename(file.filename)).stem[:80] or "resume"
    unique_name = f"{stem}_{uuid4().hex[:8]}{extension}"
    destination = resumes_dir / unique_name
    destination.write_bytes(content)

    return f"resumes/{unique_name}"


def resolve_resume_path(stored_path: str) -> Path | None:
    """Resolve stored resume path safely within private_uploads (with legacy fallback)."""
    if not stored_path:
        return None

    normalized = stored_path.replace("\\", "/").lstrip("/")
    candidate_roots = [
        get_private_media_root(),
        get_public_uploads_root(),
        BASE_DIR,
    ]

    for root in candidate_roots:
        resolved = (root / normalized).resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        if resolved.is_file():
            return resolved

    return None


def delete_resume_file(stored_path: str | None) -> None:
    if not stored_path:
        return
    resolved = resolve_resume_path(stored_path)
    if resolved and resolved.is_file():
        try:
            resolved.unlink(missing_ok=True)
        except OSError:
            pass


async def validate_and_save_profile_picture(file: UploadFile) -> str:
    """Validate and save HR profile image (JPG/PNG/WebP up to 2 MB)."""
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail={"profile_picture": ["Invalid image format."]},
        )

    content = await file.read(MAX_PROFILE_IMAGE_SIZE + 1)
    await file.close()

    if len(content) == 0:
        raise HTTPException(
            status_code=400,
            detail={"profile_picture": ["Invalid image file."]},
        )

    if len(content) > MAX_PROFILE_IMAGE_SIZE:
        raise HTTPException(
            status_code=400,
            detail={"profile_picture": ["Maximum size is 2 MB."]},
        )

    try:
        with Image.open(BytesIO(content)) as img:
            width, height = img.size
            detected_format = (img.format or "").upper()
            if not width or not height or detected_format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Invalid image format or dimensions")
            img.verify()
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail={"profile_picture": ["Invalid image file."]},
        ) from exc

    profiles_dir = get_hr_profiles_dir()
    profiles_dir.mkdir(parents=True, exist_ok=True)

    extension = ALLOWED_IMAGE_TYPES[content_type]
    unique_name = f"hr_profile_{uuid4().hex[:12]}{extension}"
    destination = profiles_dir / unique_name
    destination.write_bytes(content)

    return f"hr_profiles/{unique_name}"


def delete_profile_picture(stored_path: str | None) -> None:
    if not stored_path:
        return
    normalized = stored_path.replace("\\", "/").lstrip("/")
    root = get_public_uploads_root()
    resolved = (root / normalized).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        return
    if resolved.is_file():
        try:
            resolved.unlink(missing_ok=True)
        except OSError:
            pass
