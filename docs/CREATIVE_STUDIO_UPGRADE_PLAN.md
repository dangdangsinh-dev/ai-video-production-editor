# Creative Studio — Stability-first upgrade preparation

Status: preparation only; no implementation or release claimed.

## 0. Baseline
- Identify the exact installed working build and commit; do not assume main matches it.
- Record package scripts, supported OS, FFmpeg capabilities, project schema and export settings.
- Preserve a working installer and copy representative projects before migration.
- Run existing tests and build before changing behavior; record failures separately.
- Work on isolated branches; no merge or version bump until acceptance gates pass.

## 1. Modern AI Dark
Approved direction: Vietnamese UI, dark navy #0B0F1A, panels #111827, borders #202C3E, emerald #10B981, cyan #22D3EE. Use shared semantic tokens, accessible contrast, compact controls and collapsible/resizable panels. Keep existing actions and keyboard shortcuts. Inspect index.css, workspace CSS and playback layout before editing. Fix dialogue wrapping (min-width:0, overflow-wrap:anywhere where appropriate, textarea wrapping and vertical scrolling). Test long Vietnamese text, unbroken strings, 100/125/150% display scaling, narrow windows and unobscured bottom controls. Avoid unnecessary animation and dependencies.

## 2. Smart Audio Mixing
Inspect electron/sound/mixdown.js, mixdown.test.js, export-mixdown-hook.test.js, ffmpeg-handler.js and sound workspace. Preserve existing mixing path when disabled. Separate dialogue/voice from music; never duck the combined output. Prefer local FFmpeg sidechain processing or speech-aware envelope where supported. For mixed source audio, distinguish limitations of energy detection from speech detection. Proposed defaults: music gain during speech 25% of normal gain (~-12 dB), attack 300 ms, release 800 ms, short-pause hold 400 ms. These are tuning candidates, not verified defaults. Provide auto/manual/off, preview, adjustable gain and timing. Ensure preview/export parity; avoid clipping, pumping, abrupt transitions, silence artifacts. Test speech, silence, short pauses, music-only, missing tracks, ambient noise, multiple speakers, timeline offsets, and export duration/sync. No paid API required for core ducking.

## 3. AI Gateway and Video Learning
Inventory existing providers and interfaces before adding adapters. Preserve video-reference analysis and character continuity. Use capability-based adapters, explicit local/remote selection, timeouts, cancellation, retry limits, redacted logs and secure credentials. Open WebUI, ComfyUI, Flow and Muse are optional integrations subject to verified APIs and permissions; do not claim unsupported automation. No external upload without clear user control. Keep core editing/export offline.

## 4. Release gates
- Existing project opens without destructive migration; backup and rollback tested.
- Import and concatenate the previously successful seven-clip workflow; verify output playback, duration, audio/video sync and 9:16 export.
- Dialogue wrapping and layout checks pass; all existing controls remain accessible.
- Ducking tests include disabled-path regression and actual rendered audio measurements.
- Existing unit/integration tests pass or documented baseline failures are resolved.
- Build installer/ZIP from exact tested commit; record CI run, checksum, artifact URL and installation smoke test.
- No version bump or release claim until source, tests, build and downloadable artifact evidence exist.

## Execution order
Baseline verification → isolated UI fixes/tokens → audio prototype and tests → provider interface inventory → incremental integration → regression and release candidate. Keep changes small and independently reversible.
