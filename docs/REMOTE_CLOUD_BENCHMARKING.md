# Remote cloud benchmarking

Status: **implemented and tested locally; no real Kaggle inference has been performed yet.**
On 2026-12-15 the Mathematics version was approved (on operator instruction following an automated
correctness pre-check; not independent subject-expert validation) and frozen, and a 10-question,
1-repeat Qwen3-0.6B test-split smoke bundle was prepared (`exp_85311d043f3a4d918cf6`). No model may
be described as benchmarked until the Kaggle smoke run completes and its results are imported.
The other four subject versions remain pending approval and are not frozen.

This feature runs model inference on a user-controlled cloud GPU notebook (initially Kaggle) while
Nexora stays local. The local computer never downloads, installs, loads or hosts these models as
part of this workflow; there is no Ollama or local model server requirement for it, and no local
CPU/GPU inference is used. The application never exposes an inference endpoint, never uploads files
by itself, and never calls a paid API. You export approved bundles (one per subject), select 1–4
models and one or more subjects in the notebook, run the models sequentially with memory released
between them, download the result files, and import them back. Import re-validates the bundle,
dataset, questions, model revision and response coverage before storing anything.

## 1. Architecture

```
approved + frozen dataset version (local SQLite)
        │
        ▼
POST /api/remote/runs  ──►  data/remote_runs/<experiment>/bundle.jsonl
        │                    manifest + questions + references + prompt hashes (+ subject, timeout)
        ▼
download bundle(s) ──► private Kaggle dataset/notebook ──► one pinned model at a time (sequential)
        │                                                    preflight → download → verify → load
        │                                                    → generate → release model/memory
        ▼
POST /api/remote/runs/<id>/import  ──►  local evaluators ──► Experiment / responses / scores
```

The imported run uses the same `Experiment`, `ExperimentModel`, `GenericResponse`,
`GenericEvaluation` and `HardwareMeasurement` records as a local dataset experiment. It therefore
appears in Dataset experiments, comparisons, human review and exports. Evaluation is performed
locally on the imported text, so academic accuracy is independent of cloud hardware. Kaggle GPU
numbers are cloud deployment measurements and are **not** comparable with Android phone
performance.

Remote model identities are registered in Models with runtime `remote_cloud` and status
`remote_only`. They are **not installed locally**, have no model file or SHA-256, and cannot be
used to start a local experiment.

## 2. Prerequisites

1. A dataset version that is **frozen** and whose selected records are all
   `approved_for_benchmarking`. Legacy datasets without review statuses are refused for remote
   export. This is stricter than local experiments and is deliberate.
2. A Kaggle account with GPU quota and Internet enabled in the notebook. Free Kaggle GPU quota is
   not guaranteed; never enable paid compute to bypass a quota.
3. For Gemma 3 1B IT: accept the Gemma Terms of Use on the official Hugging Face repository and add
   a Kaggle Secret named `HF_TOKEN` with a read token (the repository is gated). The other three are
   open. No mirror, conversion or unofficial repository is used.
4. Only approved, permission-cleared benchmark content. Do not include learner names, IDs or
   other confidential information in a dataset that will be exported.

The notebook requires a CUDA GPU (`torch.cuda.is_available()`); if no GPU is attached it stops with
an explicit message and never falls back to CPU inference.

## 3. Prepare a run locally

Start the app as usual (`start.bat`) and open **Remote cloud** in the sidebar. The page states that
models run remotely on Kaggle and lists the four configured models with repository, pinned
revision, licence, context window, access and remote-execution status. It also shows a 7-step
runbook, the prepared bundles, and imported experiments with per-model completed/failed/pending
states. The API and CLI below do exactly the same thing.

The four pinned identities are:

| Key | Model | Repository | Revision | Licence | Context |
|---|---|---|---|---|---|
| `qwen3-0.6b` | Qwen3 0.6B | `Qwen/Qwen3-0.6B` | `c1899de…47ca` | Apache-2.0 | 32768 |
| `gemma-3-1b-it` | Gemma 3 1B IT | `google/gemma-3-1b-it` | `dcc83ea…8752` | Gemma Terms of Use (gated) | 32768 |
| `qwen2.5-1.5b-instruct` | Qwen2.5 1.5B Instruct | `Qwen/Qwen2.5-1.5B-Instruct` | `989aa79…a306` | Apache-2.0 | 32768 |
| `smollm2-1.7b-instruct` | SmolLM2 1.7B Instruct | `HuggingFaceTB/SmolLM2-1.7B-Instruct` | `31b70e2…8674` | Apache-2.0 | 8192 |

