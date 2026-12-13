from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class CitationPassage(BaseModel):
    chunk_id: str
    snippet: str


class Citation(BaseModel):
    source: str
    title: str
    source_url: str | None = None
    snippet: str
    passages: list[CitationPassage] = Field(default_factory=list)
    chunk_id: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    lexical_score: float | None = None
    semantic_score: float | None = None
    fused_score: float | None = None


    @field_validator("source_url")
    @classmethod
    def external_source_link(cls, value: str | None) -> str | None:
        # Historical citations may identify an internal source by name.
        return value if value and value.startswith(("https://", "http://")) else None


class RagSearchRequest(BaseModel):
    question: str
    limit: int = Field(default=5, ge=1, le=10)


class RagSearchOut(BaseModel):
    query: str
    results: list[Citation]


class FoodContext(BaseModel):
    food_key: str = Field(max_length=64)
    nutrients: list[str] = Field(max_length=13)


class ChatRequest(BaseModel):
    follow_up: FoodContext | None = None
    question: str
    barcode: str | None = None
    version: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class NutrientFact(BaseModel):
    label: str
    amount: str
    basis: str | None = None
    calculation: str | None = None


class FoodReading(BaseModel):
    name: str
    citation: int | None = None
    facts: list[NutrientFact] = Field(default_factory=list)


class AllergenReading(BaseModel):
    present: list[str]
    possible: list[str]
    unknown: list[str]


class NutritionReading(BaseModel):
    allergens: AllergenReading | None = None
    introduction: str | None = None
    basis: str | None = None
    items: list[FoodReading] = Field(default_factory=list)
    comparison: str | None = None
    note: str | None = None


class ChatResponse(BaseModel):
    follow_up: FoodContext | None = None
    nutrition: NutritionReading | None = None
    explanation: str | None = None
    product_evidence: dict | None = None
    route: str
    answer: str
    citations: list[Citation]
    abstained: bool = False
    partial: bool = False
    disclaimer: str
    retrieval_strategy: str = "lexical_fallback"
    release_version: str | None = None
    retrieval_ms: float | None = None
    retrieval_trace: dict | None = None


class AdminDocumentIn(BaseModel):
    filename: str
    title: str
    metadata: dict
    content: str


class AdminDocumentOut(AdminDocumentIn):
    id: str
    status: str
    content_hash: str | None = None
    version: int = 1


class RagIngestRequest(BaseModel):
    version: str | None = Field(default=None, min_length=3, max_length=64)
    publish: bool = False


class RagReleaseOut(BaseModel):
    id: str
    version: str
    status: str
    manifest_hash: str
    pipeline_run_id: str
    document_count: int
    chunk_count: int
    metrics: dict
    created_at: datetime
    published_at: datetime | None = None


class PipelineRunOut(BaseModel):
    id: str
    pipeline: str
    status: str
    config: dict
    input_count: int
    output_count: int
    rejected_count: int
    metrics: dict
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None


class EvaluationRunOut(BaseModel):
    id: str
    release_id: str | None
    dataset_name: str
    dataset_hash: str
    metrics: dict
    case_results: list[dict]
    created_at: datetime


class EvaluationGateOut(BaseModel):
    passed: bool
    release_id: str
    evaluation_run_id: str
    thresholds: dict[str, float]
    metrics: dict
    failures: list[dict]
