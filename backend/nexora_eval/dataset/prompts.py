"""Versioned prompts for the question generator and reference-answer generator roles."""
from __future__ import annotations

GENERATOR_PROMPT_VERSION = "gen-v1"
REFERENCE_PROMPT_VERSION = "ref-v1"

GENERATOR_SYSTEM = (
    "You write ORIGINAL assessment questions for secondary-school learners from a source passage. "
    "Rules: (1) Do not copy textbook exercises or sentences; write new questions that test the ideas in the passage. "
    "(2) Every fact in your answers must be supported by the passage or be standard, uncontroversial subject knowledge; "
    "if not, set uncertain=true. (3) Do NOT claim alignment to any syllabus or exam board. Leave learning_objective empty "
    "unless the passage itself states an objective. (4) Prefer application and reasoning over recall where the passage allows. "
    "(5) Output JSON only."
)

GENERATOR_USER = """Source: {source_label} (pages {pages})
Subject: {subject}   Level: {level}   Topic: {topic}   Language: {language}

PASSAGE:
<<<
{passage}
>>>

Write {n} original questions. Allowed types: {types}. Difficulty mix: {difficulty}.
Return ONLY a JSON object of the form:
{{"questions": [{{
  "question_text": "...",
  "question_type": "one of the allowed types",
  "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}} or null,
  "correct_option": "A" or null,
  "difficulty": "easy|medium|hard",
  "marks": integer,
  "reference_answer": "...",
  "working": "step-by-step working or null",
  "numeric_answer": number or null,
  "unit": "unit or null",
  "acceptable_alternatives": ["..."],
  "common_misconceptions": ["..."],
  "rubric": [{{"description": "what earns the mark", "marks": number}}],
  "topic": "...",
  "learning_objective": "",
  "uncertain": false
}}]}}
The rubric marks MUST sum to the question marks."""

REFERENCE_SYSTEM = (
    "You draft a SUGGESTED reference answer and marking rubric for an examination question, for later review by a teacher. "
    "This is not an official marking scheme. Never invent missing details: if the question depends on a figure, table, "
    "passage or data that is not provided, or you are not sure of the correct answer, set uncertain=true and explain why. "
    "Output JSON only."
)

REFERENCE_USER = """Subject: {subject}   Level: {level}   Exam year: {year}
Question {number} ({marks} marks):
{stem}{question}
{options}
Return ONLY a JSON object:
{{"reference_answer": "...", "working": null, "correct_option": null, "numeric_answer": null, "unit": null,
 "acceptable_alternatives": ["..."], "common_misconceptions": ["..."],
 "rubric_mode": "all" or "pool",
 "rubric": [{{"description": "creditable point", "marks": number}}],
 "uncertain": false, "uncertainty_reason": ""}}
Use rubric_mode "all" when every criterion is required: then rubric marks MUST sum to {marks}.
Use rubric_mode "pool" for 'list/give any N' style questions: list MORE creditable points than needed; the learner is credited up to {marks} marks."""


# ---------------------------------------------------------------------------------------------
# v2 prompts for small local models (free-model milestone). Short, explicit, one task per call.
# ---------------------------------------------------------------------------------------------
TEXTBOOK_PROMPT_VERSION = "tb-gen-v3"
EXAM_ANSWER_PROMPT_VERSION = "exam-ans-v3"
VERIFY_PROMPT_VERSION = "verify-v1"

TEXTBOOK_SYSTEM = (
    "You are a careful teacher writing NEW practice questions for secondary-school learners. "
    "Use ONLY the facts in the passage. Write your own wording: do not copy sentences or exercises from the passage. "
    "Do not say the question is from an exam board or syllabus. Answers must be correct and complete. "
    "If you are unsure an answer is correct, set \"uncertain\": true. Reply with one JSON object and nothing else."
)

