# On-Device Model Installation Report

Date: 2026-12-13
Runtime: llama.cpp server (`tools/llama.cpp/llama-server.exe`)
Manifest: `reports/model_manifest.json`

## 1. Required model status

| Model | Repository / revision | File / quantisation | Size | Status |
| --- | --- | --- | ---: | --- |
| Qwen3 0.6B | `Qwen/Qwen3-0.6B-GGUF` @ `23749fef…590a` | `Qwen3-0.6B-Q8_0.gguf` / Q8_0 | 639,446,688 B | Downloaded, SHA-256 verified, registered; runtime test blocked by host RAM |
| Qwen2.5 1.5B Instruct | `Qwen/Qwen2.5-1.5B-Instruct-GGUF` @ `91cad511…ead9` | `qwen2.5-1.5b-instruct-q4_k_m.gguf` / Q4_K_M | 1,117,320,736 B | Downloaded, SHA-256 verified, registered; runtime test blocked by host RAM |
| Gemma 3 1B IT | `google/gemma-3-1b-it` @ `dcc83ea8…8752` | none | — | Blocked: gated manual access, no official GGUF |
| Llama 3.2 1B Instruct | `meta-llama/Llama-3.2-1B-Instruct` @ `92131767…38b6` | none | — | Blocked: gated manual access, no official GGUF |
| SmolLM2 1.7B Instruct | `HuggingFaceTB/SmolLM2-1.7B-Instruct` @ `31b70e2e…8674` | none | — | Blocked: no official GGUF |

Expected SHA-256:

- Qwen3 0.6B: `9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031`
- Qwen2.5 1.5B: `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`

## 2. Why three models are blocked

The official repositories for Gemma 3 1B IT and Llama 3.2 1B Instruct are gated: access must be
granted manually through Hugging Face, and neither official repository publishes a GGUF file. The
official SmolLM2 1.7B repository also publishes no GGUF. Phase 8 forbids unofficial repositories and
silent substitution, so these three are recorded as blocked rather than downloaded from a third-party
converter.

The pre-existing SmolLM2 **135M** model came from a third-party GGUF converter before this phase. It
remains registered and usable for pipeline checks but is not part of the required set and must not be
used for official benchmark claims.

## 3. Download and integrity procedure

1. Resolve the exact repository commit and LFS SHA-256 from the Hugging Face API.
2. Download only from
   `https://huggingface.co/{repo}/resolve/{commit}/{filename}`.
3. Because single-connection throughput on this host was ~50 KB/s, both transfers were paused after a
   verified partial prefix and resumed with parallel HTTP range requests
   (`scripts/parallel_gguf_fetch.py`, 16 workers, 8 MB chunks) from the same pinned URL.
4. Concatenate the partial prefix and ordered chunks; reject unless the final size equals the
   expected size and the full SHA-256 equals the LFS digest.
5. Register the file with its repository, revision, licence, expected SHA-256 and provenance.
6. Load with llama.cpp and run a smoke prompt before changing status to tested.

A file is never described as installed on the strength of a partial download alone.

## 4. Host resources

At the start of installation the host reported:

- Disk free: 8.5 GB (needed: ~1.76 GB total for both files plus margin).
- Available RAM: 789 MB of 7,399 MB.

Disk is sufficient. RAM may prevent loading the 1.5B Q4_K_M model while other processes are running;
the model-start resource gate will report the shortfall instead of forcing a load. Measurement is
re-checked at load time. No unrelated process is terminated to make room.

## 5. Qwen2.5 1.5B verification result

- Full SHA-256 matches the Hugging Face LFS digest (`6a1a2eb6…407e`); size matches exactly
  (1,117,320,736 bytes).
- GGUF metadata read succeeded; registry status `metadata_ok`, integrity `sha256_verified`,
  installation state `installed`.
- llama.cpp load was blocked by the RAM safety gate at `n_ctx=512`: needs ~1,430 MB plus a 518 MB
  safety margin (1,948 MB total) while ~797 MB was available.
- The status was restored to `metadata_ok` with `POST /api/models/{id}/recheck`. No test-prompt
  result is claimed.

**Qwen2.5 1.5B is downloaded and integrity-verified but not runtime-tested.** About **1.15 GB more
free RAM** is required for a load attempt at the smallest tested context.

## 6. Qwen3 verification result

- Full SHA-256 matches the Hugging Face LFS digest (`9465e63a…b031`); size matches exactly.
- GGUF metadata read succeeded; registry status `metadata_ok`, integrity `sha256_verified`,
  installation state `installed`.
- llama.cpp load was blocked by the app's RAM safety gate:
  - with `n_ctx=512`: needs ~988 MB plus a 518 MB safety margin (1,506 MB total);
  - available at the final retry: 719 MB — about 787 MB short.
- The load attempt transiently set status `failed`; `POST /api/models/{id}/recheck` restored
  `metadata_ok` after re-verifying the file. No test-prompt result is claimed.

**Qwen3 is downloaded and integrity-verified but not runtime-tested.** About **0.79 GB more free
RAM** is needed before a retry at `n_ctx=512`; close other applications rather than terminating
unrelated processes.

## 7. Pending verification

- Qwen2.5 1.5B: complete download, SHA-256, metadata, registration. Its runtime need is larger
  (~2 GB model plus safety margin), so a load attempt would also be gated on this host.
- Gemma 3, Llama 3.2 and SmolLM2 1.7B remain blocked; no installation or test claim is made.

This section is updated only after the checks actually succeed. See the final status in
`docs/MODEL_BENCHMARK_FINAL_REPORT.md`.
