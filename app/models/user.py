from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(150), unique=True, nullable=False, index=True)
    email = Column(String(254), nullable=False, server_default="")
    first_name = Column(String(150), nullable=False, server_default="")
    last_name = Column(String(150), nullable=False, server_default="")
    password_hash = Column(String(255), nullable=False)
    is_staff = Column(Boolean, nullable=False, server_default=text("false"))
    is_superuser = Column(Boolean, nullable=False, server_default=text("false"))
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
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

    hr_profile = relationship(
        "HRProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    jobs_created = relationship("Job", back_populates="created_by")


class HRProfile(Base):
    __tablename__ = "hr_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    profile_picture = Column(String(500), nullable=True)

    user = relationship("User", back_populates="hr_profile")
