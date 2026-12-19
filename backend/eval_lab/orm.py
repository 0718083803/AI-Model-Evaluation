"""SQLAlchemy ORM entities.

Design rules
------------
* Stable string IDs with a type prefix (``doc_``, ``q_`` ...).
* Historical records are append-only where results depend on them: reference answers and
  rubrics are versioned rows; published benchmark versions store a frozen snapshot of every
  question, so editing a question never changes old experiment results.
* JSON columns hold structured, schema-validated (Pydantic) payloads.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, new_id, utcnow


def _id(prefix: str):
    return mapped_column(String(40), primary_key=True, default=lambda: new_id(prefix))


def _created():
    return mapped_column(DateTime, default=utcnow, nullable=False)


# ------------------------------------------------------------------ workspaces
class Workspace(Base):
    """An isolated evaluation area. The seeded ``education`` workspace owns all pre-existing
    educational records; other workspaces start empty and never see its datasets/experiments
    unless a record is explicitly duplicated into them."""

    __tablename__ = "workspaces"
    id: Mapped[str] = _id("ws_")
    name: Mapped[str] = mapped_column(String(200), unique=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="general")  # general | education
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = _created()


# ------------------------------------------------------------------ providers & models
class ProviderConfig(Base):
    """An AI service endpoint (judge, generator, or remote model host). Secrets are referenced
    by name only (``api_key_ref``); the key itself lives in the OS keyring / env."""

    __tablename__ = "provider_configs"
    id: Mapped[str] = _id("prv_")
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))  # openai_compat | ollama | llamacpp_server | mock
    base_url: Mapped[str | None] = mapped_column(String(500))
    model_name: Mapped[str | None] = mapped_column(String(300))
    api_key_ref: Mapped[str | None] = mapped_column(String(200))
    is_external: Mapped[bool] = mapped_column(Boolean, default=True)  # sends data off this machine
    timeout_s: Mapped[float] = mapped_column(Float, default=120.0)
    max_tokens: Mapped[int] = mapped_column(Integer, default=2048)
    temperature: Mapped[float] = mapped_column(Float, default=0.0)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = _created()


class LLMModel(Base):
    __tablename__ = "models"
    id: Mapped[str] = _id("mdl_")
    name: Mapped[str] = mapped_column(String(300))
    publisher: Mapped[str | None] = mapped_column(String(200))
    source_type: Mapped[str] = mapped_column(String(40))  # huggingface | direct_url | local_import | ollama | openai_compat
    repo_id: Mapped[str | None] = mapped_column(String(300))
    source_url: Mapped[str | None] = mapped_column(String(1000))
    architecture: Mapped[str | None] = mapped_column(String(100))
    parameter_count: Mapped[int | None] = mapped_column(Integer)
    file_format: Mapped[str | None] = mapped_column(String(40))
    quantization: Mapped[str | None] = mapped_column(String(40))
    licence: Mapped[str | None] = mapped_column(String(200))
    context_length: Mapped[int | None] = mapped_column(Integer)
    version: Mapped[str | None] = mapped_column(String(100))
    runtime: Mapped[str] = mapped_column(String(40), default="llamacpp_server")
    provider_config_id: Mapped[str | None] = mapped_column(ForeignKey("provider_configs.id"))
    remote_model_name: Mapped[str | None] = mapped_column(String(300))  # for ollama/openai_compat
    verification_status: Mapped[str] = mapped_column(String(40), default="unverified")
    # unverified | metadata_ok | load_ok | test_prompt_ok | failed | unsupported_format
    compatibility: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    gguf_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    notes: Mapped[str | None] = mapped_column(Text)
    installed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = _created()
    files: Mapped[list["ModelFile"]] = relationship(back_populates="model", cascade="all, delete-orphan")


class ModelFile(Base):
    __tablename__ = "model_files"
    id: Mapped[str] = _id("mf_")
    model_id: Mapped[str] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(1000))
    filename: Mapped[str] = mapped_column(String(500))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    expected_sha256: Mapped[str | None] = mapped_column(String(64))
    managed: Mapped[bool] = mapped_column(Boolean, default=False)  # True = lives in managed models dir
    download_url: Mapped[str | None] = mapped_column(String(1000))
    provenance: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(40), default="present")  # present | downloading | missing | checksum_mismatch
    created_at: Mapped[datetime] = _created()
    model: Mapped[LLMModel] = relationship(back_populates="files")


class ModelConfigProfile(Base):
    """Reusable generation/runtime settings ("experiment profile")."""

    __tablename__ = "model_configs"
    id: Mapped[str] = _id("mcfg_")
    name: Mapped[str] = mapped_column(String(200))
    model_id: Mapped[str | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = _created()


# ------------------------------------------------------------------ documents
class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = _id("doc_")
    path: Mapped[str] = mapped_column(String(1500), unique=True)
    library_root: Mapped[str] = mapped_column(String(1500))
    filename: Mapped[str] = mapped_column(String(500))
    ext: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    mtime: Mapped[float] = mapped_column(Float)
    page_count: Mapped[int | None] = mapped_column(Integer)
    text_kind: Mapped[str | None] = mapped_column(String(20))  # digital | scanned | mixed | text | image
    extraction_status: Mapped[str] = mapped_column(String(30), default="pending")
    # pending | extracted | needs_ocr | partial | failed | unsupported
    extraction_error: Mapped[str | None] = mapped_column(Text)
    duplicate_of: Mapped[str | None] = mapped_column(String(40))
    review_status: Mapped[str] = mapped_column(String(30), default="pending")  # pending | approved | rejected
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    pages: Mapped[list["ExtractedPage"]] = relationship(cascade="all, delete-orphan", order_by="ExtractedPage.page_number")
    classifications: Mapped[list["DocumentClassification"]] = relationship(
        cascade="all, delete-orphan", order_by="DocumentClassification.created_at"
    )
    provenance: Mapped["DocumentProvenance | None"] = relationship(cascade="all, delete-orphan", uselist=False)


class ExtractedPage(Base):
    __tablename__ = "extracted_pages"
    id: Mapped[str] = _id("pg_")
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)  # 1-based
    text: Mapped[str] = mapped_column(Text, default="")
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    method: Mapped[str] = mapped_column(String(20))  # text | ocr | none
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    image_count: Mapped[int] = mapped_column(Integer, default=0)


class DocumentClassification(Base):
    """Append-only: the latest row is current. Manual corrections add a row with method=manual."""

    __tablename__ = "document_classifications"
    id: Mapped[str] = _id("dcl_")
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    doc_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str | None] = mapped_column(String(500))
    subject: Mapped[str | None] = mapped_column(String(100))
    level: Mapped[str | None] = mapped_column(String(100))
    exam_board: Mapped[str | None] = mapped_column(String(100))
    exam_year: Mapped[int | None] = mapped_column(Integer)
    paper_number: Mapped[str | None] = mapped_column(String(20))
    publisher: Mapped[str | None] = mapped_column(String(200))
    author: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str | None] = mapped_column(String(50))
    field_confidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    method: Mapped[str] = mapped_column(String(20))  # rules | llm | manual
    created_at: Mapped[datetime] = _created()


PERMISSION_STATES = [
    "UNKNOWN",
    "PUBLIC_DOWNLOAD_ONLY",
    "RESTRICTED",
    "PERMISSION_PENDING",
    "PERMISSION_GRANTED",
    "ORIGINAL_USER_CREATED",
    "PUBLIC_DOMAIN",
    "OTHER_VERIFIED_LICENCE",
]


class DocumentProvenance(Base):
    __tablename__ = "document_provenance"
    id: Mapped[str] = _id("prov_")
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    original_source: Mapped[str | None] = mapped_column(String(1000))
    acquisition_date: Mapped[str | None] = mapped_column(String(40))
    licence: Mapped[str | None] = mapped_column(String(300))
    permission_status: Mapped[str] = mapped_column(String(40), default="UNKNOWN")
    allowed_usage: Mapped[str | None] = mapped_column(Text)
    extraction_permitted: Mapped[bool | None] = mapped_column(Boolean)  # None = unknown
    adaptation_permitted: Mapped[bool | None] = mapped_column(Boolean)
    redistribution_permitted: Mapped[bool | None] = mapped_column(Boolean)
    external_processing_permitted: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(30), default="pending")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


# ------------------------------------------------------------------ questions
QUESTION_STATUSES = ["DRAFT", "GENERATED", "PENDING_REVIEW", "APPROVED", "REJECTED", "NEEDS_REVISION", "RETIRED"]
QUESTION_TYPES = [
    "multiple_choice", "short_answer", "definition", "explanation", "structured", "calculation",
    "problem_solving", "application", "interpretation", "diagram",
]


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[str] = _id("q_")
    origin: Mapped[str] = mapped_column(String(30))  # exam_extracted | textbook_generated | manual
    source_document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    source_pages: Mapped[list[int]] = mapped_column(JSON, default=list)
    source_passage: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("questions.id", ondelete="SET NULL"))
    question_number: Mapped[str | None] = mapped_column(String(40))
    section: Mapped[str | None] = mapped_column(String(100))
    stem_context: Mapped[str | None] = mapped_column(Text)  # shared stem of parent question
    question_text: Mapped[str] = mapped_column(Text)
    question_type: Mapped[str] = mapped_column(String(30), default="short_answer")
    options: Mapped[dict[str, str] | None] = mapped_column(JSON)  # MCQ: {"A": "...", ...}
    marks: Mapped[float | None] = mapped_column(Float)
    marks_source: Mapped[str | None] = mapped_column(String(30))  # printed | inferred | generated | manual
    subject: Mapped[str | None] = mapped_column(String(100), index=True)
    topic: Mapped[str | None] = mapped_column(String(200))
    level: Mapped[str | None] = mapped_column(String(100))
    difficulty: Mapped[str | None] = mapped_column(String(20))  # easy | medium | hard
    language: Mapped[str] = mapped_column(String(50), default="English")
    learning_objective: Mapped[str | None] = mapped_column(Text)
    objective_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    exam_year: Mapped[int | None] = mapped_column(Integer)
    has_diagram: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), default="DRAFT", index=True)
    generated_by: Mapped[str | None] = mapped_column(String(300))  # provider/model that generated it
    flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    validation: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    auto_scorable: Mapped[bool] = mapped_column(Boolean, default=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    # --- free-model dataset generation metadata (migration 2) ---
    # SYNTHETIC_BENCHMARK_QUESTION (newly written from a textbook) | SOURCE_EXAM_QUESTION (extracted
    # original wording) | MANUAL_QUESTION. A synthetic question is never presented as an official exam question.
    record_label: Mapped[str | None] = mapped_column(String(40))
    subtopic: Mapped[str | None] = mapped_column(String(200))
    form: Mapped[str | None] = mapped_column(String(40))
    generation_model_id: Mapped[str | None] = mapped_column(String(40))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    generation_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    generation_batch_id: Mapped[str | None] = mapped_column(String(40), index=True)
    # unverified | verified_agree | verified_agree_non_independent | disagreement | verifier_uncertain | verification_failed
    verification_status: Mapped[str | None] = mapped_column(String(40), default="unverified")
    exam_board: Mapped[str | None] = mapped_column(String(100))
    exam_session: Mapped[str | None] = mapped_column(String(60))
    paper_number: Mapped[str | None] = mapped_column(String(20))
    subquestion_number: Mapped[str | None] = mapped_column(String(40))
    visual_refs: Mapped[list[str]] = mapped_column(JSON, default=list)
    content_hash: Mapped[str | None] = mapped_column(String(40), index=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


RECORD_LABELS = {"textbook_generated": "SYNTHETIC_BENCHMARK_QUESTION", "exam_extracted": "SOURCE_EXAM_QUESTION",
                 "manual": "MANUAL_QUESTION"}
#: human review status as named in the dataset specification -> internal question status
HUMAN_REVIEW_STATUS = {"PENDING_REVIEW": "pending", "GENERATED": "pending", "DRAFT": "pending", "APPROVED": "approved",
                       "REJECTED": "rejected", "NEEDS_REVISION": "needs_revision", "RETIRED": "retired"}


class GenerationBatch(Base):
    """One controlled generation run (textbook questions, exam answers or verification)."""

    __tablename__ = "generation_batches"
    id: Mapped[str] = _id("gb_")
    kind: Mapped[str] = mapped_column(String(30))  # textbook | exam_answers | verification
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    model_id: Mapped[str | None] = mapped_column(String(40))
    provider_config_id: Mapped[str | None] = mapped_column(String(40))
    model_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # complete generation configuration
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    # pending | running | paused | completed | completed_with_failures | failed | cancelled
    status: Mapped[str] = mapped_column(String(30), default="pending")
    job_id: Mapped[str | None] = mapped_column(String(40))
    counts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    chunks: Mapped[list["GenerationChunk"]] = relationship(cascade="all, delete-orphan", order_by="GenerationChunk.idx")


class GenerationChunk(Base):
    """A unit of work inside a batch: a passage (textbook) or a question (exam answers / verification).
    Saved as soon as it finishes so a later failure never loses earlier results."""

    __tablename__ = "generation_chunks"
    __table_args__ = (UniqueConstraint("batch_id", "idx"),)
    id: Mapped[str] = _id("gc_")
    batch_id: Mapped[str] = mapped_column(ForeignKey("generation_batches.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    pages: Mapped[list[int]] = mapped_column(JSON, default=list)
    passage_ref: Mapped[str | None] = mapped_column(String(300))
    chapter: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str | None] = mapped_column(Text)
    question_id: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | running | done | failed | blocked
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    raw_output: Mapped[str | None] = mapped_column(Text)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    structural_issues: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_question_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class QuestionVerification(Base):
    """Stage C: a second model's review of a generated answer. Agreement is evidence, never proof."""

    __tablename__ = "question_verifications"
    id: Mapped[str] = _id("qv_")
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    batch_id: Mapped[str | None] = mapped_column(String(40))
    reference_answer_id: Mapped[str | None] = mapped_column(String(40))
    generator_model: Mapped[str | None] = mapped_column(String(300))
    generator_prompt_version: Mapped[str | None] = mapped_column(String(40))
    verifier_model_id: Mapped[str | None] = mapped_column(String(40))
    verifier_model: Mapped[str | None] = mapped_column(String(300))
    verifier_prompt_version: Mapped[str | None] = mapped_column(String(40))
    independent: Mapped[bool] = mapped_column(Boolean, default=False)
    verdict: Mapped[str] = mapped_column(String(30))  # agree | disagree | uncertain | error
    disagreements: Mapped[list[str]] = mapped_column(JSON, default=list)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = _created()


