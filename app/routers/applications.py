from datetime import datetime, timezone
import os
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from starlette.datastructures import UploadFile

from app.database import get_db
from app.models.application import Application, ApplicationStatus, StatusHistory
from app.models.job import Job, JobStatus
from app.models.user import User
from app.schemas.application import (
    ApplicationCreatePayload,
    ApplicationResponse,
    ApplicationStatusUpdateRequest,
    ApplicationTrackingResponse,
    ApplicationTrackRequest,
    HRApplicationDetailResponse,
)
from app.services.auth_service import require_hr_user
from app.services.rate_limit import enforce_track_rate_limit
from app.services.recruitment_email import (
    send_application_confirmation,
    send_hr_new_application_alert,
    send_status_update_email,
)
from app.services.recruitment_files import (
    delete_resume_file,
    resolve_resume_path,
    sanitize_filename,
    validate_and_save_resume,
)


router = APIRouter(tags=["Applications & Tracking"])


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"true", "1", "yes", "on"}


@router.post(
    "/api/applications/",
    response_model=ApplicationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_application(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "").lower()
    if not content_type.startswith("multipart/form-data"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Multipart form-data is required.",
        )

    form = await request.form(max_files=1, max_fields=20)
    resume = form.get("resume")

    raw_payload = {
        "job": form.get("job"),
        "candidate_name": form.get("candidate_name", ""),
        "email": form.get("email", ""),
        "phone": form.get("phone", ""),
        "total_experience": form.get("total_experience"),
        "current_company": form.get("current_company", ""),
        "portfolio_url": form.get("portfolio_url", ""),
        "cover_note": form.get("cover_note", ""),
        "consent": _parse_bool(form.get("consent")),
    }

    try:
        payload = ApplicationCreatePayload.model_validate(raw_payload)
    except ValidationError as exc:
        field_errors: dict[str, list[str]] = {}
        for err in exc.errors():
            loc = str(err["loc"][0]) if err.get("loc") else "non_field_errors"
            field_errors.setdefault(loc, []).append(err["msg"])
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=field_errors,
        ) from exc

    job = (
        db.query(Job)
        .filter(Job.id == payload.job, Job.status == JobStatus.PUBLISHED.value)
        .first()
    )
    if not job:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"job": ["Selected job is not available or not accepting applications."]},
        )

    existing = (
        db.query(Application.id)
        .filter(
            Application.job_id == job.id,
            func.lower(Application.email) == payload.email.lower(),
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "You have already applied for this job using this email."},
        )

    if not isinstance(resume, UploadFile):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"resume": ["Resume file is required."]},
        )

    resume_path = await validate_and_save_resume(resume)

    try:
        application = Application(
            job_id=job.id,
            candidate_name=payload.candidate_name,
            email=payload.email,
            phone=payload.phone,
            total_experience=payload.total_experience,
            current_company=payload.current_company,
            portfolio_url=payload.portfolio_url,
            cover_note=payload.cover_note,
            consent=payload.consent,
            resume=resume_path,
            status=ApplicationStatus.APPLIED.value,
        )
        db.add(application)
        db.flush()

        random_code = secrets.token_hex(2).upper()
        application.tracking_id = (
            f"HIR-{datetime.now(timezone.utc).year}-{application.id:04d}-{random_code}"
        )

        history = StatusHistory(
            application_id=application.id,
            status=application.status,
            candidate_note="Your application has been received.",
            internal_note="",
        )
        db.add(history)
        db.commit()
        db.refresh(application)

    except IntegrityError as exc:
        db.rollback()
        delete_resume_file(resume_path)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "You have already applied for this job using this email."},
        ) from exc
    except Exception as exc:
        db.rollback()
        delete_resume_file(resume_path)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to submit application.",
        ) from exc

    background_tasks.add_task(
        send_application_confirmation,
        application.candidate_name,
        application.email,
        job.title,
        application.tracking_id,
    )
    background_tasks.add_task(
        send_hr_new_application_alert,
        application.candidate_name,
        application.email,
        application.phone,
        job.title,
        application.tracking_id,
        application.total_experience,
    )

    return application


@router.post("/api/track/", response_model=ApplicationTrackingResponse)
def track_application(
    payload: ApplicationTrackRequest,
    _: None = Depends(enforce_track_rate_limit),
    db: Session = Depends(get_db),
):
    application = (
        db.query(Application)
        .options(joinedload(Application.job), joinedload(Application.status_history))
        .filter(
            func.upper(Application.tracking_id) == payload.tracking_id.strip().upper(),
            func.lower(Application.email) == str(payload.email).strip().lower(),
        )
        .first()
    )

    if not application:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "Invalid tracking ID or email."},
        )

    return application


@router.get("/api/hr/applications/", response_model=list[HRApplicationDetailResponse])
def list_hr_applications(
    job_id: int | None = Query(default=None),
    _: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Application)
        .options(joinedload(Application.status_history))
        .order_by(Application.created_at.desc(), Application.id.desc())
    )
    if job_id is not None:
        query = query.filter(Application.job_id == job_id)

    return query.all()


@router.patch("/api/hr/applications/{application_id}/status/")
def update_application_status(
    application_id: int,
    payload: ApplicationStatusUpdateRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    application = (
        db.query(Application)
        .options(joinedload(Application.job))
        .filter(Application.id == application_id)
        .first()
    )
    if not application:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "Application not found."},
        )

    previous_status = application.status
    application.status = payload.status

    history = StatusHistory(
        application_id=application.id,
        status=payload.status,
        changed_by_id=current_user.id,
        candidate_note=payload.candidate_note,
        internal_note=payload.internal_note,
    )
    db.add(history)
    db.commit()

    if previous_status != payload.status:
        job_title = application.job.title if application.job else "Open Position"
        background_tasks.add_task(
            send_status_update_email,
            application.candidate_name,
            application.email,
            job_title,
            application.tracking_id or "",
            payload.status,
        )

    return {"message": "Application status updated successfully."}


@router.get("/api/hr/applications/{application_id}/resume/")
def download_candidate_resume(
    application_id: int,
    _: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    application = db.query(Application).filter(Application.id == application_id).first()
    if not application or not application.resume:
        raise HTTPException(status_code=404, detail="Resume not found.")

    resolved = resolve_resume_path(application.resume)
    if not resolved:
        raise HTTPException(status_code=404, detail="Resume file not found.")

    filename = sanitize_filename(os.path.basename(application.resume))
    ext = resolved.suffix.lower()
    if ext == ".pdf":
        media_type = "application/pdf"
    elif ext == ".doc":
        media_type = "application/msword"
    else:
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    return FileResponse(
        path=resolved,
        media_type=media_type,
        filename=filename,
    )


@router.delete(
    "/api/hr/applications/{application_id}/",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_application(
    application_id: int,
    _: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    application = db.query(Application).filter(Application.id == application_id).first()
    if not application:
        raise HTTPException(status_code=404, detail="Application not found.")

    resume_path = application.resume
    db.delete(application)
    db.commit()

    delete_resume_file(resume_path)
    return None
