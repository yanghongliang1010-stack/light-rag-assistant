---
name: qa-core-delivery
description: Safely plan, implement, verify, deploy, or continue the QA Core real-data Web pilot in this repository. Use when work concerns QA Core scope, business data, phased tasks, Web login, RAG or structured analytics, asynchronous ingestion, observability, deployment, pilot operation, or evidence-backed resume claims.
---

# QA Core Delivery

Use this skill only for the QA Core repository containing this file. Its purpose is to preserve a small, real, evidence-backed delivery path rather than expand the project into a general Agent platform.

## Start every task

Read these files completely before changing project state:

1. `../../../PROJECT_RULES.md`
2. `../../../TASKS.md`
3. `../../../STATUS.md`

Then inspect the current Git worktree and the files directly relevant to the next task. Existing user changes are not disposable.

If the work touches real data, uploads, cloud models, logs, exports or backups, also read `../../../docs/project/DATA_INTAKE.md` and [references/real-data-safety.md](references/real-data-safety.md).

If deciding whether a phase or capability is complete, read [references/evidence-gates.md](references/evidence-gates.md).

## Select the work

- Treat `TASKS.md` as the authoritative sequence.
- Complete only the earliest incomplete task or phase unless the user explicitly selects another bounded task.
- Do not implement future-phase infrastructure merely because it may eventually be useful.
- If the next task depends on a missing business definition, data authorization, metric formula or deployment choice, document the exact missing input and continue only with safe work that does not assume the answer.
- Never reinterpret “make it production-like” as permission for public deployment, paid services, data upload, DNS changes, destructive migration, Git push or external messages.

## Preserve the product boundary

- One owner account and one store/live-operation unit are the initial scope.
- The user-facing product is a login-protected Web application with chat, data import, task status, sources and feedback.
- Exact sales, inventory, cost, commission and after-sales metrics come from structured data and deterministic calculations.
- RAG handles authorized product material, policy, FAQ and SOP content.
- Models may interpret and explain verified results; they must not invent missing business numbers.
- Queue workers are for long-running ingestion, parsing, embedding, indexing and maintenance. Ordinary chat stays synchronous unless measurement proves otherwise.
- Memory may store short-lived conversation entities or low-risk preferences. It is never the source of truth for current business facts.
- Do not add multi-Agent orchestration, multi-tenancy, business write actions, Kafka, Kubernetes or a large vector platform without a user-approved scope change backed by a concrete need.

## Handle real data

- Real data belongs only under `/Users/yanghongliang/Documents/Codex/PrivateData/qa-core/`, outside Git.
- Do not copy raw or processed real data into the repository, tests, fixtures, logs, screenshots or benchmark outputs.
- Do not send real rows, document text or user questions to a third-party model or retrieval service without explicit approval for that exact data flow.
- Keep secrets in local or deployment secret storage. Never print, persist or commit them.
- Use public synthetic fixtures for automated tests.
- Prefer removing unneeded personal fields over masking and retaining them.

## Implement one bounded step

For a change task:

1. State the phase, exact task and current assumptions.
2. Locate the existing API, service, schema, model, migration, UI and test boundaries before editing.
3. Make the smallest cohesive change that satisfies the current acceptance criteria.
4. Add or update tests for the normal path, failure path and data/permission boundary.
5. Verify in proportion to risk: static checks, tests, runtime API, browser flow, dependency failure or recovery as applicable.
6. Update documentation when an API, metric, data format, Prompt, deployment or operational behavior changes.
7. Update `STATUS.md`; check a `TASKS.md` item only when its evidence gate is actually met.

## Report truthfully

Always distinguish:

- code created;
- automated tests passed;
- local service/API verified;
- browser login and workflow verified;
- real-data controlled pilot verified.

Do not call the system deployed or landed merely because a health endpoint responds. Do not convert fixed test-set results into production accuracy, availability, concurrency or business-impact claims.

Finish with: changed files, verification performed, current evidence level, unverified boundary, and the next task in `TASKS.md`.

## Product language and user-facing wording

- In user-facing pages, answers, demos and ordinary progress updates, use concise, capability-first language: state the available data range, source, version, calculation scope and required fields only when they help the user act.
- Do not use pejorative or repetitive labels such as “假项目”, “不真实项目”, “拿来充数”, or similar wording about the project or its data.
- Do not add banners, labels or copy whose sole purpose is to diminish the project, its demonstration value or the data supplied by the owner.
- For a question outside the available fields, say what input is needed or offer the supported analysis path; do not fabricate a number, a source, a date range, an update cadence or a completed verification event.
- Keep technical contracts, audit records and internal operational metadata factually precise. Their purpose is safe operation and reproducibility, not user-facing marketing; do not delete or falsify established evidence to remove a limitation.
