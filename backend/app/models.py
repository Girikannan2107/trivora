"""Shared pydantic schemas for TRIVORA."""

from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

SourceType = Literal["pdf", "pptx", "transcript", "scan", "text"]
MemoryType = Literal["DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"]
MemoryStatus = Literal["ACTIVE", "SUPERSEDED", "REVOKED_CANDIDATE"]
RelationType = Literal["SUPERSEDES", "SOLVES", "INVALIDATES_CONSTRAINT", "RELATED_TO"]
Role = Literal["admin", "analyst", "learner"]

MEMORY_TYPES = ["DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"]


class ExtractedEntity(BaseModel):
    name: str
    category: Literal["Systems", "Tools", "People", "Metrics"]
    context: str = ""


class ExtractedKnowledgeUnit(BaseModel):
    memory_type: MemoryType
    summary: str
    rationale_or_constraint: str
    confidence_score: float = Field(ge=0.0, le=1.0)


class DualLevelExtractionResult(BaseModel):
    entities: List[ExtractedEntity] = Field(default_factory=list)
    knowledge_units: List[ExtractedKnowledgeUnit] = Field(default_factory=list)
    filtered_low_confidence: int = 0
    analyzer_mode: str = "gemma"


class PipelineStepStatus(BaseModel):
    step: str
    status: Literal["completed", "skipped", "stubbed", "failed", "unavailable"]
    detail: str


# ---- request bodies -------------------------------------------------------

class LoginRequest(BaseModel):
    username: str
    password: str
    workspace: Optional[Literal["workspace", "admin"]] = None


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class IngestTextRequest(BaseModel):
    title: str = Field(min_length=3)
    source_type: SourceType = "text"
    project_name: str = Field(min_length=2)
    team_name: str = Field(min_length=2)
    author: str = "Program Team"
    doc_date: Optional[datetime] = None
    content: str = Field(min_length=20)


class DecideRequest(BaseModel):
    decision: Literal["confirm", "reject", "need_info"]
    note: str = ""


class DejaVuRequest(BaseModel):
    current_project: str = "New proposal"
    query_text: str = Field(min_length=3)
    top_k: int = Field(default=5, ge=1, le=20)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AskRequest(BaseModel):
    question: str = Field(min_length=2)
    project_filter: Optional[str] = None
    history: List[ChatMessage] = Field(default_factory=list)


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2)
    email: str = ""
    role: Role = "analyst"
    password: str = Field(min_length=8)


class UserUpdate(BaseModel):
    role: Optional[Role] = None
    active: Optional[bool] = None
    full_name: Optional[str] = None
    reset_password: Optional[str] = Field(default=None, min_length=8)


class CourseCreate(BaseModel):
    title: str = Field(min_length=3)
    description: str = ""
    space: Optional[str] = None
    memory_ids: List[str] = Field(default_factory=list)


class ProgressRequest(BaseModel):
    lesson_id: str
    answer: Optional[str] = None


class SettingsUpdate(BaseModel):
    values: dict
