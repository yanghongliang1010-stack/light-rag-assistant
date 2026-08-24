# Evidence gates

Use the smallest gate that proves the claimed outcome. A higher gate includes evidence from lower gates but does not erase their limitations.

## Gate 1: Code exists

Required evidence:

- the intended files and migrations exist;
- the diff matches the selected task;
- no unrelated or sensitive file entered the worktree.

Allowed report: implemented or added.

Not allowed: working, deployed, available, reliable.

## Gate 2: Automated checks pass

Required evidence:

- relevant unit/integration tests executed successfully;
- formatter/static checks appropriate to the changed code passed;
- test doubles and synthetic fixtures are identified.

Allowed report: verified by named automated checks.

Not allowed: real provider, real browser, real data or production behavior unless separately tested.

## Gate 3: Local runtime/API works

Required evidence:

- dependencies and service actually started;
- health and the changed API were called through TCP;
- database state or output was inspected;
- a realistic failure path was exercised when relevant.

Allowed report: locally runtime-verified with the stated configuration.

Not allowed: browser UX or remote deployment unless verified.

## Gate 4: Browser workflow works

Required evidence:

- a fresh browser session reached the intended environment;
- login, authorization and logout were tested;
- the complete user flow was exercised without developer-only shortcuts;
- visible error and loading states were checked.

Allowed report: Web workflow verified in the named environment.

Not allowed: long-term pilot or business correctness from one walkthrough.

## Gate 5: Controlled pilot works

Required evidence:

- authorized real data was repeatedly imported;
- core numbers were sampled against the source of truth;
- usage, feedback, defects and releases were recorded;
- alerts, backup/restore and planned failure drills were exercised;
- pilot duration and sample counts are stated.

Allowed report: controlled pilot or small internal deployment, with scope and period.

Not allowed: unmeasured production scale, SLA, generalized accuracy or business impact.

## Phase completion check

Before checking a task in `TASKS.md`:

1. Identify its acceptance statement.
2. Identify the required gate.
3. Run the evidence-producing check now; do not rely only on old notes.
4. Record commands/results and limitations in `STATUS.md` or the phase evidence file.
5. Leave the task incomplete if a required browser, external service or real-data check was not performed.