Llama 3.2 1B is **excluded** from this initial four-model experiment: it is absent from the
catalogue, the API rejects its key, and the notebook refuses it. It has not been substituted with
anything else.

`GET /api/remote/models` returns the full catalogue with revisions, licences, context lengths and
gated flags.

Example request (Git Bash or similar):

```bash
cat > prepare.json <<'JSON'
{
  "name": "Mathematics test split — cloud smoke",
  "workspace_id": "ws_...",
  "dataset_version_id": "dsv_...",
  "split": "test",
  "model_keys": ["qwen3-0.6b", "gemma-3-1b-it", "qwen2.5-1.5b-instruct", "smollm2-1.7b-instruct"],
  "record_ids": [],
  "repeats": 1,
  "generation": {"temperature": 0.2, "top_p": 0.95, "top_k": 40, "max_tokens": 512,
                 "n_ctx": 4096, "repeat_penalty": 1.1, "seed": 42}
}
JSON
curl -sS -H "X-Eval-Client: 1" -H "Content-Type: application/json" \
     --data @prepare.json http://127.0.0.1:8765/api/remote/runs
```

`model_keys` accepts 1–4 of the four keys. `record_ids` is optional: when set, only those approved
records from the chosen split are bundled (use internal `dsr_…` IDs or external IDs from
`GET /api/dataset-versions/<id>/records`). Use two or three records for the smoke test, then omit it
for the full split. Prepare a separate run/bundle for each subject; a run covers one subject and
one dataset version, and results are never mixed across subjects.

Download the bundle:

```bash
curl -sS -H "X-Eval-Client: 1" -OJ \
  "http://127.0.0.1:8765/api/remote/runs/<experiment-id>/bundle?workspace_id=<ws-id>"
```

The bundle is JSONL:

* line 1: manifest — experiment, workspace, dataset/version IDs, dataset SHA-256, subject,
  `timeout_s`, schema, generation settings, evaluation settings, pinned models, approval record;
* one line per question — `record_id`, `external_id`, split, input, reference, metadata, the
  exact system/user messages, assembled prompt and `prompt_sha256`.

It contains reference answers. Upload it only to a private Kaggle dataset/notebook, and delete it
when done if your data policy requires that.

## 4. Run on Kaggle

1. Create a **private** Kaggle notebook, attach a GPU accelerator and enable **Internet**.
2. Upload the bundle JSONL file(s) as a private Kaggle dataset (for several subjects, put all the
   subject bundles in the input dataset; the notebook auto-discovers `*bundle*.jsonl` under
   `/kaggle/input` and ignores result/partial files).
3. Add the Secret `HF_TOKEN` only if a gated model (Gemma 3) is selected.
4. Import `remote/kaggle/nexora_remote_benchmark.ipynb`.
5. In the configuration cell:
   * leave `MODEL_KEYS = []` to run all four models present in every selected bundle, or set a
     subset such as `["qwen3-0.6b", "gemma-3-1b-it"]` (1–4 models);
   * leave `BUNDLE_PATHS = []` for automatic discovery, or list explicit bundle paths (one per
     subject) to choose specific subjects/bundles.
6. Run the install, configuration, environment and inference cells. The inference cell runs
   models **one at a time**: for each model it verifies the pinned revision and required files,
   runs a resource preflight, downloads only the needed files, verifies each file's SHA-256, loads
   with the model's own chat template, generates every pending question for every selected bundle,
   then deletes the model and frees GPU/RAM before the next model. If preflight detects insufficient
   GPU VRAM, system RAM or disk it stops before downloading and reports the exact additional MB
   required; partial responses already saved remain on disk.
7. When it finishes, run the finalise cell. For each complete bundle × model it writes
   `nexora_results_<subject>_<experiment>_<model>.jsonl` and a `.zip`, prints the result SHA-256 and
   the local import command, and lists any incomplete combinations (which are not finalised).
   Result files exist only for complete question × repeat coverage.

### Compatibility and preflight

* The notebook checks GPU presence, GPU name, free VRAM, available system RAM and free disk before
  each download/load, and estimates model weight memory, peak VRAM and load RAM from the pinned
  parameter count.
* Compute capability ≥ 8.0 selects `bfloat16`, otherwise `float16`; the dtype is recorded in every
  row and result manifest.
* Each model is loaded with `trust_remote_code=False`, its resolved `model_type` is checked against
  the expected architecture (qwen3, gemma3, qwen2, llama), and the tokenizer must provide a chat
  template. Qwen3 is rendered with `enable_thinking=False`; other models use their native template
  (with a system-folded fallback where a template has no system role, recorded as
  `native_system_folded`). No generic fallback template is used.
* Prompt plus requested `max_tokens` must fit the model context limit recorded in the catalogue.