class ReferenceAnswer(Base):
    """Versioned. Generated answers are never official; ``is_official`` is only true for a
    permitted, imported official marking scheme."""

    __tablename__ = "reference_answers"
    id: Mapped[str] = _id("ra_")
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    answer_text: Mapped[str] = mapped_column(Text, default="")
    working: Mapped[str | None] = mapped_column(Text)
    alternatives: Mapped[list[str]] = mapped_column(JSON, default=list)
    misconceptions: Mapped[list[str]] = mapped_column(JSON, default=list)
    correct_option: Mapped[str | None] = mapped_column(String(5))
    numeric_answer: Mapped[float | None] = mapped_column(Float)
    numeric_tolerance: Mapped[float | None] = mapped_column(Float)  # absolute
    numeric_rel_tolerance: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(50))
    source: Mapped[str] = mapped_column(String(30))  # generated | manual | official_scheme
    generated_by: Mapped[str | None] = mapped_column(String(300))
    is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class MarkingRubric(Base):
    __tablename__ = "marking_rubrics"
    id: Mapped[str] = _id("rub_")
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # [{id, description, marks}]
    total_marks: Mapped[float] = mapped_column(Float, default=0)
    # "all": criteria marks sum to total. "pool": any creditable points, capped at total_marks
    # (e.g. "list any four ...", where more valid points exist than marks).
    mode: Mapped[str] = mapped_column(String(10), default="all")
    source: Mapped[str] = mapped_column(String(30))
    generated_by: Mapped[str | None] = mapped_column(String(300))
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class ReviewDecision(Base):
    __tablename__ = "review_decisions"
    id: Mapped[str] = _id("rev_")
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    decision: Mapped[str] = mapped_column(String(30))  # approve | reject | needs_revision | regenerate | expert_review | edit
    reviewer: Mapped[str] = mapped_column(String(100), default="local-user")
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


