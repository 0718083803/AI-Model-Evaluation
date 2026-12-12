# Workspace Isolation Report (Phase 4)

Date: 2026-12-12

## Problem

List endpoints filtered by workspace, but direct-by-ID routes did not. Any caller who knew or
guessed an ID could read or mutate an experiment, response, export, benchmark suite or benchmark
version owned by another workspace. Legacy rows with no owner also needed a deterministic owner so
existing education data did not disappear.

## Ownership model

- A resource's owner is `resource.workspace_id`, or the default **Education Workspace** when the
  column is NULL (legacy rows created before workspaces).
- The requested workspace is resolved from the `workspace_id` query parameter/body. An omitted
  parameter resolves to the default workspace, preserving the pre-workspace education workflow.
- Unknown IDs and cross-workspace IDs both return **404** with a generic entity name (`Experiment`,
  `Response`, benchmark entities). The response never states that the object exists elsewhere.
- A workspace ID that cannot be resolved returns 400, not a silent fallback to another workspace.

## Routes hardened

### Experiments and responses (`api/experiments.py`)

`GET /experiments/{eid}`, `/responses`, `/comparison`, `/export.{fmt}`; `POST /{eid}/start`,
`/cancel`, `/rejudge`, `/duplicate`; `GET /responses/{rid}`; `POST /responses/{rid}/human-mark`,
`/review`; `GET /compare`, `/leaderboards/{board}`, `/judge/agreement`. Dataset (`gresp_`) and
benchmark responses both resolve ownership through the parent experiment before any state change.
Leaderboards and judge agreement filter their aggregates to the owning workspace.

Benchmark results (`api/platform.py`) use the same helper for read routes.

### Benchmarks (`api/benchmarks.py`, `benchmarks/service.py`)

Suite creation records `workspace_id`. Suite listing, version detail, add/remove questions, split
changes, publish, retire and creating a new version verify that the suite belongs to the requested
workspace. `runner.create_experiment` also rejects a published version whose suite belongs to a
different workspace, so ownership cannot be bypassed by creating an experiment directly.

### Exports and reports

Experiment export, compare and report URLs carry the active workspace from the UI. Server-side
export routes run the same ownership check before generating any file, so a valid session in the
wrong workspace cannot download another workspace's responses.

## Frontend changes

The active workspace (`localStorage: eval-lab.activeWorkspace`) is now sent on every affected API
call in Experiments, Experiment Detail, Results, Reports, History, Evaluation Centre, Dashboard,
Benchmark Studio, Comparisons and Document Library. Without this, the stricter backend would have
broken legitimate navigation; the UI was re-verified in a browser after the change.

## Regression tests

`backend/tests/test_security_isolation.py` — 5 tests, all passing:

1. Experiment and response reads: owning workspace 200; other workspace and omitted workspace 404;
   unknown ID 404; export denied to the other workspace and allowed to the owner.
2. Mutations (start, cancel, rejudge, duplicate): cross-workspace 404, experiment state unchanged,
   no duplicate created.
3. Response review/human-mark: cross-workspace 404, state unchanged; owner can review and mark.
4. Benchmark suite/version reads and publish/new-version: cross-workspace 404; lists filtered.
5. Benchmark experiment creation with another workspace's version: 400 "different workspace";
   valid default-workspace creation works and cross-workspace read is 404.

Existing educational tests (`test_pipeline.py`, `test_acceptance.py`, `test_platform.py`) still pass,
which demonstrates that default-workspace benchmarks, historic experiments and exports continue to
work.

## Residual boundary

Workspace isolation is an application data boundary for one operator on one computer. It is not an
OS-user or remote authentication boundary. Anyone who can read the data directory can read the
SQLite file directly; the Phase 4 requirement was to prevent cross-workspace ID retrieval through
the API, which is now enforced and tested.
