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

## Billing integration progress — 2026-12-20

The following source changes are present on `creative-studio/integration-work`:

- `src/App.tsx` sends the usage entry's existing `id` as `entry.idempotencyKey`; transient network, HTTP 429, and HTTP 5xx failures are retried up to three attempts with the exact same request body and key.
- `api/usage/record.js` no longer rejects a real charge using a potentially stale preflight balance snapshot. The database RPC is responsible for resolving an existing idempotency key and performing the authoritative balance check and debit.
- `supabase/migrations/202612200001_atomic_usage_charges.sql` stores both completed and blocked idempotency outcomes. A blocked request is replayed as blocked instead of being re-evaluated under a changed payload.
- The base schema in `docs/supabase-schema.sql` was inspected: `usage_events` contains `team_id`, `type`, `quantity`, and nullable `project_id`; the migration's event insert matches the required columns. The billing schema defines the `credit_ledger` columns used by the RPC.
- `.github/workflows/creative-studio-ci.yml` adds automated unit-test, application-build, icon, and strict public-release checks on pushes and pull requests.

### Verification boundary

The updated files were fetched back from the target branch and their current blob SHAs verified. No GitHub Actions run or check result was available at the time of this update. The migration has not been applied to a Supabase database, and no PostgreSQL concurrency/idempotency integration test has been executed.

The idempotency key currently originates from the usage-entry ID created by `recordUsage`. It is stable across retries of that same HTTP submission. It is not yet proven to be a durable task/job identifier across a provider-level retry that creates a second usage entry; that call-site behavior still needs tracing and, where possible, correlation with provider task IDs.

## Electron renderer trust boundary — 2026-12-20

Implemented on the integration branch:

- Added `electron/ipc-security.js` with a strict allowlist for the top-level `studio.html` document: loopback development origins on ports 5173/5174, or the exact packaged `dist/studio.html` file.
- Wrapped renderer-to-main `ipcMain.handle` and `ipcMain.on` registration so IPC calls/events from untrusted origins and child frames are rejected. This applies to handlers registered by feature modules through the shared `ipcMain` instance.
- Restricted top-level navigation to the trusted Studio document. New windows are denied; HTTPS destinations are opened in the system browser.
- Added `electron/ipc-security.test.js` covering development URL allowlisting, packaged entry path matching, and top-level frame checks.

### Remaining security boundary

- `webSecurity: false` remains enabled for the primary renderer because Replicate and FAL still use direct renderer-origin provider requests in the current architecture. It has not been disabled blindly; those provider paths must be moved to a secure main-process or backend bridge first.
- The hidden PDF export window also retains its current web security setting pending review of the generated HTML's local and remote asset loading.
- IPC sender validation is not a substitute for payload/path authorization. Project filesystem handlers still need approved-root tracking, traversal/symlink protection, and input validation. The preload bridge also exposes powerful filesystem and agent capabilities that require a separate capability-by-capability audit.
- Unit tests and build are pending GitHub Actions results; no local execution is claimed.

## Project persistence and filesystem boundary — 2026-12-20

Implemented on `creative-studio/integration-work`:

- Added `electron/project-root-registry.js` to persist canonical project folders explicitly selected by the user in Electron app data. Stale/inaccessible entries are ignored on startup.
- The folder picker and project-file picker approve the selected project directory; project operations require an approved canonical root. This approval survives app restarts.
- Added `electron/project-path-security.js` with relative-path validation, traversal rejection, absolute-path rejection, and symlink checks for project file operations. Added a synchronous equivalent for media/render source resolution.
- Guarded project probe/init/save/load/stat/read/write/delete/open-folder and video export paths. Asset writes and reads are resolved beneath the approved project root.
- Project load now validates media and reference paths before creating local file URLs; invalid/out-of-root paths produce empty local URLs instead of exposing arbitrary file locations.
- Storyboard PDF export now uses an approved project's exports folder and sanitizes the suggested output filename.
- FFmpeg render source resolution rejects parent traversal, absolute paths outside the project, malformed file URLs, and symlinked media.
- Added node tests for traversal, absolute paths, symlink rejection, persistent folder approval, absolute file read boundaries, and render source isolation.

