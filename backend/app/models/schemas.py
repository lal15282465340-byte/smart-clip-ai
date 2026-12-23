from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, FiniteFloat, StrictInt


class Options(BaseModel):
    mode: Literal["auto", "custom"] = "auto"
    instruction: str = ""
    target_duration: Literal[30, 60, 90] = 60
    max_clips: int = Field(default=3, ge=1, le=3)
    aspect_ratio: Literal["9:16", "16:9"] = "9:16"
    subtitles: bool = True


class Segment(BaseModel):
    id: StrictInt
    start: FiniteFloat = Field(ge=0)
    end: FiniteFloat
    text: str = Field(pattern=r"\S")


class Candidate(BaseModel):
    start_segment: StrictInt
    end_segment: StrictInt
    title: str = Field(pattern=r"\S")
    reason: str = Field(pattern=r"\S")
    score: FiniteFloat = Field(ge=0, le=100)


class Analysis(BaseModel):
    clips: list[Candidate]
    message: str = ""


class Accepted(BaseModel):
    job_id: UUID
    status: Literal["queued"] = "queued"


class Status(BaseModel):
    job_id: UUID
    status: Literal["queued", "transcribing", "analyzing", "editing", "completed", "failed"]
    progress: int = Field(ge=0, le=100)
    message: str
    error_message: str | None
    is_mock: bool


class Clip(BaseModel):
    clip_id: str
    title: str
    reason: str
    score: float
    start: float
    end: float
    duration: float
    video_url: str
    subtitle_url: str


class Results(BaseModel):
    job_id: UUID
    clips: list[Clip]
    message: str
    is_mock: bool
