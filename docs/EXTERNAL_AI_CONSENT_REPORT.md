# External AI Consent Report (Phase 4)

Date: 2026-12-12

## 1. Local vs external processing

The platform distinguishes three endpoints:

| Endpoint | Determination | Leaves the computer? |
|---|---|---|
| Local model runtime (`runtime` managed by the model lab) | Local process | No |
| Local OpenAI-compatible server (e.g. `http://127.0.0.1:…`, private LAN host) | `ProviderConfig.is_external` false | No |
| Hosted OpenAI-compatible API (`https://api.example.com/v1`) | `is_external` true | Yes |
| Judge / second judge provider | Same `is_external` rule | Depends |

`is_external` is derived from provider kind and endpoint host (loopback/private hosts are local).
A model that references an unresolvable external configuration is treated as external, not local.

## 2. Two independent gates

1. **Master switch** — `AppSettings.external_ai_enabled` is authoritative. When it is off, no
   request can leave the machine: the central guard in `provider_for_model` and the judge guard
   `ensure_external_allowed` both refuse. Experiment creation is still allowed in this state, and
   subjective answers remain `pending_review` (this is the behaviour the pipeline regression relies
   on).
2. **Per-run consent** — When the switch is on **and** the run would use at least one external
   provider, the operator must explicitly confirm that run. Consent is checked at three points:
   - experiment creation (dataset experiments and benchmark experiments),
   - `start_experiment` (for experiments created earlier or duplicated),
   - the background job before it sets status `running` (covers retries/resumes).

Consent is stored per experiment in `Experiment.config["external_consent"]`; it is never global and
never inherited by later runs. A new experiment starts without consent.

## 3. What is recorded and shown

At creation the server snapshots `Experiment.config["external_processing"]`:

```json
{
  "data": "the selected dataset questions, prompts and approved reference answers",
  "providers": [
    {"role": "model", "model": "Model X", "provider": "cloud", "kind": "openai_compat",
     "base_url": "https://…", "remote_model_name": "…"},
    {"role": "judge", "provider": "judge", "kind": "openai_compat", "base_url": "https://…",
     "remote_model_name": "…"}
  ]
}
```

This records **which provider** and **what data category** would be sent, alongside the run. If no
external endpoint is involved the snapshot is absent/null and no consent is requested.

## 4. UI behaviour

- **Experiments page**: loads `/api/settings`, computes external models and judge targets. When the
  switch is on and a target is external, a consent checkbox names the targets and states it applies
  to this run only; the create button stays disabled until it is ticked. When the switch is off, a
  warning explains that external runs are blocked instead.
- **Evaluation Centre** (benchmark experiments): same consent block including the second judge;
  `external_consent` is sent in the payload and the start button is gated.
- **Model Lab**: a model bound to an external provider shows a consent checkbox; the "Test prompt"
  button is disabled until it is ticked, and `external_consent` is sent with the test request. When
  the switch is off, the note explains the test is blocked rather than silently doing nothing.

## 5. API rules

- `POST /api/experiments` (dataset) and benchmark creation return 400 with a message naming the
  providers when the switch is on, an external endpoint is involved, and consent is missing.
- `POST /api/models/{id}/test` returns 403 for an external provider when the switch is off, and 400
  when consent is missing; the message identifies the provider and base URL.
- Missing consent is rejected **before** any provider call is made, so no data is transmitted during
  a rejected attempt.

## 6. Regression tests

`backend/tests/test_external_consent.py` — 3 tests:

1. **Dataset experiment**: switch off → creation allowed with a snapshot and pending answers; switch
   on without consent → 400; a consented run starts; a second run created via the same path without
   consent → 400 (consent is not reused).
2. **Model test**: switch off → 403 without calling the provider; switch on without consent → 400;
   with consent → provider mocked and called once with the supplied consent.
3. **Benchmark experiment**: switch off → allowed with snapshot; switch on → 400; start of a
   consent-less benchmark run → 400; consented creation succeeds.

The existing pipeline suite still passes with an external judge and the switch off, proving the
master switch still short-circuits safely.

## 7. Limitations

- Consent is an operator confirmation stored with the experiment; it is not an audit signature and
  does not identify a person.
- If a provider's endpoint is edited after an experiment is created, the stored snapshot reflects
  the provider at creation time. Starting the experiment re-evaluates the current providers and
  requires consent again if the switch is on.
- No request-level redaction is implemented; whatever prompt/answer data the experiment sends is
  exactly what the consent text describes.