### Migration and remaining validation

- Existing project data is not deleted or rewritten by this change. Because approved folders are now stored by the Electron main process, a project folder created before this change may need to be selected once after upgrading so the application can add it to the approved-folder registry; after approval, it persists across restarts.
- The renderer's generic `project:prepareVideoForEditing` path and other feature-specific filesystem IPC handlers still require a separate capability audit. This change does not certify every Electron filesystem surface as safe.
- Symlink checks are performed immediately before path operations; they reduce path escape risk but are not a complete defence against a hostile process racing filesystem mutations. A descriptor-relative, no-follow implementation would be needed for stronger race resistance across all supported operating systems.
- GitHub Actions for the latest branch head must complete before claiming unit-test or build success. No local test/build execution is claimed here.

### Follow-up hardening — CI fixture and corrupt local approval state (2026-12-20)

- The GitHub Actions run at commit `053bc4c` completed with 1 failing test out of 1,330: the encoded H.264 burst fixture produced 124 decoded frames instead of the intended 120 because concatenated fixture segments retained timestamp gaps/rounding.
- The fixture now resets the concatenated video timestamps to a continuous 24 fps sequence before encoding. This is a test-fixture determinism change; it does not change production cut-detection behavior.
- The project-root approval registry now fails closed when its JSON is malformed: startup continues with no trusted roots, and the user must approve folders again. A regression test covers this case.
- The follow-up commits are on `creative-studio/integration-work`; CI for the new head must complete before these changes are considered validated.
- Remaining IPC audit item: `project:prepareVideoForEditing` still accepts a renderer-supplied absolute source path. It must be reconciled with the media-import UX before adding an approval gate, so valid external media imports are not broken. Likewise, legacy `file:` poster URLs need a project-root-aware conversion rather than being passed through unchanged.

### Additional IPC boundary findings — pending capability design (2026-12-20)

- Project load now converts legacy `storyBible.posterUrl` values with the `file:` scheme through a project-root-relative path check. HTTP(S) and data URLs remain supported; malformed, missing, or out-of-project local poster paths resolve to an empty URL.
- The media browser's `media:listDir` handler accepts an arbitrary renderer-supplied directory and returns file URLs. It is read-only, but it exposes a broad local filesystem browsing capability; the UX needs a user-selected directory capability before tightening it.
- FX bake handlers accept `folderPath` directly and create/write under `renders/fx`; they need to be bound to the approved project root. The source resolver is already injected from the FFmpeg path resolver, but the output root is not yet validated here.
- Playback `prepareMedia` accepts a renderer-supplied source path for proxy creation. The separate `project:prepareVideoForEditing` handler has the same unresolved import-path trust issue. These require coordinated changes with media import so user-selected external media remains usable while arbitrary renderer paths are rejected.
- No changes have yet been made to those three IPC areas. The current IPC sender-origin guard does not replace per-operation filesystem authorization.

### IPC filesystem boundary — approved media roots and FX output (2026-12-20)

- Media directory browsing is now confined to canonical paths beneath the user's home directory or a project directory explicitly approved through the native project picker. Directory symlinks are excluded from listings, and paths resolving outside those roots are rejected.
- FX bake output now requires the approved-project-path resolver and writes only beneath the project's `renders/fx` directory. The Electron main process injects the resolver; a regression test covers rejected roots.
- The real H.264 burst fixture now requests FFmpeg passthrough frame timing to avoid implicit output-rate duplication. The expected 120-frame assertion remains strict.
- Playback proxy preparation and the project editing proxy IPC now resolve renderer-supplied source paths through `requireApprovedMediaFile`, which accepts files only beneath explicitly approved project or media roots. The media browser exposes a native folder-selection flow for adding external media roots; those roots are kept separate from writable project roots.
- The media browser's approved scope includes the home directory plus explicitly approved project and media roots. External volumes must be selected by the user before their files are eligible for proxy preparation.
- These changes are committed but not yet CI-validated.

### Character reference persistence and continuity — source audit (2026-12-20)

