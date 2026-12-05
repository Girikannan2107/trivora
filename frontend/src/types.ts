export type MemoryType =
  | "DECISION"
  | "REJECTED_DECISION"
  | "PROBLEM_SOLUTION"
  | "CONSTRAINT_CHANGE";

export type MemoryStatus = "ACTIVE" | "SUPERSEDED" | "REVOKED_CANDIDATE";

export type RelationType =
  | "SUPERSEDES"
  | "SOLVES"
  | "INVALIDATES_CONSTRAINT"
  | "RELATED_TO";

export interface MemoryNode {
  id: string;
  document_id: string;
  memory_type: MemoryType;
  summary: string;
  rationale_or_constraint: string;
  status: MemoryStatus;
  project_name: string;
  team_name: string;
  memory_date: string;
  confidence_score: number;
  doc_title?: string | null;
  original_language?: string | null;
}

export interface EdgeRecord {
  id: string;
  source_memory_id: string;
  target_memory_id: string;
  relation_type: RelationType;
  reasoning: string;
  created_at: string;
}

export interface DocumentSummary {
  id: string;
  title: string;
  source_type: string;
  project_name: string;
  team_name: string;
  original_language: string;
  doc_date: string;
}

export interface GraphResponse {
  nodes: MemoryNode[];
  edges: EdgeRecord[];
  documents: DocumentSummary[];
}

export interface DejaVuEvolutionItem {
  edge_id: string;
  relation_type: RelationType;
  reasoning: string;
  related_memory_id: string;
  related_summary: string;
  related_project: string;
  related_team: string;
  related_date: string;
  related_doc_title: string;
}

export interface DejaVuAlertCard {
  memory_id: string;
  memory_type: MemoryType;
  status: MemoryStatus;
  past_match: string;
  past_project: string;
  past_team: string;
  past_date: string;
  why_it_happened_then: string;
  what_has_changed_since: string;
  recommended_action: string;
  evolution_edges: DejaVuEvolutionItem[];
  relevance_score: number;
  score_breakdown: {
    pgvector_similarity: number;
    keyword_overlap: number;
    graph_edge_boost: number;
  };
  source_doc_id: string;
  source_doc_title: string;
  original_language: string;
}

export interface DejaVuResponse {
  query_text: string;
  current_project: string;
  deja_vu_detected: boolean;
  alerts: DejaVuAlertCard[];
  documents_referenced_count: number;
  projects_referenced_count: number;
  top_relevance_score: number;
}

export interface PipelineStepStatus {
  step: string;
  status: "completed" | "skipped" | "stubbed";
  detail: string;
}

export interface ExtractedEntity {
  name: string;
  category: "Systems" | "Tools" | "People" | "Metrics";
  context: string;
}

export interface MentalModelUpdate {
  new_memory_id: string;
  target_memory_id: string;
  relation_type: RelationType;
  target_new_status: MemoryStatus | null;
  reasoning: string;
  similarity: number;
}

export interface RulesetRejection {
  rule_id: string;
  reason: string;
  candidate_summary: string;
  confidence_score: number;
}

export interface RulesetAuditResult {
  accepted_count: number;
  rejected_count: number;
  rejections: RulesetRejection[];
  enforced_rules: string[];
}

export interface RulesetPolicy {
  hub_domain: string;
  min_confidence_score: number;
  min_summary_chars: number;
  min_rationale_chars: number;
  duplicate_jaccard_threshold: number;
  rules: {
    id: string;
    name: string;
    description: string;
  }[];
}

export interface IngestResponse {
  document: DocumentSummary & {
    author: string;
    raw_text: string;
    translated_text: string;
    created_at: string;
  };
  pipeline_steps: PipelineStepStatus[];
  entities: ExtractedEntity[];
  memories_created: MemoryNode[];
  filtered_low_confidence_count: number;
  ruleset_audit?: RulesetAuditResult | null;
  mental_model_updates: MentalModelUpdate[];
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface CitationSource {
  memory_id: string;
  document_id: string;
  doc_title: string;
  doc_date: string;
  project_name: string;
  team_name: string;
  memory_type: MemoryType;
  status: MemoryStatus;
  summary: string;
  rationale_or_constraint: string;
  relevance: number;
  hop_depth: number;
}

export interface AskResponse {
  answer: string;
  grounding_score: number;
  grounding_explanation: string;
  citations: CitationSource[];
  traversed_edges_count: number;
}

export interface SystemStatusResponse {
  connectors: Record<string, { configured: boolean; mode: string; [key: string]: unknown }>;
  counts: {
    documents: number;
    memories: number;
    edges: number;
    active_memories: number;
    superseded_memories: number;
    revoked_candidates: number;
  };
}