### Stopping and resuming

* Interrupting the cell or stopping the session is safe. Every finished response is appended,
  flushed and fsynced to `nexora_<subject>_<experiment>_<model>.responses.partial.jsonl`.
* Rerunning the notebook skips completed rows and bundles without re-downloading or reloading a
  model that has nothing left to do, and continues from the partial files. Completed responses are
  never duplicated.
* Resuming on a different GPU model is refused, because mixing hardware would make latency and
  VRAM figures non-equivalent.
* A partial model file cannot be imported. Nexora requires the exact question × repeat coverage.
  Either finish the run or remove that model from `MODEL_KEYS` (the other models' results can still
  be imported; the experiment stays `partial` until all selected models arrive).

### What the notebook records

* pinned repository and commit revision; the notebook checks the repository resolves to exactly
  that commit, records a SHA-256 for every downloaded model file, and refuses to load if no weight
  or expected file is missing;
* runtime and library versions, GPU name/capacity, dtype, architecture, tokenizer/model classes,
  chat-template presence/mode, context window, CPU count;
* model load time (first-session load time kept across resumes, plus last load time and session
  count);
* per response: **input token count**, output (`completion_tokens`) count, first-token latency
  (prefill + first decoding step), total generation latency, tokens/s, process RSS after the
  request, per-request peak allocated GPU memory, seed, chat-template mode;
* failures as `runtime_failure` or `timeout` with the error text, never as zero;
* empty generation as `empty`, never as zero.

System RAM is sampled after each request, not continuously host-wide. GPU peak is PyTorch's
allocator peak, not total board VRAM use. Hardware metadata is recorded per run and the manifest
states that these are Kaggle cloud GPU measurements, not comparable with Android phone performance.

## 5. Import results locally

Use the CLI (the app must be running, loopback only):

```bat
backend\.venv\Scripts\python.exe scripts\import_remote_results.py ^
  --experiment-id exp_... --file nexora_results_<subject>_exp_..._qwen3-0.6b.jsonl
```

Or POST the text:

```bash
python - <<'PY'
import json, pathlib, urllib.request
text = pathlib.Path("results.jsonl").read_text(encoding="utf-8")
req = urllib.request.Request(
    "http://127.0.0.1:8765/api/remote/runs/<experiment-id>/import",
    data=json.dumps({"results_jsonl": text}).encode(),
    headers={"Content-Type": "application/json", "X-Eval-Client": "1"}, method="POST")
print(urllib.request.urlopen(req).read().decode())
PY
```

Validation performed before a single response is stored:

1. experiment mode, workspace and prepared bundle exist;
2. stored bundle checksum still matches;
3. exactly one runtime manifest with the remote-results schema;
4. experiment ID, bundle ID, bundle SHA-256, dataset version ID and dataset SHA-256 match;
5. `real_inference` is true; mock runs are refused;
6. generation settings, timeout and model key match the prepared run;
7. repository and commit revision match the pinned catalogue entry;
8. model was selected for this run and has not already been imported;
9. every response references a bundled record, valid repeat, exact prompt SHA-256 and allowed
   status; duplicates and extra rows are refused; `input_tokens` must be a non-negative integer
   when present;
10. all expected question × repeat rows are present;
11. the frozen dataset still hashes to the recorded value and still produces the same prompts;
12. runtime and hardware blocks are present and provider is Kaggle.

Any failure returns HTTP 400 and rolls back the whole import. Importing the same model twice is
refused rather than silently merged.

After import, the experiment status becomes `completed` or `completed_with_failures` when every
selected model has arrived, otherwise `partial`. On the Remote cloud page each run shows its
subject, dataset version, and per-model state (completed / failed / pending); a model imported with
runtime failures or timeouts is shown as failed, and an experiment is never marked fully completed
while any selected model is missing or failed. Academic scores are computed locally with the
dataset's evaluators and per-record evaluator overrides. Human review remains available. The model
comparison exposes a `deployment.cloud` block with the runtime, hardware, GPU/RAM metrics and mean
and total input tokens, and removes the local-runtime "GPU metrics are not captured" warning.

## 6. Smoke gate before the full benchmark

Do not start the full 4 models × 5 subjects matrix first. Use this sequence:

1. Approve and freeze the subject version, then prepare a small run: either the test split (10
   questions for Mathematics) or `record_ids` set to two or three approved test-split records.
   There is no approval/freeze bypass.
2. Prepare **one** model (`qwen3-0.6b` is already prepared as `exp_85311d043f3a4d918cf6`),
   `repeats: 1`.
