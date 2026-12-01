from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.application import Application
from app.models.job import Job, JobStatus
from app.models.user import User
from app.schemas.job import JobCreate, JobResponse, JobUpdate
from app.services.auth_service import (
    get_current_user_optional,
    is_hr_user,
    require_hr_user,
)


router = APIRouter(prefix="/api/jobs", tags=["Jobs"])


@router.get("/", response_model=list[JobResponse])
def list_jobs(
    current_user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    query = db.query(Job)
    if not is_hr_user(current_user):
        query = query.filter(Job.status == JobStatus.PUBLISHED.value)

    return query.order_by(Job.created_at.desc(), Job.id.desc()).all()


@router.post("/", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobCreate,
    current_user: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    job = Job(
        **payload.model_dump(),
        created_by_id=current_user.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@router.get("/{job_id}/", response_model=JobResponse)
def get_job_detail(
    job_id: int,
    current_user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    query = db.query(Job).filter(Job.id == job_id)
    if not is_hr_user(current_user):
        query = query.filter(Job.status == JobStatus.PUBLISHED.value)

    job = query.first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found.",
        )
    return job


def _apply_job_update(job: Job, payload: JobUpdate, db: Session) -> Job:
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if value is not None or field == "job_code":
            setattr(job, field, value)
    db.commit()
    db.refresh(job)
    return job


@router.patch("/{job_id}/", response_model=JobResponse)
def patch_job(
    job_id: int,
    payload: JobUpdate,
    _: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found.",
        )
    return _apply_job_update(job, payload, db)


@router.put("/{job_id}/", response_model=JobResponse)
def put_job(
    job_id: int,
    payload: JobCreate,
    _: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found.",
        )
    for field, value in payload.model_dump().items():
        setattr(job, field, value)
    db.commit()
    db.refresh(job)
    return job


@router.delete("/{job_id}/", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(
    job_id: int,
    _: User = Depends(require_hr_user),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found.",
        )

    has_applications = (
        db.query(Application.id).filter(Application.job_id == job.id).first() is not None
    )
    if has_applications:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": (
                    "Cannot delete this job because candidates have already applied. "
                    "Close the job instead."
                )
            },
        )

    db.delete(job)
    db.commit()
    return None