- Existing project persistence in `src/services/projectService.ts` stores character references and their image versions, multi-angle images, outfit records, clothing references, garment-piece images/references, avatars, storyboard frames, shot context-reference images, moodboards and Story Bible data as project-relative assets.
- Project loading reconstructs these references from the project folder. This provides a meaningful local-first asset foundation for Đinh/Ninh identity continuity; it is not merely a prompt-only feature.
- `src/services/geminiEmbeddingService.ts` performs on-demand multimodal candidate embedding and ranking for each shot, using the current Story Bible, character references, moodboard/research and previous shots. The inspected path computes query and candidate embeddings per request; no durable project-scoped embedding index or explicit character identity profile store was found in this service.
- Visual continuity review already includes identity, wardrobe, props, location, lighting, screen direction, eyeline and staging categories, but review quality depends on correct references being attached to the active project and shot.
- Next implementation should be a project-scoped Character Memory contract layered over the existing reference/outfit asset model, with stable character IDs, selected canonical identity references, wardrobe defaults, per-project isolation and explicit continuity constraints. It should not create a second asset store or duplicate project persistence.
- No Character Memory code change is claimed in this audit entry; this is a source-based gap assessment to guide the next implementation and regression tests.

### Stripe webhook reliability and credit grant transaction (2026-12-20)

- Source audit found the previous webhook inserted its event receipt before running business logic. A handler failure could therefore be acknowledged as a duplicate on Stripe retry, leaving billing state incomplete.
- The previous credit path read the current balance and upserted a computed value, allowing concurrent credit grants to overwrite one another; database write errors were not consistently propagated.
- Added migration `supabase/migrations/202612200002_stripe_webhook_idempotency.sql`:
  - claim/complete/fail event RPCs with a processing lease and retryable failed state;
  - a unique Stripe credit-grant receipt table keyed by event ID;
  - one database transaction to record a credit grant, increment the team balance and append the credit ledger entry;
  - service-role-only function execution.
- Updated the webhook to claim before processing, mark complete only after successful work, mark failures retryable, and use the atomic grant RPC. Duplicate/replayed credit grants must match the original team, amount and reason.
- Credit-pack purchases now wait for a paid Checkout state (including the delayed-payment success event) and initialize a wallet without overwriting an existing subscription plan.
- The migration is not applied to any live Supabase project. Existing `billing_events` rows from the older implementation are treated as processed for backward compatibility; any historical event that failed after being prematurely recorded needs a separate reconciliation review.
- A dedicated API TypeScript check has been added to CI because the normal application build typechecks `src` but does not include the Stripe webhook under `api/`.


### FFmpeg cache and FX bake lifecycle hardening (2026-12-20)

- Playback render-cache sessions are limited to two concurrent encoders, frame payloads are capped at 20 MiB, and the Electron main process requests cleanup on application shutdown. The current unit tests cover payload-size validation and the lifecycle API, but do not yet simulate an active child process during shutdown.
- Playback proxy preparation and the project editing proxy IPC now resolve source files through the approved project/media-root capability. Arbitrary renderer-supplied absolute paths are rejected unless the containing folder was explicitly approved.
- FX bake sessions are limited to two concurrent encoders. Input frame dimensions are capped at 7680×4320, frame rate is validated to 1–120 fps, and failed FFmpeg completion removes the partial output.
- The Electron main process now calls FX bake disposal during will-quit; active FFmpeg children receive SIGTERM and their partial output is removed after process exit.
- FX bake tests cover frame-size and frame-rate rejection and verify that a shutdown cleanup function is exposed. They do not yet exercise a real active-child shutdown race or forced termination fallback.
- Remaining reliability work: add injectable child-process tests for close/error/backpressure/quit races; decide whether shutdown needs a bounded SIGKILL escalation; and verify that an interrupted bake cannot leave a file that appears complete in the project UI.
- CI for commit 506ef1b41b51a6a7d69d6ac0ebb713e71c1c9871 passed unit tests, API typecheck, icon registry, public artifact check and the web/Electron build. The newer FX bake lifecycle commits are awaiting their own CI result; this section is an implementation record, not a release certification.

