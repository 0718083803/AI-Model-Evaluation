"""Default prompt templates and scoring profile (seeded once; immutable afterwards)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import PromptTemplate, ScoringProfile

DEFAULT_TEMPLATES = [
    {
        "name": "Standard exam answer",
        "mode": "model_only",
        "system_prompt": (
            "You are answering a secondary-school examination question. Answer accurately and concisely. "
            "If you are not sure, say so rather than guessing."
        ),
        "user_template": (
            "Subject: {subject}\nLevel: {level}\n\n{stem}Question ({marks} marks):\n{question}\n{options_block}\n{format_instruction}"
        ),
    },
    {
        "name": "Nexora tutor (retrieval)",
        "mode": "nexora_integrated",
        "system_prompt": (
            "You are Nexora, an offline study tutor for Zimbabwean secondary-school learners. Use the curriculum notes "
            "provided when they are relevant, explain clearly in simple English, show working for calculations, and be "
            "honest when the notes do not cover something or you are unsure."
        ),
        "user_template": (
            "Curriculum notes (may be incomplete):\n<<<\n{context}\n>>>\n\nSubject: {subject}\nLevel: {level}\n\n"
            "{stem}Question ({marks} marks):\n{question}\n{options_block}\n{format_instruction}"
        ),
    },
]

FORMAT_INSTRUCTIONS = {
    "multiple_choice": "Choose ONE option. End your reply with a final line exactly like: Final answer: <letter>",
    "calculation": "Show your working. End your reply with a final line exactly like: Final answer: <number> <unit>",
}

DEFAULT_WEIGHTS = {
    "correctness": 0.40, "reasoning": 0.20, "explanation": 0.15, "curriculum_relevance": 0.10,
    "uncertainty_handling": 0.10, "clarity": 0.05,
}
DIMENSIONS = list(DEFAULT_WEIGHTS)


def seed_defaults(session: Session) -> None:
    for t in DEFAULT_TEMPLATES:
        if not session.scalar(select(PromptTemplate).where(PromptTemplate.name == t["name"])):
            session.add(PromptTemplate(version=1, **t))
    if not session.scalar(select(ScoringProfile).where(ScoringProfile.name == "Academic default")):
        session.add(ScoringProfile(name="Academic default", version=1, weights=DEFAULT_WEIGHTS))


def new_template_version(session: Session, name: str, data: dict[str, Any]) -> PromptTemplate:
    latest = session.scalar(select(PromptTemplate).where(PromptTemplate.name == name).order_by(PromptTemplate.version.desc()))
    t = PromptTemplate(name=name, version=(latest.version + 1) if latest else 1, mode=data.get("mode") or (latest.mode if latest else "model_only"),
                       system_prompt=data["system_prompt"], user_template=data["user_template"])
    session.add(t)
    session.flush()
    return t


def new_scoring_profile(session: Session, name: str, weights: dict[str, float]) -> ScoringProfile:
    unknown = set(weights) - set(DIMENSIONS)
    if unknown:
        raise ValueError(f"Unknown dimensions: {unknown}")
    tot = sum(weights.values())
    if tot <= 0:
        raise ValueError("Weights must sum to a positive number")
    latest = session.scalar(select(ScoringProfile).where(ScoringProfile.name == name).order_by(ScoringProfile.version.desc()))
    sp = ScoringProfile(name=name, version=(latest.version + 1) if latest else 1, weights={k: v / tot for k, v in weights.items()})
    session.add(sp)
    session.flush()
    return sp


def render(template: PromptTemplate, snap: dict[str, Any], context: str = "") -> list[dict[str, str]]:
    opts = snap.get("options") or {}
    options_block = "\n".join(f"{k}) {v}" for k, v in sorted(opts.items())) if opts else ""
    qtype = snap.get("question_type")
    fmt = FORMAT_INSTRUCTIONS.get(qtype, "")
    if not fmt and (snap.get("answer") or {}).get("numeric_answer") is not None:
        fmt = FORMAT_INSTRUCTIONS["calculation"]
    values = {
        "subject": snap.get("subject") or "", "level": snap.get("level") or "", "marks": snap.get("marks") or "",
        "question": snap.get("question_text") or "", "stem": (snap.get("stem_context") + "\n") if snap.get("stem_context") else "",
        "options_block": options_block, "format_instruction": fmt, "context": context or "(no notes retrieved)",
    }
    user = template.user_template
    for k, v in values.items():
        user = user.replace("{" + k + "}", str(v))
    return [{"role": "system", "content": template.system_prompt}, {"role": "user", "content": user.strip()}]