# ------------------------------------------------------------------ universal datasets
TASK_TYPES = [
    "qa", "text_generation", "classification", "structured_output", "translation",
    "summarisation", "code_generation", "custom",
]
DATASET_STATUSES = ["draft", "ready", "frozen", "retired"]
EVALUATION_METHODS = [
    "exact_match", "normalized_match", "contains", "numeric", "json_schema", "classification",
    "reference_tokens", "judge", "human", "none",
]


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    id: Mapped[str] = _id("ds_")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    task_type: Mapped[str] = mapped_column(String(40), default="qa")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    versions: Mapped[list["DatasetVersion"]] = relationship(cascade="all, delete-orphan", order_by="DatasetVersion.version")


class DatasetVersion(Base):
    """A versioned, immutable-once-frozen collection of records.

    ``schema_json`` stores the field roles (input/reference/metadata), the evaluation
    configuration and the task instruction. ``source`` records how the data arrived.
    """

    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "version"),)
    id: Mapped[str] = _id("dsv_")
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | ready | frozen | retired
    schema_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    split_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = _created()
    records: Mapped[list["DatasetRecord"]] = relationship(cascade="all, delete-orphan")


class DatasetRecord(Base):
    __tablename__ = "dataset_records"
    id: Mapped[str] = _id("dsr_")
    version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str | None] = mapped_column(String(200))
    input: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    reference: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    split: Mapped[str | None] = mapped_column(String(20), index=True)
    validation_errors: Mapped[list[str]] = mapped_column(JSON, default=list)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = _created()


