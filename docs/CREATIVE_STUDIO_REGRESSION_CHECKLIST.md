# Regression acceptance checklist
Status: NOT RUN. Record exact commit, OS, Node version, FFmpeg version, date, tester, and evidence for each case.
 
## Baseline
- [ ] Identify installed working version separately from package.json (currently observed 3.4.0).
- [ ] Back up installer, project and media. Use a copy for tests.
- [ ] On clean checkout with supported Node and lockfile, run npm ci, npm test, npm run build. Record exit codes and logs.
- [ ] Windows packaging: npm run electron:build; install on test machine and record artifact SHA256.
 
## Manual regression
- [ ] Open existing project; verify media links, timeline, character references and prompts.
- [ ] Import seven clips, concatenate, export; compare duration, order, resolution, audio sync and playback with baseline.
- [ ] Save, close, reopen; verify no data loss.
- [ ] Test long Vietnamese dialogue, unbroken strings, narrow window and 100/125/150% display scale. No horizontal overflow or hidden buttons.
- [ ] Toggle new theme and restore original theme; confirm keyboard shortcuts and all controls.
- [ ] Verify offline editing and export with network disconnected.
 
## Audio acceptance
- [ ] Disabled ducking produces identical PCM to baseline for same settings.
- [ ] Music-only, dialogue-only, silence, overlapping dialogue, short pauses, muted/solo tracks and missing media.
- [ ] Verify music attenuation and recovery with measured samples; no clipping or sync drift.
- [ ] Compare live 128-frame rendering and offline 4096-frame bounce; test seek, reset, range export and track ordering.
- [ ] Account for insert and bus latency; never attenuate dialogue or master instead of music.
 
## Release gate
No merge, version bump or release until failures are resolved, artifacts verified and rollback demonstrated. Record actual results; unchecked items are not passes.