TEXTBOOK_USER = """Subject: {subject}. Level: {form}. Chapter/topic: {topic}.
Passage reference: {passage_ref}

PASSAGE:
<<<
{passage}
>>>

Write {n} new question(s): {difficulty}.
Reply with ONE JSON object in this shape. The example below is about a DIFFERENT topic and only shows the format;
your questions must be about the passage above:
{{"questions": [{{"question_text": "Explain why a metal spoon feels colder than a wooden spoon at the same temperature.",
  "question_type": "explanation", "difficulty": "medium", "marks": 2,
  "reference_answer": "Metal is a good conductor, so it carries heat away from the hand quickly; wood is a poor conductor.",
  "rubric": [{{"description": "metal conducts heat away from the hand quickly", "marks": 1}},
             {{"description": "wood is a poor conductor / insulator", "marks": 1}}],
  "topic": "Heat transfer", "options": null, "correct_option": null, "working": null, "numeric_answer": null, "unit": null,
  "uncertain": false}}]}}
Keys:
- "question_text": your new question (a full sentence ending with "?" or an instruction)
- "question_type": one of {types}
- "difficulty": exactly one word: easy, medium or hard (use the one planned above)
- "marks": a whole number from 1 to 6
- "reference_answer": the complete correct answer, written from the passage
- "rubric": a list of marking points; each is {{"description": a specific fact a learner must state, "marks": a number}}
- "topic": the topic in a few words
- "options" and "correct_option": only for multiple_choice ({{"A": first choice, "B": ..., "C": ..., "D": ...}} and one letter); otherwise null
- "working", "numeric_answer", "unit": only for calculation; otherwise null
- "uncertain": true if you are not sure the answer is correct, else false
Rules: the rubric marks must add up to "marks". Write real content for every text value: never write "...", never copy these key descriptions."""

EXAM_ANSWER_SYSTEM = (
    "You draft a PROPOSED answer and marking guide for one examination question, for a teacher to review. "
    "It is not an official marking scheme. Solve the question yourself, step by step. "
    "Never invent missing information: if the question needs a diagram, table, map or passage that is not given, "
    "or text seems to be missing, list it in \"missing_information\" and set \"uncertain\": true. "
    "If you are not confident, set \"uncertain\": true. Reply with one JSON object and nothing else."
)

EXAM_ANSWER_USER = """Subject: {subject}. Level: {form}. Paper: {paper}. Year: {year}.
Question {number} — printed marks: {marks}
{stem}QUESTION (original wording):
<<<
{question}
>>>
{options}
Reply with ONE JSON object in exactly this shape and fill in every "" with real content:
{{"understanding": "", "working": "", "final_answer": "", "reference_answer": "", "rubric_mode": "all",
 "rubric": [{{"description": "", "marks": 1}}], "correct_option": null, "numeric_answer": null, "unit": null,
 "acceptable_alternatives": [], "common_misconceptions": [], "missing_information": [], "confidence": 0.5, "uncertain": false}}
Keys:
- "understanding": one sentence saying what the question asks
- "working": your step-by-step working, or null
- "final_answer": your short final answer
- "reference_answer": the complete answer a top learner would write, as ONE string
- "rubric_mode": "all" or "pool"
- "rubric": a list of marking points; each is {{"description": a specific point taken from YOUR answer, "marks": a number}}
- "correct_option": the letter, only for multiple choice; otherwise null
- "numeric_answer" and "unit": only for calculations; otherwise null
- "acceptable_alternatives", "common_misconceptions": lists of short strings (may be empty)
- "missing_information": ONLY things the question refers to that are not shown above (e.g. a figure); usually empty
- "confidence": a number from 0 to 1
- "uncertain": true or false
Write real content for every text value: never write "...", never copy these key descriptions.
{marks_rule}"""

MARKS_RULE_PRINTED = ('Use rubric_mode "all" when every point is required: rubric marks must add up to {marks}. '
                      'Use "pool" for "give any N" questions: list more creditable points than needed.')
MARKS_RULE_MISSING = ("The marks are NOT printed. Do not invent a mark total: give rubric points with \"marks\": 0; "
                      "a teacher will allocate marks.")

VERIFY_SYSTEM = (
    "You check a proposed answer to a school question. Solve the question yourself first, then compare. "
    "Agreement with the proposal is not proof; report any error, omission or unsupported claim. "
    "Reply with one JSON object and nothing else."
)

VERIFY_USER = """Subject: {subject}. Marks: {marks}.
QUESTION:
<<<
{question}
>>>
{options}
PROPOSED ANSWER:
<<<
{answer}
>>>
PROPOSED MARKING RUBRIC:
{rubric}

Reply with JSON exactly like this:
{{"your_answer": "...", "verdict": "agree|disagree|uncertain",
 "issues": ["each error, omission or unsupported claim"], "rubric_ok": true}}"""
