"""Pydantic schemas and domain models for Project Echo."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

SourceType = Literal["pdf", "pptx", "transcript", "scan", "text"]
MemoryType = Literal["DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"]
MemoryStatus = Literal["ACTIVE", "SUPERSEDED", "REVOKED_CANDIDATE"]
RelationType = Literal["SUPERSEDES", "SOLVES", "INVALIDATES_CONSTRAINT", "RELATED_TO"]


class DocumentRecord(BaseModel):
    id: str
    title: str
    source_type: SourceType
    project_name: str
    team_name: str
    author: str = "Unknown"
    original_language: str = "en"
    raw_text: str
    translated_text: str
    doc_date: datetime
    created_at: datetime


class MemoryRecord(BaseModel):
    id: str
    document_id: str
    memory_type: MemoryType
    summary: str
    rationale_or_constraint: str
    status: MemoryStatus = "ACTIVE"
    project_name: str
    team_name: str
    memory_date: datetime
    confidence_score: float = Field(ge=0.0, le=1.0)
    embedding: Optional[List[float]] = None
    # Enriched join fields
    doc_title: Optional[str] = None
    original_language: Optional[str] = None
    similarity: Optional[float] = None


class EdgeRecord(BaseModel):
    id: str
    source_memory_id: str
    target_memory_id: str
    relation_type: RelationType
    reasoning: str
    created_at: datetime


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
    analyzer_mode: str = "gemma4"


class PipelineStepStatus(BaseModel):
    step: str
    status: Literal["completed", "skipped", "stubbed"]
    detail: str


class IngestTextRequest(BaseModel):
    title: str
    source_type: SourceType = "text"
    project_name: str
    team_name: str
    author: str = "Engineering Team"
    doc_date: Optional[datetime] = None
    content: str


class MentalModelUpdate(BaseModel):
    new_memory_id: str
    target_memory_id: str
    relation_type: RelationType
    target_new_status: Optional[MemoryStatus] = None
    reasoning: str
    similarity: float


class RulesetRejection(BaseModel):
    rule_id: str
    reason: str
    candidate_summary: str
    confidence_score: float


class RulesetAuditResult(BaseModel):
    accepted_count: int
    rejected_count: int
    rejections: List[RulesetRejection] = Field(default_factory=list)
    enforced_rules: List[str] = Field(default_factory=list)


class IngestResponse(BaseModel):
    document: DocumentRecord
    pipeline_steps: List[PipelineStepStatus]
    entities: List[ExtractedEntity]
    memories_created: List[MemoryRecord]
    filtered_low_confidence_count: int
    ruleset_audit: Optional[RulesetAuditResult] = None
    mental_model_updates: List[MentalModelUpdate]


class DejaVuRequest(BaseModel):
    current_project: str = "Current Initiative"
    query_text: str = Field(min_length=3)
    top_k: int = Field(default=5, ge=1, le=20)


class DejaVuEvolutionItem(BaseModel):
    edge_id: str
    relation_type: RelationType
    reasoning: str
    related_memory_id: str
    related_summary: str
    related_project: str
    related_team: str
    related_date: datetime
    related_doc_title: str


class DejaVuAlertCard(BaseModel):
    memory_id: str
    memory_type: MemoryType
    status: MemoryStatus
    past_match: str
    past_project: str
    past_team: str
    past_date: datetime
    why_it_happened_then: str
    what_has_changed_since: str
    recommended_action: str
    evolution_edges: List[DejaVuEvolutionItem] = Field(default_factory=list)
    relevance_score: float
    score_breakdown: Dict[str, float]
    source_doc_id: str
    source_doc_title: str
    original_language: str = "en"


class DejaVuResponse(BaseModel):
    query_text: str
    current_project: str
    deja_vu_detected: bool
    alerts: List[DejaVuAlertCard]
    documents_referenced_count: int
    projects_referenced_count: int
    top_relevance_score: float


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AskRequest(BaseModel):
    question: str = Field(min_length=2)
    project_filter: Optional[str] = None
    history: List[ChatMessage] = Field(default_factory=list)


class CitationSource(BaseModel):
    memory_id: str
    document_id: str
    doc_title: str
    doc_date: str
    project_name: str
    team_name: str
    memory_type: MemoryType
    status: MemoryStatus
    summary: str
    rationale_or_constraint: str
    relevance: float
    hop_depth: int = 0


class AskResponse(BaseModel):
    answer: str
    grounding_score: int = Field(ge=0, le=100)
    grounding_explanation: str
    citations: List[CitationSource]
    traversed_edges_count: int