class DatasetImport(Base):
    """Import history. Raw uploaded files are never retained; this row is the provenance."""

    __tablename__ = "dataset_imports"
    id: Mapped[str] = _id("dimp_")
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_versions.id", ondelete="SET NULL"), index=True)
    filename: Mapped[str] = mapped_column(String(500))
    format: Mapped[str] = mapped_column(String(20))  # csv | json | jsonl | xlsx | manual
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="completed")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_rows: Mapped[int] = mapped_column(Integer, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, default=0)
    mapping: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # first 200 rejected rows
    created_at: Mapped[datetime] = _created()


# ------------------------------------------------------------------ benchmarks
class BenchmarkSuite(Base):
    __tablename__ = "benchmark_suites"
    id: Mapped[str] = _id("bs_")
    name: Mapped[str] = mapped_column(String(200), unique=True)
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id"), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    # synthetic_textbook | exam_paper | mixed (source categories preserved per question)
    category: Mapped[str] = mapped_column(String(30), default="mixed")
    created_at: Mapped[datetime] = _created()
    versions: Mapped[list["BenchmarkVersion"]] = relationship(cascade="all, delete-orphan", order_by="BenchmarkVersion.version")


class BenchmarkVersion(Base):
    __tablename__ = "benchmark_versions"
    __table_args__ = (UniqueConstraint("suite_id", "version"),)
    id: Mapped[str] = _id("bv_")
    suite_id: Mapped[str] = mapped_column(ForeignKey("benchmark_suites.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | published | retired
    purpose: Mapped[str] = mapped_column(String(20), default="formal")  # formal | exploratory
    description: Mapped[str | None] = mapped_column(Text)
    marking_rules: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    split_seed: Mapped[int] = mapped_column(Integer, default=1234)
    split_ratios: Mapped[dict[str, float]] = mapped_column(JSON, default=lambda: {"dev": 0.2, "validation": 0.2, "test": 0.6})
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # subjects, forms, topics, types, difficulty
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = _created()
    items: Mapped[list["BenchmarkQuestion"]] = relationship(cascade="all, delete-orphan")


class BenchmarkQuestion(Base):
    """Membership + frozen snapshot (filled at publish time)."""

    __tablename__ = "benchmark_questions"
    __table_args__ = (UniqueConstraint("version_id", "question_id"),)
    id: Mapped[str] = _id("bq_")
    version_id: Mapped[str] = mapped_column(ForeignKey("benchmark_versions.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    split: Mapped[str | None] = mapped_column(String(20))  # dev | validation | test
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON)


# ------------------------------------------------------------------ evaluation
class PromptTemplate(Base):
    """Immutable once used; edits create a new version."""

    __tablename__ = "prompt_templates"
    __table_args__ = (UniqueConstraint("name", "version"),)
    id: Mapped[str] = _id("pt_")
    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)
    mode: Mapped[str] = mapped_column(String(30))  # model_only | education_integrated
    system_prompt: Mapped[str] = mapped_column(Text)
    user_template: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class ScoringProfile(Base):
    __tablename__ = "scoring_profiles"
    __table_args__ = (UniqueConstraint("name", "version"),)
    id: Mapped[str] = _id("sp_")
    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)
    weights: Mapped[dict[str, float]] = mapped_column(JSON)
    created_at: Mapped[datetime] = _created()


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = _id("exp_")
    name: Mapped[str] = mapped_column(String(300))
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id"), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    # --- universal dataset experiments (migration 4); NULL keeps the benchmark-suite path ---
    dataset_version_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_versions.id"), index=True)
    task_type: Mapped[str | None] = mapped_column(String(40))
    evaluation_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # draft | queued | running | completed | completed_with_failures | cancelled | failed | partial | interrupted
    status: Mapped[str] = mapped_column(String(30), default="draft")
    mode: Mapped[str] = mapped_column(String(30), default="model_only")
    split: Mapped[str] = mapped_column(String(20), default="test")
    repeats: Mapped[int] = mapped_column(Integer, default=1)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # complete frozen configuration
    benchmark_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    benchmark_weights: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    prompt_template_id: Mapped[str | None] = mapped_column(ForeignKey("prompt_templates.id"))
    scoring_profile_id: Mapped[str | None] = mapped_column(ForeignKey("scoring_profiles.id"))
    judge_provider_id: Mapped[str | None] = mapped_column(String(40))
    second_judge_provider_id: Mapped[str | None] = mapped_column(String(40))
    job_id: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    models: Mapped[list["ExperimentModel"]] = relationship(cascade="all, delete-orphan")


class ExperimentModel(Base):
    __tablename__ = "experiment_models"
    id: Mapped[str] = _id("em_")
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[str] = mapped_column(ForeignKey("models.id"))
    model_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    blind_label: Mapped[str] = mapped_column(String(20))  # e.g. "Candidate-3" shown to judges
    status: Mapped[str] = mapped_column(String(30), default="pending")
    load_time_ms: Mapped[float | None] = mapped_column(Float)
    runtime_info: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


RESPONSE_STATUSES = ["ok", "empty", "timeout", "runtime_failure"]


class ModelResponse(Base):
    __tablename__ = "model_responses"
    __table_args__ = (UniqueConstraint("experiment_model_id", "benchmark_question_id", "repeat_index"),)
    id: Mapped[str] = _id("resp_")
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    experiment_model_id: Mapped[str] = mapped_column(ForeignKey("experiment_models.id", ondelete="CASCADE"), index=True)
    benchmark_question_id: Mapped[str] = mapped_column(ForeignKey("benchmark_questions.id"))
    repeat_index: Mapped[int] = mapped_column(Integer, default=0)
    prompt: Mapped[str] = mapped_column(Text)
    response_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30))
    error: Mapped[str | None] = mapped_column(Text)
    ttft_ms: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    tokens_per_s: Mapped[float | None] = mapped_column(Float)
    peak_rss_mb: Mapped[float | None] = mapped_column(Float)
    seed: Mapped[int | None] = mapped_column(Integer)
    # --- acceptance evidence (migration 3) ---
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    inference_provider: Mapped[str | None] = mapped_column(String(40))
    n_ctx: Mapped[int | None] = mapped_column(Integer)
    generation_settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    #: True only when a non-mock runtime returned a real response for this question.
    real_inference: Mapped[bool] = mapped_column(Boolean, default=False)
    #: Human review is deliberately separate from the model's score.
    review_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    review_comment: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = _created()


