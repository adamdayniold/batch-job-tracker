from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class JobCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class JobOut(BaseModel):
    id: int
    name: str
    description: str | None
    created_at: datetime


class RunOut(BaseModel):
    id: int
    job_id: int
    status: str
    started_at: datetime
    finished_at: datetime | None
    error_message: str | None


class RunFinish(BaseModel):
    status: Literal["succeeded", "failed"]
    error_message: str | None = Field(default=None, max_length=1000)
