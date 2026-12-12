"""Deterministic, explainable document classifier.

Every field gets a confidence and the evidence (matched cues) that produced it. Nothing is
asserted as fact: results are stored as proposals with review_status=pending until a human
approves or corrects them. An optional LLM pass can be added later behind the same output
schema; it is not required.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

DOC_TYPES = [
    "textbook", "exam_paper", "marking_scheme", "teacher_notes", "study_guide", "syllabus",
    "revision_material", "other_educational", "unknown",
]
DOC_TYPE_LABELS = {
    "textbook": "Textbook", "exam_paper": "Examination question paper", "marking_scheme": "Marking scheme",
    "teacher_notes": "Teacher notes", "study_guide": "Study guide", "syllabus": "Syllabus",
    "revision_material": "Revision material", "other_educational": "Other educational material",
    "unknown": "Unknown / needs review",
}

# (pattern, weight). Filename/title cues are applied with a multiplier below.
TYPE_CUES: dict[str, list[tuple[str, float]]] = {
    "marking_scheme": [(r"marking\s+scheme", 6), (r"mark\s+scheme", 6), (r"\bmarking\s+guide", 5), (r"award\s+\d+\s+marks?", 2),
                       (r"\baccept\b.{0,30}\bany\b", 1), (r"\(1\s*mark\s*each\)", 1.5), (r"\bmax(imum)?\s*\d+\s*marks", 1)],
    "exam_paper": [(r"instructions\s+to\s+candidates", 6), (r"answer\s+all\s+(the\s+)?questions", 3), (r"\bpaper\s+[1-4]\b", 2.5),
                   (r"specimen\s+paper", 4), (r"past\s+(exam|examination|paper)s?", 4), (r"\bsection\s+[ab]\b", 1.5),
                   (r"time:?\s*\d+\s*(hours?|hrs?|minutes)", 3), (r"candidate\s+(name|number)", 4),
                   (r"\[\s*\d{1,2}\s*\]", 0.15), (r"\(\s*\d{1,2}\s*marks?\s*\)", 0.3)],
    "syllabus": [(r"\bsyllabus\b", 4), (r"assessment\s+objectives", 3), (r"learning\s+outcomes", 2), (r"scheme\s+of\s+assessment", 3),
                 (r"curriculum\s+development\s+unit", 3), (r"\baims\b", 1), (r"\bcompetenc(y|ies)\b", 1), (r"topic\s+\d+", 0.5)],
    "textbook": [(r"\bchapter\s+\d+", 1.5), (r"\bexercise\s+\d+", 1.5), (r"\bcontents\b", 1.5), (r"\bisbn\b", 3),
                 (r"published\s+by", 2), (r"\bunit\s+\d+", 1), (r"\bbook\s*\d\b", 2), (r"\btextbook\b", 3)],
    "teacher_notes": [(r"\bnotes\b", 1.5), (r"teacher'?s?\s+(notes|guide)", 5), (r"lesson\s+plan", 4), (r"scheme\s+of\s+work", 4)],
    "study_guide": [(r"study\s+pack", 5), (r"study\s+guide", 5), (r"\bcompanion\b", 3), (r"revision\s+guide", 2)],
    "revision_material": [(r"\brevision\b", 3), (r"quick\s+revision", 4), (r"answering\s+techniques?", 4), (r"command\s+words", 3),
                          (r"\btips\b", 1)],
}

SUBJECTS: dict[str, list[str]] = {
    "Biology": [r"\bbiology\b"],
    "Chemistry": [r"\bchemistry\b"],
    "Physics": [r"\bphysics\b"],
    "Combined Science": [r"combined[\s\-]+science"],
    "Mathematics": [r"\bmathematics\b", r"\bmaths?\b"],
    "Agriculture": [r"\bagriculture\b"],
    "Geography": [r"\bgeography\b"],
    "History": [r"\bhistory\b"],
    "Heritage Studies": [r"heritage(\s+|-)studies", r"\bheritage\b"],
    "Family and Religious Studies": [r"family\s*(and|&|-)\s*religious", r"\bfrs\b", r"\bf\s*r\s*s\b"],
    "Computer Science": [r"computer[\s\-]+(science|studies)"],
    "English Language": [r"\benglish\b"],
    "ChiShona": [r"\bchi\s*shona\b", r"\bshona\b"],
    "isiNdebele": [r"\bndebele\b", r"isindebele"],
    "Economics": [r"\beconomics\b", r"\beconomist\b"],
    "Accounting": [r"\baccounting\b", r"\baccounts\b"],
    "Commerce": [r"\bcommerce\b"],
}
# body vocabulary as weaker subject evidence
SUBJECT_TERMS: dict[str, list[str]] = {
    "Biology": ["photosynthesis", "enzyme", "cell", "organism", "respiration", "digestion"],
    "Physics": ["velocity", "acceleration", "newton", "current", "voltage", "momentum", "refraction"],
    "Chemistry": ["molecule", "reaction", "acid", "electrolysis", "mole", "compound"],
    "Mathematics": ["equation", "simplify", "solve", "triangle", "fraction", "algebra"],
    "Agriculture": ["crop", "livestock", "soil", "fertiliser", "fertilizer", "irrigation"],
    "Heritage Studies": ["indigenous", "heritage", "culture", "ubuntu", "unhu"],
    "History": ["colonial", "war", "empire", "missionaries", "chimurenga"],
    "Geography": ["climate", "rainfall", "map", "erosion", "settlement"],
    "Computer Science": ["algorithm", "computer", "software", "hardware", "program"],
    "Family and Religious Studies": ["religion", "christianity", "islam", "judaism", "worship"],
}

SHONA_WORDS = {"uye", "kuti", "ne", "pa", "chii", "vanhu", "kana", "zvino", "asi", "nokuti", "rwiyo", "nhetembo", "mutauro"}
NDEBELE_WORDS = {"lokhu", "abantu", "kodwa", "ukuthi", "njalo", "lapho", "kakhulu", "ulimi"}


@dataclass
class ClassificationProposal:
    doc_type: str = "unknown"
    title: str | None = None
    subject: str | None = None
    level: str | None = None
    exam_board: str | None = None
    exam_year: int | None = None
    paper_number: str | None = None
    publisher: str | None = None
    author: str | None = None
    language: str | None = None
    field_confidence: dict[str, float] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0


def _norm(s: str) -> str:
    return re.sub(r"[_\-]+", " ", s).lower()


def _count(pattern: str, text: str) -> int:
    return len(re.findall(pattern, text, flags=re.I))


def classify(filename: str, pages: list[str], page_count: int | None) -> ClassificationProposal:
    fname = _norm(filename.rsplit(".", 1)[0])
    head = "\n".join(pages[:3])[:12000]
    body = "\n".join(pages)[:400000]
    p = ClassificationProposal()
    ev: dict[str, Any] = {"type_scores": {}, "cues": {}}

    # ---------------- document type
    scores: dict[str, float] = {}
    for t, cues in TYPE_CUES.items():
        sc, hits = 0.0, []
        for pat, w in cues:
            fn_hits = _count(pat, fname)
            head_hits = _count(pat, head)
            body_hits = _count(pat, body)
            # filename and first pages are strong signals; body counts are capped (log-scaled)
            contrib = w * (3 * min(fn_hits, 1) + 1.5 * min(head_hits, 2) + math.log1p(body_hits) * 0.6)
            if contrib:
                hits.append(pat)
            sc += contrib
        scores[t] = round(sc, 2)
        if hits:
            ev["cues"][t] = hits[:8]
    if page_count:
        if page_count >= 120:
            scores["textbook"] = scores.get("textbook", 0) + 6
        elif page_count <= 30:
            scores["textbook"] = scores.get("textbook", 0) * 0.6
    ev["type_scores"] = scores
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top, top_s = ranked[0]
    second_s = ranked[1][1] if len(ranked) > 1 else 0
    if top_s < 4:
        p.doc_type, type_conf = "unknown", 0.0
    else:
        margin = (top_s - second_s) / top_s
        type_conf = min(0.97, 0.45 + 0.5 * margin + min(top_s, 40) / 200)
        n_cues = len(ev["cues"].get(top, []))
        if n_cues < 2:  # a single kind of cue is weak evidence, however often it repeats
            type_conf = min(type_conf, 0.7)
        type_conf = round(type_conf, 2)
        p.doc_type = top
        if type_conf < 0.5:
            ev["note"] = f"Low margin between {top} and {ranked[1][0]}"
    p.field_confidence["doc_type"] = type_conf

    # ---------------- subject
    subj_scores: Counter[str] = Counter()
    for subj, pats in SUBJECTS.items():
        for pat in pats:
            subj_scores[subj] += 10 * min(_count(pat, fname), 1) + 3 * min(_count(pat, head), 3) + math.log1p(_count(pat, body))
    low = body.lower()
    for subj, terms in SUBJECT_TERMS.items():
        subj_scores[subj] += sum(math.log1p(low.count(t)) for t in terms) * 0.4
    if subj_scores:
        (s1, v1), *rest = subj_scores.most_common(2) + [("", 0)]
        v2 = rest[0][1] if rest else 0
        if v1 >= 3:
            p.subject = s1
            p.field_confidence["subject"] = round(min(0.95, 0.4 + 0.5 * (v1 - v2) / v1 + min(v1, 30) / 150), 2)
            ev["subject_scores"] = dict(subj_scores.most_common(4))

    # ---------------- level / form
    lv_text = fname + "\n" + head.lower()
    m = re.search(r"forms?\s*(\d)\s*(?:&|and|-|–|to)\s*(\d)", lv_text) or re.search(r"\bf\s*(\d)\s*-\s*(\d)\b", lv_text)
    if m:
        p.level, p.field_confidence["level"] = f"Form {m.group(1)}-{m.group(2)}", 0.8
    else:
        m = re.search(r"\bform\s*(one|two|three|four|[1-6])\b", lv_text) or re.search(r"\bfomu\s*([1-6])\b", lv_text)
        words = {"one": "1", "two": "2", "three": "3", "four": "4"}
        if m:
            p.level, p.field_confidence["level"] = f"Form {words.get(m.group(1), m.group(1))}", 0.75
        elif re.search(r"\bzjc\b", lv_text):
            p.level, p.field_confidence["level"] = "ZJC (Forms 1-2)", 0.6
        elif re.search(r"\bo[\s\-‐]*level\b", lv_text):
            p.level, p.field_confidence["level"] = "O Level (Forms 3-4)", 0.6
        elif re.search(r"\ba[\s\-]*level\b", lv_text):
            p.level, p.field_confidence["level"] = "A Level", 0.6

    # ---------------- exam board
    if re.search(r"\bzimsec\b", fname + "\n" + head, re.I):
        p.exam_board, p.field_confidence["exam_board"] = "ZIMSEC", 0.85 if re.search(r"zimsec", head, re.I) else 0.6
    elif re.search(r"cambridge", head, re.I):
        p.exam_board, p.field_confidence["exam_board"] = "Cambridge", 0.6
    if re.search(r"ministry\s+of\s+primary\s+and\s+secondary\s+education", head, re.I):
        p.publisher, p.field_confidence["publisher"] = "Ministry of Primary and Secondary Education (Zimbabwe)", 0.7

    # ---------------- exam year: only for papers / schemes, never for syllabus validity ranges
    if p.doc_type in ("exam_paper", "marking_scheme"):
        years = re.findall(r"\b(19[89]\d|20[0-4]\d)\b", fname + "\n" + head)
        rng = re.search(r"\b(20\d\d)\s*[-–_]\s*(20\d\d)\b", fname + " " + head)
        if rng:
            ev["year_range"] = f"{rng.group(1)}-{rng.group(2)}"
            p.field_confidence["exam_year"] = 0.0
            ev["year_note"] = "Year range found (likely a compilation); year is set per question instead."
        elif years:
            y = Counter(years).most_common(1)[0][0]
            p.exam_year, p.field_confidence["exam_year"] = int(y), 0.7
        pm = re.search(r"\bpaper\s*([1-4])\b|\bp([1-4])\b", fname + " " + head, re.I)
        if pm:
            p.paper_number, p.field_confidence["paper_number"] = (pm.group(1) or pm.group(2)), 0.7

    # ---------------- language
    tokens = re.findall(r"[a-zA-Z]+", low[:60000])
    if tokens:
        tl = [t.lower() for t in tokens]
        sh = sum(t in SHONA_WORDS for t in tl) / len(tl)
        nd = sum(t in NDEBELE_WORDS for t in tl) / len(tl)
        en = sum(t in {"the", "and", "of", "to", "is", "in", "that", "for"} for t in tl) / len(tl)
        lang_scores = {"English": en, "ChiShona": sh * 3, "isiNdebele": nd * 3}
        lang = max(lang_scores, key=lang_scores.get)
        if lang_scores[lang] > 0.02:
            p.language, p.field_confidence["language"] = lang, round(min(0.9, 0.5 + lang_scores[lang] * 3), 2)
    elif not body.strip():
        ev["note"] = "No extractable text; classification is based on the filename only."

    # ---------------- title / author
    for line in (pages[0] if pages else "").splitlines():
        line = line.strip()
        if 6 <= len(line) <= 120 and re.search(r"[A-Za-z]{3}", line) and not re.match(r"^[\d\W]+$", line):
            p.title, p.field_confidence["title"] = line, 0.4
            break
    if not p.title:
        p.title, p.field_confidence["title"] = filename.rsplit(".", 1)[0], 0.3
    am = re.search(r"\b(?:by|author:?)\s+([A-Z][a-zA-Z.]+(?:\s+[A-Z][a-zA-Z.]+){0,3})", head)
    if am:
        p.author, p.field_confidence["author"] = am.group(1), 0.4

    p.evidence = ev
    weights = {"doc_type": 0.6, "subject": 0.3, "level": 0.1}
    p.confidence = round(sum(p.field_confidence.get(k, 0) * w for k, w in weights.items()), 2)
    return p