OUTCOMES = [
    "correct", "partially_correct", "incorrect", "unanswered", "timeout", "runtime_failure",
    "evaluation_failure", "pending_review",
]


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    id: Mapped[str] = _id("ev_")
    response_id: Mapped[str] = mapped_column(ForeignKey("model_responses.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="primary")  # primary | second_judge | human | calibration
    method: Mapped[str] = mapped_column(String(30))  # mcq_exact | numeric | judge | human | none
    outcome: Mapped[str] = mapped_column(String(30))
    score: Mapped[float | None] = mapped_column(Float)
    max_score: Mapped[float | None] = mapped_column(Float)
    dimension_scores: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)  # 0..1 per scoring dimension
    judge_provider_id: Mapped[str | None] = mapped_column(String(40))
    judge_model: Mapped[str | None] = mapped_column(String(300))
    explanation: Mapped[str | None] = mapped_column(Text)
    factual_errors: Mapped[list[str]] = mapped_column(JSON, default=list)
    missing_points: Mapped[list[str]] = mapped_column(JSON, default=list)
    uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    needs_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    raw: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()
    criteria: Mapped[list["CriterionScore"]] = relationship(cascade="all, delete-orphan")


class CriterionScore(Base):
    __tablename__ = "criterion_scores"
    id: Mapped[str] = _id("cs_")
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("evaluation_results.id", ondelete="CASCADE"), index=True)
    criterion_id: Mapped[str] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)
    awarded: Mapped[float] = mapped_column(Float)
    max_marks: Mapped[float] = mapped_column(Float)
    comment: Mapped[str | None] = mapped_column(Text)


