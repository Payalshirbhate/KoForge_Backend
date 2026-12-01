from enum import Enum

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class JobStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_code = Column(String(40), nullable=True)
    title = Column(String(150), nullable=False)
    department = Column(String(100), nullable=False, server_default="")
    location = Column(String(120), nullable=False, server_default="")
    employment_type = Column(String(60), nullable=False, server_default="Full-time")
    experience_level = Column(String(60), nullable=False, server_default="")
    key_skills = Column(String(255), nullable=False, server_default="")
    description = Column(Text, nullable=False)
    requirements = Column(Text, nullable=False, server_default="")
    status = Column(
        String(20),
        nullable=False,
        server_default=JobStatus.DRAFT.value,
        index=True,
    )
    created_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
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

    created_by = relationship("User", back_populates="jobs_created")
    applications = relationship("Application", back_populates="job")
