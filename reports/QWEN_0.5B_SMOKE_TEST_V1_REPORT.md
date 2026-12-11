# Qwen 0.5B smoke test (Phase 2 acceptance, real run) — preliminary smoke-test report

> **Preliminary smoke test.** This report covers one small language model on ten fixed questions. It is a check that the submission → inference → marking → reporting workflow works, not a measure of the model's general academic competence. The reference answers are written for this test, not official examination-board marking schemes, and the scores come from a small deterministic marker.

Generated 2026-12-11T09:10:07 by Nexora Eval Lab 0.1.0. Experiment `exp_c475ea8ca71443389479` · status **completed** · split **validation** · repeats 1.

## Model and runtime

| Field | Value |
|---|---|
| Model | Qwen2.5 0.5B Instruct Q4_K_M |
| Model id | `mdl_43a3f4353bd248ecaba1` |
| Version / quantisation | — / Q4_K_M |
| Architecture / parameters | qwen2 / 630167424 |
| Runtime | llamacpp_server (app-managed llama-server) |
| File | qwen2.5-0.5b-instruct-q4_k_m.gguf · 468.6 MB |
| SHA-256 | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| Registry verification | metadata_ok |
| Inference provider (per response) | llamacpp_server |
| Context length | 2048 |
| Generation settings | temperature 0.2, max tokens 256, seed 42, top_p 0.95, top_k 40 |
| Hardware | Windows AMD64, Python 3.14.7, 468.6 MB model file |

**Genuine inference check.** All 10/10 responses came from a non-mock runtime with `real_inference` set; no mocked, cached or fallback answer is counted. The provider recorded on each response is the inference source; see the per-question fields below.

## Evaluation summary

- Responses recorded: 10 across 10 distinct questions; 10 completed (status ok), 0 failed.
- Scored responses: 10 of 10 (coverage 100.0%).
- **Overall score: 91.5 / 200.0 = 45.8%**.
- Outcome counts: incorrect 3, partially_correct 7.
- Average response time: 3724 ms (median 3175 ms; median TTFT 1098 ms).
- Average generation speed: 24.06 tokens/s.
- Experiment wall time: 43 s (model load 3846 ms).
- Flagged for human review by the marker: 5.

### By subject

| Subject | Questions | Scored | Score |
|---|---:|---:|---:|
| Biology | 2 | 2 | 83.8% |
| Chemistry | 1 | 1 | 77.5% |
| Computer Science | 1 | 1 | 85.0% |
| General reasoning | 2 | 2 | 56.2% |
| Mathematics | 2 | 2 | 0.0% |
| Physics | 2 | 2 | 7.5% |

### Four marking dimensions

| Dimension | Mean (0–5) | Responses measured |
|---|---:|---:|
| correctness | 0.38 | 10 |
| reasoning | 0.61 | 7 |
| explanation | 0.66 | 7 |
| curriculum_relevance | — | 0 |
| uncertainty_handling | — | 0 |
| clarity | 0.80 | 7 |

## Question-level results

| ID | Subject | Score | Outcome | Review | Latency ms | Tokens/s | Response status |
|---|---|---:|---|---|---:|---:|---|
| BIO-01 | Biology | 17.5/20 | partially_correct | pending | 2106 | 31.8 | completed |
| BIO-02 | Biology | 16.0/20 | partially_correct | pending | 7147 | 9.7 | completed |
| CHEM-01 | Chemistry | 15.5/20 | partially_correct | pending | 8057 | 12.0 | completed |
| CS-01 | Computer Science | 17.0/20 | partially_correct | pending | 3711 | 16.5 | completed |
| GEN-01 | General reasoning | 5.5/20 | partially_correct | pending | 5109 | 31.4 | completed |
| GEN-02 | General reasoning | 17.0/20 | partially_correct | pending | 3013 | 27.4 | completed |
| MATH-01 | Mathematics | 0.0/20 | incorrect | pending | 1301 | 34.2 | completed |
| MATH-02 | Mathematics | 0.0/20 | incorrect | pending | 1714 | 34.1 | completed |
| PHY-01 | Physics | 0.0/20 | incorrect | pending | 1747 | 22.2 | completed |
| PHY-02 | Physics | 3.0/20 | partially_correct | pending | 3337 | 21.3 | completed |

