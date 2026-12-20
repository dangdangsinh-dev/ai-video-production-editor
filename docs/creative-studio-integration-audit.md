# Creative Studio Integration Audit — Baseline

Date: 2026-12-20
Repository: dangdangsinh-dev/ai-video-production-editor
Working branch: creative-studio/integration-work
Base branch: main

## Scope and evidence

This is a source-level baseline from files fetched from the working branch. It is not a production-readiness certification. No application build, test suite, database migration, or live provider integration was run as part of this audit.

Verified repository facts:
- package version: 3.4.0
- stack: React, TypeScript, Electron; local-first desktop application
- license: GPL-3.0-or-later; preserve notices and comply with GPL obligations for distributed derivatives.
- package scripts include build, build:web, electron:build, and test.

## Existing capabilities observed

- `src/utils/shotVideoPrompt.ts` defines per-shot video prompt construction, reference-image ordering, character look fields, scene continuity context, and prompt linting.
- `src/services/studioAgentTaskService.ts` builds queued project workflows for script, concepts, director pass, treatment, storyboard images, and optional storyboard videos.
- The package declares Supabase, Stripe, Yjs, and Hocuspocus dependencies. Dependency presence alone does not establish a deployed backend or working collaboration service.

## Integration risks confirmed in source

### 1. Usage billing is not atomic or idempotent

In `api/usage/record.js`, a billable request:
1. reads the current team balance;
2. inserts a usage event;
3. inserts a credit-ledger row;
4. upserts the new team balance.

These are separate database requests. There is no transaction spanning the operations and no idempotency key is used in this handler. Concurrent requests can calculate from the same balance; partial failure can leave usage, ledger, and balance inconsistent; retries can charge twice.

**Required direction:** move the authoritative debit into a PostgreSQL RPC/transaction with a unique idempotency key, row-level locking or an atomic conditional update, and a single durable result returned to the API. Add reconciliation and concurrency tests before enabling it for live billing.

### 2. Electron disables web security

In `electron/main.js`, BrowserWindow uses `contextIsolation: true` and `nodeIntegration: false`, but also sets `webSecurity: false` with a comment explaining that it permits direct Replicate API calls from localhost/file protocol.

**Required direction:** remove the need for disabled web security by routing provider calls through an appropriate main-process/preload boundary or a trusted backend; then restore Electron web security and verify all provider workflows. Do not flip the flag blindly before replacing the dependent request path.

### 3. Character continuity exists as prompt support, not a verified end-to-end memory guarantee

`src/utils/shotVideoPrompt.ts` accepts ordered references and character look details and includes continuity context from adjacent shots. This is useful foundation, but it does not by itself prove persistent Character Memory, identity-lock enforcement, or preservation of the user's canonical Đinh and Ninh reference assets across storage migration.

**Required direction:** trace project schema, reference asset persistence, prompt assembly, generation adapters, and import/export before designing the unified Character Memory integration.

### 4. Agent workflow is a task builder, not proof of durable orchestration

`studioAgentTaskService.ts` constructs task and step objects with statuses and policies. Durable dispatch, retries, lease ownership, outbox/inbox delivery, reconciliation, and cross-process recovery must be verified separately.

## Ordered implementation gates

1. Preserve the upstream creative editor and its GPL notices; work only on this integration branch.
2. Inventory actual persistence schema, API routes, provider dispatch, task execution, collaboration, and project asset storage.
3. Implement atomic/idempotent usage billing through a database transaction and migration; add unit, integration, and concurrency tests.
4. Replace Electron's disabled-web-security dependency with a secure provider request boundary; add regression tests.
5. Define versioned API/event contracts and integrate durable task execution without duplicating existing creative-engine responsibilities.
6. Implement and verify Character Memory against project assets and reference-image continuity.
7. Run repository build and tests, then package and integrity-check a release artifact. Do not mark production-ready until live service configuration and operational checks pass.

## Status

- Working branch creation: succeeded.
- Source files fetched from the working branch: succeeded.
- Baseline audit recorded: this document.
- Source feature changes: not yet made.
- Build/tests: not run.
- Production readiness: not certified.
