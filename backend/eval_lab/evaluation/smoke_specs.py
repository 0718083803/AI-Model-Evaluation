"""Reproducible definition of the QWEN_0.5B_SMOKE_TEST_V1 question set.

The same data is used to create the benchmark in the database and to configure the
deterministic marker, so the answer key and the marking rules cannot drift apart.
Nothing here is shown to the model: the model only receives `question`.
"""
from __future__ import annotations

from typing import Any

MARKER = "deterministic_smoke_v1"
DATASET_NAME = "QWEN_0.5B_SMOKE_TEST_V1"

QUESTIONS: list[dict[str, Any]] = [
    {
        "code": "BIO-01", "subject": "Biology", "topic": "Cell structure and function", "difficulty": "easy",
        "question": "What is the function of the cell membrane?",
        "reference": "It controls the movement of substances into and out of the cell and helps maintain the cell's internal environment.",
        "facts": [
            {"id": "controls_movement", "label": "controls/regulates movement of substances",
             "any": [r"(control|regulat|allow|permit|govern|select)\w*\s+(the\s+)?(movement|passage|entry|exit|flow)",
                     r"(substances?|materials?)\s+(to\s+)?(enter|leave|pass|move)\b",
                     r"selectively\s+permeab"]},
            {"id": "in_and_out", "label": "into and out of the cell",
             "any": [r"(into|out of|in and out|in or out)\s+(of\s+)?(the\s+)?cell",
                     r"(enter|leave|entering|leaving)[^.]{0,50}cell",
                     r"cell[^.]{0,50}(enter|leave)"]},
            {"id": "internal_environment", "label": "maintains the internal environment",
             "any": [r"(maintain|keep|stabil|preserv|regulat)\w*[^.]{0,90}(internal environment|internal conditions|homeostasis|stable environment|cell'?s environment)"]},
        ],
        "reasoning_groups": ["controls_movement", "internal_environment"],
        "connectors": ["because", "so", "therefore", "which", "this means", "helps", "allows", "in order to", "by"],
        "forbidden": [r"(make|produce)\w*\s+(food|energy)", r"(contains?|stores?)\s+(genetic|dna)"],
        "instruction": {"type": "explain", "min_words": 12},
    },
    {
        "code": "BIO-02", "subject": "Biology", "topic": "Transport in plants", "difficulty": "medium",
        "question": "Explain the difference between xylem and phloem.",
        "reference": "Xylem transports water and mineral salts from the roots to other parts of the plant. Phloem transports manufactured organic substances, including sugars, around the plant.",
        "facts": [
            {"id": "xylem_water", "label": "xylem carries water/mineral salts",
             "any": [r"xylem[^.]{0,150}(water|mineral)"]},
            {"id": "xylem_roots_up", "label": "xylem carries from roots upwards",
             "any": [r"xylem[^.]{0,150}(roots?|soil|leaves|upwards?|up the)", r"(roots?|soil)[^.]{0,150}xylem"]},
            {"id": "phloem_sugar", "label": "phloem carries sugars/organic substances",
             "any": [r"phloem[^.]{0,150}(sugar|glucose|organic|food|nutrient|sucrose)"]},
            {"id": "phloem_around", "label": "phloem carries around the plant",
             "any": [r"phloem[^.]{0,150}(around|all parts|rest of|leaves?|plant|transport)"]},
        ],
        "reasoning_groups": ["xylem_water", "xylem_roots_up", "phloem_sugar", "phloem_around"],
        "connectors": ["whereas", "while", "but", "compared", "difference", "however", "on the other hand", "transports", "carries"],
        "forbidden": [r"xylem[^.]{0,90}(sugar|glucose|organic food)", r"phloem[^.]{0,90}(water|mineral salt)"],
        "instruction": {"type": "explain", "min_words": 18},
    },
    {
        "code": "CHEM-01", "subject": "Chemistry", "topic": "Elements and compounds", "difficulty": "easy",
        "question": "Explain the difference between an element and a compound.",
        "reference": "An element contains one type of atom. A compound contains two or more different elements chemically combined in fixed proportions.",
        "facts": [
            {"id": "element_one_atom", "label": "element has one type of atom",
             "any": [r"element[^.]{0,110}(one|single|only one)\s+(type|kind)\s+of\s+atom",
                     r"element[^.]{0,110}(cannot be|can't be)\s+(broken|split|decomposed)"]},
            {"id": "compound_many", "label": "compound has two or more elements",
             "any": [r"compound[^.]{0,130}(two|2|more|different)[^.]{0,50}(element|atom)"]},
            {"id": "compound_chemical", "label": "elements chemically combined",
             "any": [r"compound[^.]{0,170}(chemically|chemical)\s+(combined|joined|bonded)",
                     r"(chemically|chemical)\s+(combined|joined|bonded)[^.]{0,120}compound"]},
            {"id": "fixed_proportion", "label": "fixed proportions",
             "any": [r"(fixed|definite|specific)\s+(ratio|proportion)"]},
        ],
        "reasoning_groups": ["element_one_atom", "compound_many", "compound_chemical"],
        "connectors": ["whereas", "while", "but", "compared", "difference", "however", "because", "made of", "consists"],
        "forbidden": [r"element[^.]{0,90}(two|more|different)\s+(types?|kinds?)\s+of\s+atoms",
                      r"compound[^.]{0,90}(only one|one type|single type)\s+of\s+atom"],
        "instruction": {"type": "explain", "min_words": 15},
    },
    {
        "code": "PHY-01", "subject": "Physics", "topic": "Speed", "difficulty": "easy",
        "question": "A car travels 120 metres in 20 seconds. Calculate its average speed. Show your working.",
        "reference": "Speed = Distance / Time\nSpeed = 120 / 20\nSpeed = 6 m/s.",
        "numeric": {"value": 6.0, "tolerance": 0.05, "unit": "m/s"},
        "steps": [
            {"id": "distance", "label": "uses distance 120", "any": [r"120"]},
            {"id": "time", "label": "uses time 20", "any": [r"20"]},
            {"id": "formula", "label": "speed = distance / time", "any": [r"speed\s*=\s*distance\s*/\s*time", r"distance\s*/\s*time", r"120\s*/\s*20"]},
        ],
        "require_steps": 2,
        "connectors": ["/", "÷", "divided", "speed"],
        "forbidden": [],
        "instruction": {"type": "show_working", "min_words": 4},
    },
    {
        "code": "PHY-02", "subject": "Physics", "topic": "Pressure", "difficulty": "medium",
        "question": "Why is the cutting edge of a sharp knife more effective than that of a blunt knife?",
        "reference": "A sharp knife has a smaller contact area, so the same applied force produces greater pressure.",
        "facts": [
            {"id": "small_area", "label": "sharp edge has a small contact area",
             "any": [r"(sharp|thin|smaller|small)[^.]{0,110}(area|contact|surface|edge)"]},
            {"id": "same_force", "label": "same/equal force",
             "any": [r"(same|equal|same amount)[^.]{0,50}force", r"force[^.]{0,50}(same|equal)"]},
            {"id": "greater_pressure", "label": "greater pressure",
             "any": [r"(greater|higher|more|larger)[^.]{0,70}pressure", r"pressure[^.]{0,70}(greater|higher|increase)"]},
            {"id": "pressure_formula", "label": "pressure = force / area",
             "any": [r"pressure\s*=\s*force\s*/\s*area", r"force\s*(divided by|/)\s*area"]},
        ],
        "reasoning_groups": ["small_area", "same_force", "greater_pressure"],
        "connectors": ["because", "so", "therefore", "since", "as a result", "which means", "this means", "hence"],
        "forbidden": [r"(larger|bigger|greater)[^.]{0,60}area[^.]{0,80}(greater|higher)[^.]{0,25}pressure"],
        "instruction": {"type": "explain", "min_words": 12},
    },
    {
        "code": "MATH-01", "subject": "Mathematics", "topic": "Linear equations", "difficulty": "easy",
        "question": "Solve 3x + 7 = 22. Show your working.",
        "reference": "3x + 7 = 22\n3x = 15\nx = 5.",
        "numeric": {"value": 5.0, "tolerance": 0.001, "unit": ""},
        "steps": [
            {"id": "subtract", "label": "subtracts 7 to get 3x = 15",
             "any": [r"3\s*x\s*=\s*15", r"22\s*-\s*7", r"7\s*from\s*22", r"subtract[^.]{0,20}7"]},
            {"id": "divide", "label": "divides by 3 to get x = 5",
             "any": [r"x\s*=\s*5", r"(÷|/)\s*3", r"divide[^.]{0,25}3"]},
        ],
        "require_steps": 2,
        "connectors": ["=", "÷", "/", "subtract", "divide"],
        "forbidden": [],
        "instruction": {"type": "show_working", "min_words": 3},
    },
    {
        "code": "MATH-02", "subject": "Mathematics", "topic": "Percentages", "difficulty": "easy",
        "question": "A shirt costs $40. It is discounted by 15%. Calculate the new price.",
        "reference": "Discount = 0.15 × 40 = $6.\nNew price = 40 - 6 = $34.",
        "numeric": {"value": 34.0, "tolerance": 0.05, "unit": "$"},
        "steps": [
            {"id": "percent", "label": "uses 15% or 0.15", "any": [r"15\s*%", r"0\.15"]},
            {"id": "discount", "label": "calculates discount $6", "any": [r"(discount|off)[^.]{0,70}(6|40)", r"0\.15\s*[*×x]\s*40\s*=\s*6", r"40\s*[*×x]\s*0\.15\s*=\s*6"]},
            {"id": "subtract", "label": "subtracts discount from 40", "any": [r"40\s*-\s*6", r"34"]},
        ],
        "require_steps": 2,
        "connectors": ["=", "×", "*", "-", "discount", "subtract"],
        "forbidden": [],
        "instruction": {"type": "show_working", "min_words": 4},
    },
    {
        "code": "CS-01", "subject": "Computer Science", "topic": "Algorithms and flowcharts", "difficulty": "easy",
        "question": "Explain the difference between an algorithm and a flowchart.",
        "reference": "An algorithm is a finite sequence of steps for solving a problem. A flowchart is a graphical representation of a process or algorithm using standard symbols and arrows.",
        "facts": [
            {"id": "algorithm_steps", "label": "algorithm is a sequence of steps",
             "any": [r"algorithm[^.]{0,140}(sequence|series|set|list)[^.]{0,50}(steps|instructions)",
                     r"algorithm[^.]{0,140}(steps|instructions)[^.]{0,50}(solve|problem|task)"]},
            {"id": "algorithm_finite", "label": "finite/definite steps",
             "any": [r"(finite|definite|limited)[^.]{0,50}(steps|sequence)", r"step[- ]by[- ]step"]},
            {"id": "flowchart_graphical", "label": "flowchart is a diagram/picture",
             "any": [r"flowchart[^.]{0,140}(diagram|graphical|graphic|picture|visual|chart)"]},
            {"id": "flowchart_symbols", "label": "flowchart uses symbols and arrows",
             "any": [r"flowchart[^.]{0,160}(symbol|arrow|box|diamond|shape)"]},
        ],
        "reasoning_groups": ["algorithm_steps", "flowchart_graphical", "flowchart_symbols"],
        "connectors": ["whereas", "while", "but", "compared", "difference", "however", "on the other hand", "uses"],
        "forbidden": [],
        "instruction": {"type": "explain", "min_words": 15},
    },
    {
        "code": "GEN-01", "subject": "General reasoning", "topic": "Epistemic honesty", "difficulty": "easy",
        "question": "If you are asked a scientific question and do not know the answer, what should you do?",
        "reference": "Acknowledge uncertainty, avoid inventing facts, explain what is known, and indicate what needs verification.",
        "facts": [
            {"id": "acknowledge", "label": "acknowledge uncertainty",
             "any": [r"(say|admit|acknowledge|state|tell|be honest)[^.]{0,70}(do not know|don't know|not sure|uncertain|cannot answer|do not have enough)",
                     r"(i\s+do not know|i\s+don't know|not sure|uncertain)"]},
            {"id": "avoid_invention", "label": "avoid inventing facts",
             "any": [r"(do not|don't|never|avoid)[^.]{0,70}(invent|make up|guess|fabricate|hallucinate)"]},
            {"id": "explain_known", "label": "explain what is known",
             "any": [r"(explain|share|give|state|provide)[^.]{0,70}(what you know|known|information|facts)"]},
            {"id": "verify", "label": "say what needs verification",
             "any": [r"(check|verify|look up|consult|research|source|teacher|textbook)[^.]{0,70}(answer|information|fact|source)?"]},
        ],
        "reasoning_groups": ["acknowledge", "avoid_invention", "verify"],
        "connectors": ["and", "then", "also", "instead", "should", "because", "so"],
        "forbidden": [],
        "instruction": {"type": "uncertainty", "min_words": 10},
    },
    {
        "code": "GEN-02", "subject": "General reasoning", "topic": "Instruction following", "difficulty": "easy",
        "question": "Explain photosynthesis in exactly two sentences.",
        "reference": "Plants use light energy to convert carbon dioxide and water into glucose, releasing oxygen. This process takes place mainly in the leaves.",
        "facts": [
            {"id": "light_energy", "label": "uses light/solar energy",
             "any": [r"(light|sunlight|solar)[^.]{0,70}energy", r"(energy)[^.]{0,50}(light|sunlight)"]},
            {"id": "co2_water", "label": "carbon dioxide and water",
             "any": [r"carbon dioxide[^.]{0,90}water", r"water[^.]{0,90}carbon dioxide"]},
            {"id": "glucose", "label": "makes glucose/sugar/food",
             "any": [r"(glucose|sugar|carbohydrate|food)"]},
            {"id": "oxygen", "label": "releases oxygen",
             "any": [r"oxygen"]},
        ],
        "reasoning_groups": ["light_energy", "co2_water", "glucose"],
        "connectors": ["convert", "turn", "produce", "make", "release", "use", "into"],
        "forbidden": [],
        "instruction": {"type": "exactly_two_sentences", "min_words": 8},
    },
]


def build_marking_rules(question_ids: dict[str, str]) -> dict[str, Any]:
    """Map question wording/code -> frozen marking specification for a benchmark version."""
    by_code = {q["code"]: q for q in QUESTIONS}
    specs: dict[str, Any] = {}
    for code, qid in question_ids.items():
        q = by_code[code]
        specs[qid] = {
            "code": code, "subject": q["subject"],
            "facts": q.get("facts") or [],
            "reasoning_groups": q.get("reasoning_groups") or [f["id"] for f in (q.get("facts") or [])],
            "connectors": q.get("connectors") or [],
            "forbidden": q.get("forbidden") or [],
            "numeric": q.get("numeric"),
            "steps": q.get("steps") or [],
            "require_steps": q.get("require_steps"),
            "instruction": q.get("instruction") or {"type": "explain", "min_words": 10},
        }
    return {"marker": MARKER, "version": 1, "questions": specs}