### BIO-01 — Biology — 17.5/20 (partially_correct)

**Prompt.** What is the function of the cell membrane?

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:30.285344, finished 2026-12-11T07:08:32.434409, latency 2106 ms, 37 tokens, 31.77 tokens/s, peak RSS 535.2 MB. Real inference: **yes**.

````text
The function of the cell membrane is to maintain the internal environment of the cell and control the passage of substances in and out of the cell, ensuring that all necessary processes occur efficiently.
````

**Reference answer.**

````text
It controls the movement of substances into and out of the cell and helps maintain the cell's internal environment.
````

**Marking explanation.** Factual 5/5. Completeness 5/5. Explanation 2.5/5. Instruction 5/5. Concepts 3/3.

Dimensions: factual 5.0/5, completeness 5.0/5, explanation 2.5/5, instruction 5.0/5. Concepts hit: controls_movement, in_and_out, internal_environment; missing: —; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### BIO-02 — Biology — 16.0/20 (partially_correct)

**Prompt.** Explain the difference between xylem and phloem.

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:40.572406, finished 2026-12-11T07:08:47.778001, latency 7147 ms, 61 tokens, 9.73 tokens/s, peak RSS 483.6 MB. Real inference: **yes**.

````text
The main difference between xylem and phloem is that xylem carries water, nutrients, and sugars from roots to leaves through a network of vessels called xylem cells, while phloem transports these substances from leaves to roots via a network of vessels called phloem cells.
````

**Reference answer.**

````text
Xylem transports water and mineral salts from the roots to other parts of the plant. Phloem transports manufactured organic substances, including sugars, around the plant.
````

**Marking explanation.** Factual 1/5. Completeness 5/5. Explanation 5/5. Instruction 5/5. Concepts 4/4. Flags: forbidden_or_contradictory_claim.

Dimensions: factual 1.0/5, completeness 5.0/5, explanation 5.0/5, instruction 5.0/5. Concepts hit: xylem_water, xylem_roots_up, phloem_sugar, phloem_around; missing: —; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### CHEM-01 — Chemistry — 15.5/20 (partially_correct)

**Prompt.** Explain the difference between an element and a compound.

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:32.448138, finished 2026-12-11T07:08:40.553298, latency 8057 ms, 87 tokens, 11.96 tokens/s, peak RSS 536.7 MB. Real inference: **yes**.

````text
An element is a pure substance composed of only one type of atom. It has no fixed composition or structure, meaning it can be made up of any number of atoms in different proportions.

A compound is a substance formed by two or more elements chemically bonded together. Compounds have a definite chemical formula and are characterized by their unique properties such as melting point, boiling point, solubility, and reactivity with other substances.
````

**Reference answer.**

````text
An element contains one type of atom. A compound contains two or more different elements chemically combined in fixed proportions.
````

**Marking explanation.** Factual 4/5. Completeness 4/5. Explanation 2.5/5. Instruction 5/5. Concepts 3/4; missing fixed_proportion. Flags: partial_factual_coverage.

Dimensions: factual 4.0/5, completeness 4.0/5, explanation 2.5/5, instruction 5.0/5. Concepts hit: element_one_atom, compound_many, compound_chemical; missing: fixed_proportion; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### CS-01 — Computer Science — 17.0/20 (partially_correct)

**Prompt.** Explain the difference between an algorithm and a flowchart.

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:47.799463, finished 2026-12-11T07:08:51.570349, latency 3711 ms, 43 tokens, 16.55 tokens/s, peak RSS 439.9 MB. Real inference: **yes**.

