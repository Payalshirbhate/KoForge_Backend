from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


JobStatusLiteral = Literal["draft", "published", "closed"]


class JobBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=150)
    job_code: str | None = Field(default=None, max_length=40)
    department: str = Field(default="", max_length=100)
    location: str = Field(default="", max_length=120)
    employment_type: str = Field(default="Full-time", max_length=60)
    experience_level: str = Field(default="", max_length=60)
    key_skills: str = Field(default="", max_length=255)
    description: str = Field(min_length=1)
    requirements: str = Field(default="")
    status: JobStatusLiteral = "draft"


class JobCreate(JobBase):
    pass


class JobUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=150)
    job_code: str | None = Field(default=None, max_length=40)
    department: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=120)
    employment_type: str | None = Field(default=None, max_length=60)
    experience_level: str | None = Field(default=None, max_length=60)
    key_skills: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, min_length=1)
    requirements: str | None = None
    status: JobStatusLiteral | None = None


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_code: str | None = None
    title: str
    department: str
    location: str
    employment_type: str
    experience_level: str
    key_skills: str
    description: str
    requirements: str
    status: str
    created_at: datetime
    updated_at: datetime


class JobMinimalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_code: str | None = None
    title: str
    department: str
    location: str
    employment_type: str