3. Run it on Kaggle, complete the finalise cell, import.
4. Confirm in Experiment detail that response rows equal questions, coverage is complete, scores
   appear, input/output token counts and GPU metrics are present, and no failure was converted to
   zero.
5. Confirm that importing a tampered or incomplete copy is rejected (automated tests cover this).
6. Only then widen to all test-split questions, the other three models (select 2–4 in `MODEL_KEYS`),
   and the other subjects (approve, freeze, prepare one bundle per subject, and place all bundles
   in the notebook input).

As of 2026-12-15 the remote smoke test has **not** been executed on Kaggle. Do not claim cloud
results until it has.

## 7. Security and data handling

* The app listens on loopback only; this feature adds no listener, no public inference endpoint and
  no Kaggle-to-localhost access. Files move only by explicit export/import.
* Bundles are created only on explicit local request. The app does not upload anything.
* Only approved records are exported; the exporter stores the dataset hash, record IDs and prompt
  hashes in the bundle and re-checks them at import.
* Secrets are never printed by the notebook and never stored in Nexora. Do not paste a token into
  a bundle, question, output, error message or result file.
* Result files contain model outputs and benchmark references. Keep them private; exports redact
  credential-like configuration, but the raw result JSONL is not encrypted.
* Import is local-only and no result is accepted from an arbitrary remote endpoint.
* No paid cloud resources are purchased automatically; the workflow uses free Kaggle notebook
  resources and free Hugging Face model downloads under each model's licence.

## 8. Limitations

* A remote notebook is user-controlled. Nexora can verify internal consistency and completeness,
  but cannot cryptographically prove that a claimed GPU/model actually produced the text. Keep the
  Kaggle run logs and notebook version for audit.
* Kaggle output retention, GPU type availability and quotas are outside this project's control;
  free GPU types (for example T4 ×2 or P100) and session limits vary by account and time. The
  notebook uses a single GPU and loads one model at a time, so all four do not need to fit at once.
* The notebook reports PyTorch allocator peak, not board-level VRAM; CPU utilisation is not
  sampled.
* Resumed runs report the maximum sampled GPU/RAM values across the rows in the file, and refuse
  to mix GPU models.
* Model load time is recorded from the first session that produced the partial file.
* No result is imported for a model that was not selected in the prepared run; changing models or
  revisions requires a new bundle.
* Bundles prepared before this configuration may lack `subject`/`timeout_s` in their manifest; the
  notebook and importer tolerate that (subject falls back to the dataset-name mapping and timeout
  falls back to 120 s).
* The four non-Mathematics subject versions remain pending human approval. Remote export is
  blocked until a human approves and freezes them.

## 9. Troubleshooting

| Symptom | Cause / action |
|---|---|
| `Only frozen dataset versions…` | Approve every selected record and freeze the version first |
| `Only questions approved for benchmarking…` | A selected record is pending/rejected; approve or exclude it in a new version |
| `Found 0 bundle files` | Put the bundle JSONL under `/kaggle/input` or set `BUNDLE_PATHS` explicitly |
| `Unknown MODEL_KEYS` | Only `qwen3-0.6b`, `gemma-3-1b-it`, `qwen2.5-1.5b-instruct`, `smollm2-1.7b-instruct` are allowed (Llama 3.2 is excluded) |
| `No GPU is attached` | Enable a Kaggle GPU accelerator; CPU fallback is not supported |
| `Resource preflight failed… additional N MB … required` | Use a larger GPU / free space, or deselect that model in `MODEL_KEYS`; partial rows are kept |
| Gated model 401/403 | Accept the Gemma Terms of Use on `google/gemma-3-1b-it` and set `HF_TOKEN` |
| Import says checksum/dataset hash differs | The bundle or database changed; create a new remote run |
| Import says content incomplete | Resume the notebook; a partial model file is not importable |
| Import says already imported | One model result per prepared model; create a new run for a rerun |
| Notebook stops mid-model | Rerun the notebook on the same GPU type; completed rows are kept and no rows are duplicated |
| OOM on a large model | Use a larger GPU/another session; do not reduce max tokens silently to make a result look complete |

## 10. Automated coverage

`backend/tests/test_remote_benchmarking.py` covers catalogue shape (exactly four pinned models,
Llama rejected), approved/frozen gating, subject propagation, bundle contents and download,
`timeout_s` and `input_tokens` in the round trip, complete and four-model partial imports with
per-model states, cloud metrics including mean/total input tokens, refusal of local start for
remote runs, duplicate import, rejection with rollback for checksum, prompt, coverage, duplication,
model revision, model key, invalid `input_tokens` and mock-run tampering, plus a Kaggle notebook
structure test (cell layout, Python compilation, catalogue/pin sync, no `trust_remote_code=True`).