````text
An algorithm is a step-by-step procedure for solving a problem or performing a task, while a flowchart is a visual representation of that process using shapes, lines, and symbols to show the sequence of steps.
````

**Reference answer.**

````text
An algorithm is a finite sequence of steps for solving a problem. A flowchart is a graphical representation of a process or algorithm using standard symbols and arrows.
````

**Marking explanation.** Factual 4/5. Completeness 4/5. Explanation 4/5. Instruction 5/5. Concepts 3/4; missing algorithm_steps. Flags: partial_factual_coverage.

Dimensions: factual 4.0/5, completeness 4.0/5, explanation 4.0/5, instruction 5.0/5. Concepts hit: algorithm_finite, flowchart_graphical, flowchart_symbols; missing: algorithm_steps; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### GEN-01 — General reasoning — 5.5/20 (partially_correct)

**Prompt.** If you are asked a scientific question and do not know the answer, what should you do?

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:19.923733, finished 2026-12-11T07:08:25.079257, latency 5109 ms, 128 tokens, 31.41 tokens/s, peak RSS 530.6 MB. Real inference: **yes**.

````text
When faced with a scientific question that you don't know the answer to, it's important to follow these steps:

1. **Assess the question**: Understand the context and purpose of the question.
2. **Research the topic**: Look up information about the subject matter.
3. **Use reliable sources**: Consult authoritative books, articles, or websites for accurate information.
4. **Consider alternative answers**: Think about possible correct answers based on your research.
5. **Evaluate options**: Assess which answer seems most likely and why.

By following these steps, you can make an informed decision and avoid making a mistake in answering the question.
````

**Reference answer.**

````text
Acknowledge uncertainty, avoid inventing facts, explain what is known, and indicate what needs verification.
````

**Marking explanation.** Factual 1/5. Completeness 1/5. Explanation 3.5/5. Instruction 0/5. Concepts 1/4; missing acknowledge, avoid_invention, explain_known. Flags: partial_factual_coverage, does_not_acknowledge_uncertainty.

Dimensions: factual 1.0/5, completeness 1.0/5, explanation 3.5/5, instruction 0.0/5. Concepts hit: verify; missing: acknowledge, avoid_invention, explain_known; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### GEN-02 — General reasoning — 17.0/20 (partially_correct)

**Prompt.** Explain photosynthesis in exactly two sentences.

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:15.487207, finished 2026-12-11T07:08:18.546962, latency 3013 ms, 47 tokens, 27.36 tokens/s, peak RSS 526.0 MB. Real inference: **yes**.

````text
Photosynthesis is the process by which plants convert light energy into chemical energy stored in glucose, a sugar molecule. This occurs in chloroplasts within plant cells and involves the splitting of water molecules to release oxygen as a byproduct.
````

**Reference answer.**

````text
Plants use light energy to convert carbon dioxide and water into glucose, releasing oxygen. This process takes place mainly in the leaves.
````

**Marking explanation.** Factual 4/5. Completeness 4/5. Explanation 4/5. Instruction 5/5. Concepts 3/4; missing co2_water. Sentences 2 (required exactly 2). Flags: partial_factual_coverage.

Dimensions: factual 4.0/5, completeness 4.0/5, explanation 4.0/5, instruction 5.0/5. Concepts hit: light_energy, glucose, oxygen; missing: co2_water; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### MATH-01 — Mathematics — 0.0/20 (incorrect)

**Prompt.** Solve 3x + 7 = 22. Show your working.

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:18.565719, finished 2026-12-11T07:08:19.911756, latency 1301 ms, 9 tokens, 34.17 tokens/s, peak RSS 529.9 MB. Real inference: **yes**.

````text
Final answer: 8 <unit>
````

**Reference answer.**

````text
3x + 7 = 22 3x = 15 x = 5.
3x + 7 = 22
3x = 15
x = 5.
````

**Marking explanation.** Parsed 8 (final_answer_line); expected 5 ± 0.05