# ------------------------------------------------------------------ generic experiments
class GenericResponse(Base):
    """Response to one record of a universal dataset. Kept in its own table so the original
    benchmark response schema (which requires a BenchmarkQuestion) is never weakened."""

    __tablename__ = "generic_responses"
    __table_args__ = (UniqueConstraint("experiment_model_id", "dataset_record_id", "repeat_index"),)
    id: Mapped[str] = _id("gresp_")
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    experiment_model_id: Mapped[str] = mapped_column(ForeignKey("experiment_models.id", ondelete="CASCADE"), index=True)
    dataset_record_id: Mapped[str] = mapped_column(ForeignKey("dataset_records.id"), index=True)
    repeat_index: Mapped[int] = mapped_column(Integer, default=0)
    prompt: Mapped[str] = mapped_column(Text)
    response_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30))  # ok | empty | timeout | runtime_failure
    error: Mapped[str | None] = mapped_column(Text)
    ttft_ms: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    tokens_per_s: Mapped[float | None] = mapped_column(Float)
    peak_rss_mb: Mapped[float | None] = mapped_column(Float)
    seed: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    inference_provider: Mapped[str | None] = mapped_column(String(40))
    n_ctx: Mapped[int | None] = mapped_column(Integer)
    generation_settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    real_inference: Mapped[bool] = mapped_column(Boolean, default=False)
    review_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    review_comment: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = _created()


