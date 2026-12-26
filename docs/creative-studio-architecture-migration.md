# Creative Studio: architecture migration, increment 1

Base: vietnamese-localization / 401f25580a7a8a121861aeace76c3fbe587f8a81. Product version unchanged (3.4.0). This is an integration increment, not a public release.

## What changes in production
- Gemini selected media requests (Veo, Imagen, Nano, Gemini reference images) inspect the account's model catalog and supported method before generation. A catalog failure is unknown and permits one explicit generation attempt. Catalog membership is not proof of available quota. No implicit paid provider/model switch, no repeat submission of billable media calls, and no removal of character references as an automatic fallback.
- Motion prompt preparation uses the existing quota-aware Flash text route; Replicate remains an explicit existing user configuration.
- Filming exposes an MP4/WebM import and a copy-prompt action for the focused shot in the main toolbar. The selected clip uses the same shot state, saves through the project asset layer, and becomes available to the existing review/rough-cut workflow. Video metadata is validated before selection. MP4/WebM up to 250 MiB; unsupported codecs are rejected. There is no direct Google Flow API integration.
- Selected and previous video takes save as project-relative media files. Their paths participate in orphan-cleanup protection. Older projects restore their persisted selected video even when no take manifest exists.
- Sequential filming counts only actual successful calls and stops on failure. Veo receives native vertical output for portrait storyboard shots. Rough cut reads actual media durations rather than assuming five seconds.

## Acceptance checks
1. Run npm test, API/icon/repository checks, and npm run build on the exact commit.
2. On Windows, open a COPY of the Đinh & Ninh project. With no usable video API, select a storyboard shot, copy its prompt, import an existing valid MP4/WebM. Confirm the selected clip plays.
3. Save, close and reopen the project: selected clip and prior takes must play; verify actual file paths in the project folder. Reject empty, wrong-format and corrupt files without overwriting existing takes.
4. Trigger an unavailable model or zero quota, confirm a useful error and no repeated generation call. Test a valid model only with the account holder's approval; catalog membership alone is not proof of success.
5. Assemble available clips in Review and confirm timeline duration matches the files. Export a vertical film using existing editor workflow and inspect final output.

## Still open
Unified provider capability panel across all vendor adapters, explicit cost confirmation and model refresh, full localization, character memory/migration, direct external-service integrations where supported, update system, robust real-device and end-to-end video export testing. Do not claim completion until the exact CI run, Windows installer and a real project workflow have passed.
