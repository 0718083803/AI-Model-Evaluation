# Phase 6 Pilot Safety and Participant Protection

Date: 2026-12-12
Applies to: supervised general and education pilots
Status: controls prepared; no external session executed

## 1. Architecture and access reality

Eval Lab is a single-operator local application. It has workspaces as an application boundary, not
multi-user authentication. There is no login, no role separation and no per-user encryption. The
pilot therefore uses:

- one operator-controlled computer;
- loopback-only access at `127.0.0.1:8765`;
- supervised use, with the operator present;
- test accounts/workspaces only, not personal accounts.

The application must not be exposed to a LAN, the internet, a tunnel or a shared remote desktop for
the pilot. Disabling the Host guard, CSRF header, CSP or other security controls to make
participation easier is prohibited.

## 2. Participant protection

- Participation is voluntary and informed. The participant may stop at any time without a reason.
- No personal data is required. The prepared synthetic datasets are used; participants are not asked
  to upload their own files.
- Do not collect names, contact details, student data, marks, school-confidential material or health
  information. A participant code is sufficient.
- Feedback and observation notes are recorded only with permission, paraphrased by default, and
  stored outside the repository. They are not committed.
- Where a participant is a minor, a parent/guardian and the relevant school representative must
  approve, and a supervising adult must be present throughout. Follow the school's policy.
- Adult education staff follow their school's ordinary permission rules.
- A participant may request deletion of their feedback; the operator honours it and records only
  that the request was fulfilled.
- No audio or video recording is required. Screen sharing, if used, must not expose unrelated
  personal files.

## 3. Data protection

- External AI remains disabled. No dataset, prompt, response, screenshot or feedback is sent to an
  external provider.
- No additional model is downloaded. The visibly labelled dry-run model is used; no RAM gate is
  bypassed and no real model is loaded concurrently.
- Permission-cleared data only:
  - General: ten original/common-knowledge questions.
  - Education: eight original lower-secondary questions.
  - No textbook, past-paper, ZIMSEC, licensed question bank or student material.
- Data stays in the local `data/` directory, which is git-ignored.
- The local service is not published. Browser use is limited to the loopback address.
- Exports contain only the synthetic pilot data. Do not export real school records.

## 4. Backup, restore and rollback

Before a session:

1. Copy the live database with a SQLite backup (not a raw file copy while WAL is active).
2. Run `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.
3. Record path, size and SHA-256 in the observation template.

After a session, take a second verified backup. If state is uncertain, restore into an isolated
`EVAL_DATA_DIR` first and check health and counts before considering any live restore. Do not
silently overwrite the live database. Do not delete historical datasets or experiments to "clean
up".

Phase 6 baseline evidence:

- Pre-Phase-6: `data/backups/phase6/eval_lab-pre-phase6-20261212-214637.sqlite3`,
  11,362,304 bytes, SHA-256 `3e5685234c7a10264a3f721cc336506b121400e4b8c99e1a5c4b2a821f9c5d98`.
- Post-preparation: `data/backups/phase6/eval_lab-post-preparation-20261212-215649.sqlite3`,
  11,374,592 bytes, SHA-256 `4404b91a763fb368619cf12fb371ede870e1233e9b3d7728d913ee7f39a223f6`.
- Both: integrity ok, 0 foreign-key violations, schema 5.

## 5. Stop and escalation

Stop the session and preserve state if:

- the participant asks to stop or appears distressed;
- personal or confidential information is requested by the interface;
- unexpected external network activity occurs;
- data loss, corruption or a permission prompt cannot be explained safely;
- the participant is a minor without the required adult present.

Escalation order: pause the workflow, stop accepting new input, record the observable facts, take a
backup, restore into isolation if needed, and inform the participant what happened in plain
language. Do not attempt an unreviewed destructive fix.

## 6. Claims and reporting limits

- One or two participants do not establish usability, safety or model quality in general.
- A completed workflow does not justify a public production release.
- No external participation may be simulated or invented. If no participant is available, the
  pilot remains **NOT YET COMPLETED**.
- Do not describe the dry-run model's output as model performance.
- Do not describe workspace isolation as authentication or multi-user security.
- Do not claim that lexical evaluators understand meaning.

## 7. Operator checklist

- [ ] Participant criteria and approvals confirmed (guardian/school if a minor)
- [ ] Consent explained; right to stop explained
- [ ] External AI verified off
- [ ] No real model loaded; dry-run label explained
- [ ] Loopback address only; no LAN/public exposure
- [ ] Pre-session backup verified (hash, integrity, foreign keys)
- [ ] Prepared dataset and frozen version confirmed
- [ ] Observation and feedback templates ready; no personal data fields
- [ ] Stop/restore procedure understood
- [ ] Post-session backup and removal request handling planned