### Character Memory persistence follow-up (2026-12-20)

- Project save/load now shares pure Character Sheet persistence helpers for version-list normalization, selected-version indexing, and current-sheet URL resolution.
- Saving includes the current sheet in the persisted version history when it is not already present and maps the selected sheet to its corresponding stored asset path.
- Loading prefers the explicitly stored selected sheet, then the newest stored version, then a legacy URL. Legacy version arrays are also used as the fallback version history when newer path-based fields are absent.
- Added focused unit tests for current-sheet inclusion, duplicate avoidance, selection-index preservation, empty histories, and load fallback precedence.
- These tests cover the pure persistence rules only. They do not yet prove an Electron save-close-reopen round trip, asset-byte integrity, or successful provider upload of local file URLs. Those remain integration-test requirements.

### FX bake atomic publication follow-up (2026-12-20)

- Video bake output is now written to a unique hidden partial file in the approved project FX render directory.
- A completed FFmpeg process is published by renaming the partial file to the final output path. A failed or cancelled bake removes only its partial output, preserving any previously completed render with the same name.
- Added an FFmpeg-backed regression assertion that an existing completed output remains available during the new bake and is replaced only after successful completion; the test also checks that the partial file is removed after publish.
- CI for this change is pending. The test does not yet exercise process termination races or forced shutdown cleanup with an injected child-process fake.

### Playback render-cache key isolation follow-up (2026-12-20)

- Render-cache temporary output names now include a monotonically increasing session identifier, preventing same-millisecond starts from sharing a partial-file path.
- A second active render for the same cache key is rejected, avoiding competing writers publishing to the same final MP4.
- Added a regression test that starts a cache render, verifies a duplicate active key is rejected, and cancels the original session.
- The test uses the repository's FFmpeg binary when available. CI for this follow-up is pending.

### Playback render-cache finalization lock follow-up (2026-12-20)

- A cache key remains reserved until its FFmpeg process has fully exited and the finalization/cancellation path completes. This closes a window where a second render could start for the same key while the first encoder was still publishing.
- Cache frame writes are rejected once a session enters its ending state, and duplicate end requests are rejected.
- Added an injectable encoder process boundary and a fake-process regression test covering key reservation during shutdown, blocked frame writes, and reuse only after process exit.
- CI for this follow-up is pending.

### FX bake output-name finalization lock follow-up (2026-12-20)

- FX bake now reserves a normalized project-folder/output-name key while a begin request is preparing its encoder and keeps the key locked until encoder exit and finalization complete.
- A second bake targeting the same output name is rejected, including while the first encoder is shutting down; frame writes and duplicate end requests are rejected once finalization begins.
- Added an injectable process boundary and fake-process regression coverage for duplicate output rejection, lock retention during cancellation, and safe reuse after process exit.
- CI for this follow-up is pending.

### Playback cache input and clear-operation guards (2026-12-20)

- Cache session creation now rejects non-finite or out-of-range frame rates instead of silently coercing invalid values.
- Cache clear rejects requests that would remove an active render's key, and full cache clear is blocked while any render session is active. This prevents a just-cleared cache entry from being republished by an encoder that was already running.
- Regression coverage added for invalid frame rate and targeted clear while a render is active.
- CI for this follow-up is pending.


### Playback cache IPC payload-shape hardening (2026-12-20)

- Cache session creation now requires a primitive string cache key; coercible objects are rejected rather than being accepted through implicit string conversion.
- Cache-clear requests now distinguish an omitted key list (clear all, subject to active-session protection) from malformed non-array payloads, which are rejected instead of accidentally broadening into a full-cache clear.
- Every supplied key must be a primitive string matching the cache-key allowlist.
- Added regression tests for coercible object keys, scalar/object clear payloads, and non-string members in key arrays.
- CI for this follow-up is pending.


### Playback cache null-payload fail-closed correction (2026-12-20)

- Explicit `keys: null` is now rejected as a malformed cache-clear payload.
- Only an omitted `keys` field requests a full cache clear; explicit non-array values cannot broaden a request into that operation.
- Added a regression assertion for the null case.