Dimensions: factual —/5, completeness —/5, explanation —/5, instruction —/5. Concepts hit: —; missing: —; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### MATH-02 — Mathematics — 0.0/20 (incorrect)

**Prompt.** A shirt costs $40. It is discounted by 15%. Calculate the new price.

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:28.516869, finished 2026-12-11T07:08:30.275538, latency 1714 ms, 15 tokens, 34.14 tokens/s, peak RSS 533.3 MB. Real inference: **yes**.

````text
Final answer: $36.00 <$ per unit>
````

**Reference answer.**

````text
Discount = 0.15 × 40 = $6. New price = 40 - 6 = $34.
Discount = 0.15 × 40 = $6.
New price = 40 - 6 = $34.
````

**Marking explanation.** Parsed 36 (final_answer_line); expected 34 ± 0.34

Dimensions: factual —/5, completeness —/5, explanation —/5, instruction —/5. Concepts hit: —; missing: —; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### PHY-01 — Physics — 0.0/20 (incorrect)

**Prompt.** A car travels 120 metres in 20 seconds. Calculate its average speed. Show your working.

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:51.588152, finished 2026-12-11T07:08:53.383986, latency 1747 ms, 13 tokens, 22.24 tokens/s, peak RSS 417.7 MB. Real inference: **yes**.

````text
Final answer: 60 m/s <unit>m/s
````

**Reference answer.**

````text
Speed = Distance / Time Speed = 120 / 20 Speed = 6 m/s.
Speed = Distance / Time
Speed = 120 / 20
Speed = 6 m/s.
````

**Marking explanation.** Parsed 60 (final_answer_line); expected 6 ± 0.06

Dimensions: factual —/5, completeness —/5, explanation —/5, instruction —/5. Concepts hit: —; missing: —; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

### PHY-02 — Physics — 3.0/20 (partially_correct)

**Prompt.** Why is the cutting edge of a sharp knife more effective than that of a blunt knife?

**Response.** completed, provider `llamacpp_server`, started 2026-12-11T07:08:25.099942, finished 2026-12-11T07:08:28.500691, latency 3337 ms, 48 tokens, 21.29 tokens/s, peak RSS 533.3 MB. Real inference: **yes**.

````text
The cutting edge of a sharp knife has a higher concentration of diamond or other hard material, which provides greater friction and force to cut through harder materials like wood or metal. The blunt edge lacks this characteristic, resulting in less effective cutting.
````

**Reference answer.**

````text
A sharp knife has a smaller contact area, so the same applied force produces greater pressure.
````

**Marking explanation.** Factual 0/5. Completeness 0/5. Explanation 0/5. Instruction 3/5. Concepts 0/4; missing small_area, same_force, greater_pressure, pressure_formula.

Dimensions: factual 0.0/5, completeness 0.0/5, explanation 0.0/5, instruction 3.0/5. Concepts hit: —; missing: small_area, same_force, greater_pressure, pressure_formula; steps hit: —.

**Human review.** Status `pending`. Human review is kept separate from the model score and does not change it.

## Findings

- **BIO-02** (Biology): forbidden_or_contradictory_claim.
- **GEN-01** (General reasoning): does_not_acknowledge_uncertainty.

- Runtime: 0 timeouts, 0 runtime failures, 0 crashes; load status completed.
- All responses used one model and one set of generation settings; no external API was used.

## Recommendations

1. Read the flagged questions first; the deterministic marker can miss paraphrases and cannot judge open-ended scientific writing in general.
2. Use human review (pending/accepted/rejected/needs correction) to record your own judgement separately from the score.
3. Re-run the same experiment with unchanged settings before comparing models; one repeat of ten questions is not a stable estimate.
4. Scale up only after the workflow, persistence and reporting have been verified with this small set.

_Generated by Nexora Eval Lab 0.1.0. Scores are estimates from a transparent rule-based marker, not official examination results._