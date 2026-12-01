from enum import Enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class ApplicationStatus(str, Enum):
    APPLIED = "applied"
    UNDER_REVIEW = "under_review"
    SHORTLISTED = "shortlisted"
    ON_HOLD = "on_hold"
    SELECTED = "selected"
    REJECTED = "rejected"


APPLICATION_STATUS_LABELS = {
    ApplicationStatus.APPLIED.value: "Applied",
    ApplicationStatus.UNDER_REVIEW.value: "Under review",
    ApplicationStatus.SHORTLISTED.value: "Shortlisted",
    ApplicationStatus.ON_HOLD.value: "On hold",
    ApplicationStatus.SELECTED.value: "Selected",
    ApplicationStatus.REJECTED.value: "Rejected",
}


class Application(Base):
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(
        Integer,
        ForeignKey("jobs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    candidate_name = Column(String(150), nullable=False)
    email = Column(String(254), nullable=False)
    phone = Column(String(20), nullable=False)
    total_experience = Column(Float, nullable=True)
    current_company = Column(String(150), nullable=False, server_default="")
    portfolio_url = Column(String(500), nullable=False, server_default="")
    cover_note = Column(Text, nullable=False, server_default="")
    consent = Column(Boolean, nullable=False, server_default=text("true"))
    resume = Column(String(500), nullable=False)
    tracking_id = Column(String(30), unique=True, nullable=True)
    status = Column(
        String(20),
        nullable=False,
        server_default=ApplicationStatus.APPLIED.value,
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    job = relationship("Job", back_populates="applications")
    status_history = relationship(
        "StatusHistory",
        back_populates="application",
        order_by="StatusHistory.changed_at.asc()",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("job_id", "email", name="unique_job_email"),
        Index("ix_applications_status_created_at", "status", created_at.desc()),
        Index("ix_applications_email", "email"),
    )


class StatusHistory(Base):
    __tablename__ = "status_histories"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(
        Integer,
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    status = Column(String(20), nullable=False)
    changed_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    candidate_note = Column(Text, nullable=False, server_default="")
    internal_note = Column(Text, nullable=False, server_default="")
    changed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    application = relationship("Application", back_populates="status_history")
    changed_by = relationship("User")