class GenericEvaluation(Base):
    __tablename__ = "generic_evaluations"
    id: Mapped[str] = _id("gev_")
    response_id: Mapped[str] = mapped_column(ForeignKey("generic_responses.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="primary")  # primary | second_judge | human | calibration
    method: Mapped[str] = mapped_column(String(30))
    evaluator: Mapped[str | None] = mapped_column(String(80))  # e.g. deterministic_v1, judge-v1
    evaluator_version: Mapped[str | None] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(30))
    score: Mapped[float | None] = mapped_column(Float)
    max_score: Mapped[float | None] = mapped_column(Float)
    dimension_scores: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    explanation: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    needs_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewer: Mapped[str | None] = mapped_column(String(100))
    raw: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # includes criteria/labels/metrics
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class HardwareMeasurement(Base):
    __tablename__ = "hardware_measurements"
    id: Mapped[str] = _id("hw_")
    experiment_model_id: Mapped[str | None] = mapped_column(ForeignKey("experiment_models.id", ondelete="CASCADE"), index=True)
    device_test_id: Mapped[str | None] = mapped_column(ForeignKey("device_tests.id", ondelete="CASCADE"), index=True)
    metric: Mapped[str] = mapped_column(String(60))
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(20))
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class DeviceTest(Base):
    __tablename__ = "device_tests"
    id: Mapped[str] = _id("dev_")
    serial: Mapped[str] = mapped_column(String(100))
    device_model: Mapped[str | None] = mapped_column(String(200))
    android_version: Mapped[str | None] = mapped_column(String(50))
    total_mem_mb: Mapped[float | None] = mapped_column(Float)
    available_mem_mb: Mapped[float | None] = mapped_column(Float)
    model_name: Mapped[str | None] = mapped_column(String(300))
    model_size_bytes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="recorded")
    results: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    logs: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


# ------------------------------------------------------------------ jobs & audit
class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = _id("job_")
    kind: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    # queued | running | completed | failed | cancelled | interrupted
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    progress: Mapped[float] = mapped_column(Float, default=0)
    total: Mapped[float | None] = mapped_column(Float)
    message: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    resumable: Mapped[bool] = mapped_column(Boolean, default=False)
    resource_key: Mapped[str | None] = mapped_column(String(60))  # e.g. "inference" for exclusive model loading
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class AuditRecord(Base):
    __tablename__ = "audit_records"
    id: Mapped[str] = _id("aud_")
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = _created()


def audit(session, action: str, entity_type: str | None = None, entity_id: str | None = None, **details: Any) -> None:  # noqa: ANN001
    session.add(AuditRecord(action=action, entity_type=entity_type, entity_id=entity_id, details=details))
