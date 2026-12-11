"""Deterministic extraction of examination questions from extracted page text.

Preserves numbering (1, (a), (i)), section, printed marks, page numbers and paper/year
context headers found inside compilations. Anything it cannot interpret reliably is flagged
for manual review rather than guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

COMMAND_TYPES: list[tuple[str, str]] = [
    (r"^(calculate|work out|compute|find the value|evaluate|solve|determine the (value|mass|volume|speed|current))", "calculation"),
    (r"^(define|what is meant by|what is a|what are)", "definition"),
    (r"^(list|name|state|identify|give|mention|outline|label|choose)", "short_answer"),
    (r"^(explain|describe|discuss|account for|why|justify|elaborate|trace|demonstrate|show how|compare|distinguish)", "explanation"),
    (r"^(suggest|how can|how would|propose|recommend|what can be done|advise)", "application"),
    (r"^(interpret|analyse|analyze|study the|use the|from the (graph|table|figure))", "interpretation"),
    (r"^(evaluate|assess|to what extent|examine|critically)", "explanation"),
]
FIGURE_RE = re.compile(r"\b(figure|fig\.|diagram|pictured|picture|shown (above|below)|graph|map|photograph|table\s+\d)", re.I)
MARKS_RE = re.compile(r"\[\s*(\d{1,2})\s*\]\s*\.?\s*$|\(\s*(\d{1,2})\s*marks?\s*\)\s*\.?\s*$", re.I)
# text extraction sometimes interleaves the mark with the last word: "courtsh[i3p]."
MANGLED_MARKS_RE = re.compile(r"(\w*)\[([a-z.]{0,3})\s*(\d{1,2})\s*([a-z.]{0,3})\]\s*\.?\s*$", re.I)
SPLIT_MARK_RE = re.compile(r"\[\s*(\d)\s*$")  # e.g. "...learners.[ 3]" handled by MARKS_RE; this catches "[" at end
QNUM_RE = re.compile(r"^\s*(\d{1,2})\s*[.)]\s*(.*)$")
PART_RE = re.compile(r"^\s*\(\s*([a-h])\s*\)\s*(.*)$")
ROMAN_RE = re.compile(r"^\s*\(\s*(i{1,3}|iv|v|vi{0,3}|ix|x)\s*\)\s*(.*)$")
OPTION_RE = re.compile(r"^\s*([A-D])\s*[.)]?\s+(\S.*)$")
SECTION_RE = re.compile(r"^\s*SECTION\s+([A-Z])\b", re.I)
PAPER_HDR_RE = re.compile(
    r"^\s*(?:(?:november|june|nov|specimen)\s*)?((?:19|20)\d\d)\b.{0,40}\b(paper|specimen|examination|exam|session|series)\b"
    r"|^\s*(november|june)\s+((?:19|20)\d\d)\b", re.I,
)


@dataclass
class ExtractedQuestion:
    number: str
    text: str
    stem: str | None
    marks: float | None
    marks_source: str | None
    pages: list[int]
    section: str | None
    paper_label: str | None
    year: int | None
    question_type: str
    options: dict[str, str] | None = None
    has_diagram: bool = False
    flags: list[str] = field(default_factory=list)


def infer_type(text: str) -> str:
    t = text.strip().lower()
    t = re.sub(r"^\([a-h]\)\s*|^\([ivx]+\)\s*", "", t)
    # The instruction is usually the last sentence ("A lens forms ... . Calculate the magnification.")
    sentences = [x.strip() for x in re.split(r"(?<=[.?!])\s+", t) if x.strip()]
    for sent in reversed(sentences or [t]):
        for pat, typ in COMMAND_TYPES:
            if re.search(pat, sent):
                return typ
    return "short_answer" if len(t) < 90 else "structured"


def _strip_marks(line: str) -> tuple[str, float | None, list[str]]:
    flags: list[str] = []
    m = MARKS_RE.search(line)
    if m:
        val = m.group(1) or m.group(2)
        return line[: m.start()].rstrip(), float(val), flags
    m = MANGLED_MARKS_RE.search(line)
    if m:
        word = m.group(1) + m.group(2).replace(".", "") + m.group(4)
        flags.append("text_reconstructed_around_marks")
        return (line[: m.start()] + word).rstrip(), float(m.group(3)), flags
    return line, None, flags


@dataclass
class _Node:
    qnum: str
    part: str | None = None
    sub: str | None = None
    lines: list[str] = field(default_factory=list)
    marks: float | None = None
    pages: list[int] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    options: dict[str, str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return self.qnum + (f"({self.part})" if self.part else "") + (f"({self.sub})" if self.sub else "")


def extract_questions(pages: list[tuple[int, str]]) -> list[ExtractedQuestion]:
    """pages: [(page_number, text)]"""
    out: list[ExtractedQuestion] = []
    section: str | None = None
    paper_label: str | None = None
    year: int | None = None
    last_q = 0
    cur_q: str | None = None
    stem_lines: list[str] = []  # text of the question before its first part
    stems: dict[str, str] = {}
    node: _Node | None = None
    nodes: list[tuple[_Node, str | None, str | None, int | None]] = []
    cur_part: str | None = None

    def close() -> None:
        nonlocal node
        if node is not None and (node.lines or node.options):
            nodes.append((node, section, paper_label, year))
        node = None

    for pno, text in pages:
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue
            hdr = PAPER_HDR_RE.search(line)
            if hdr and len(line) < 90 and not QNUM_RE.match(line):
                close()
                y = hdr.group(1) or hdr.group(4)
                year = int(y)
                paper_label = line
                section = None
                last_q = 0
                cur_q = None
                continue
            sm = SECTION_RE.match(line)
            if sm and len(line) < 60:
                close()
                section = sm.group(1).upper()
                continue
            qm = QNUM_RE.match(line)
            if qm and cur_q is not None or qm and last_q == 0:
                n = int(qm.group(1))
                # accept only plausible sequence: next number, or restart at 1
                if not (n == last_q + 1 or (n == 1 and last_q != 0)):
                    qm = None
            if qm:
                close()
                n = int(qm.group(1))
                if n == 1 and last_q != 0 and paper_label is None:
                    paper_label = f"Unlabelled paper starting p{pno}"
                last_q = n
                cur_q = str(n)
                cur_part = None
                stem_lines = []
                rest = qm.group(2)
                pm = PART_RE.match(rest)
                if pm:
                    cur_part = pm.group(1)
                    rest2 = pm.group(2)
                    rm = ROMAN_RE.match(rest2)
                    node = _Node(cur_q, cur_part, rm.group(1) if rm else None, pages=[pno])
                    rest = rm.group(2) if rm else rest2
                else:
                    node = _Node(cur_q, None, None, pages=[pno])
                line = rest
                if not line:
                    continue
            elif cur_q is not None:
                pm = PART_RE.match(line)
                rm = ROMAN_RE.match(line)
                if pm:
                    if node is not None and not node.part and node.lines:
                        stems[cur_q] = " ".join(node.lines)  # text before (a) is the shared stem
                        node.lines = []
                    close()
                    cur_part = pm.group(1)
                    rest = pm.group(2)
                    rm2 = ROMAN_RE.match(rest)
                    node = _Node(cur_q, cur_part, rm2.group(1) if rm2 else None, pages=[pno])
                    line = rm2.group(2) if rm2 else rest
                    if not line:
                        continue
                elif rm:
                    if node is not None and node.sub is None and node.lines and cur_part:
                        stems[f"{cur_q}({cur_part})"] = " ".join(node.lines)
                        node.lines = []
                    close()
                    node = _Node(cur_q, cur_part, rm.group(1), pages=[pno])
                    line = rm.group(2)
                    if not line:
                        continue
                elif node is not None and (om := OPTION_RE.match(line)) and (
                    (om.group(1) == "A" and not node.options) or (node.options and chr(ord(max(node.options)) + 1) == om.group(1))
                ):
                    node.options[om.group(1)] = om.group(2).strip()
                    continue
            if node is None:
                continue  # preamble / instructions outside any question
            if pno not in node.pages:
                node.pages.append(pno)
            body, marks, fl = _strip_marks(line)
            node.flags.extend(fl)
            if marks is not None:
                node.marks = (node.marks or 0) + marks if node.marks and not body else marks
            if body:
                node.lines.append(body)
    close()

    for nd, sec, plabel, yr in nodes:
        text = re.sub(r"\s+", " ", " ".join(nd.lines)).strip()
        if not text and not nd.options:
            continue
        flags = list(dict.fromkeys(nd.flags))
        stem = stems.get(f"{nd.qnum}({nd.part})") if nd.sub else None
        stem = stem or stems.get(nd.qnum)
        has_fig = bool(FIGURE_RE.search(text) or (stem and FIGURE_RE.search(stem)))
        if has_fig:
            flags.append("references_figure_or_table")
        if nd.marks is None:
            flags.append("marks_missing")
        if len(text) < 12:
            flags.append("very_short_text")
        qtype = "multiple_choice" if len(nd.options) >= 3 else infer_type(text)
        if len(nd.options) in (1, 2):
            flags.append("partial_options_detected")
        out.append(ExtractedQuestion(
            number=nd.label, text=text, stem=stem, marks=nd.marks, marks_source="printed" if nd.marks is not None else None,
            pages=nd.pages, section=sec, paper_label=plabel, year=yr, question_type=qtype,
            options=dict(nd.options) if len(nd.options) >= 3 else None, has_diagram=has_fig, flags=flags,
        ))
    return out
