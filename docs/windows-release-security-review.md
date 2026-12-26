# Windows release security review — 2026-12-26

**Release blocked.** Chrome's warning and the ClamAV alert are separate findings; their relationship is unverified. Do not bypass either protection.

## Reproduced evidence

- [Build and scan](https://github.com/dangdangsinh-dev/ai-video-production-editor/actions/runs/51849773925): Windows build and tests passed; the release gate failed. ClamAV 1.5.5 / database 28221 flagged Win.Packed.Mikey-9859688-0 and reported a scan size limit on app.asar.
- [Upstream comparison](https://github.com/dangdangsinh-dev/ai-video-production-editor/actions/runs/51900630700): official Electron v42.11.18 Windows x64 archive digest verified against release metadata. Both upstream electron.exe and the packaged executable triggered the same signature. Most PE sections matched; .reloc and .rsrc differed.
- [Expanded ASAR inspection](https://github.com/dangdangsinh-dev/ai-video-production-editor/actions/runs/51900829356): 12,526 nonempty extracted and unpacked files scanned, zero detections in that scope.

These results suggest a possible false positive, not proof of overall safety or resolution of Chrome's warning.

## Draft report for ClamAV/Talos (not submitted)

Subject: Possible false positive: Win.Packed.Mikey-9859688-0 on official Electron v42.11.18 Windows x64 executable

Sample source: https://github.com/electron/electron/releases/download/v42.11.18/electron-v42.11.18-win32-x64.zip

Official archive SHA-256: 95db2e9cdbe61d292f28ba42e863518b605115a79e6aebb3c21d5a99b28f35ba

Scanner: ClamAV 1.5.5, database 28221, December 25, 2026.

The verified, unmodified upstream electron.exe produces the above detection independently of the downstream application's installer. Please review the original executable and advise whether the signature is a false positive. We are retaining our release block pending verification.

Submission portal: https://www.clamav.net/reports/fp
FAQ: https://docs.clamav.net/faq/faq-malware-fp-reports.html

Use only the original public upstream sample for this report, not downstream application data, credentials, or user projects. Vendor submission requires the sample and contact information; no submission or vendor acknowledgement has occurred.

## Release criteria
- [ ] Obtain vendor review and check upstream response.
- [ ] Rebuild and scan the complete installer plus expanded contents with updated definitions; retain fail-closed gate.
- [ ] Assess free trusted code signing and provenance; no paid services without owner approval.
- [ ] Verify on a clean Windows environment and recheck Chrome download behavior.
- [ ] Distribute only verified artifact and publish SHA-256.

This record is diagnostic only; it changes no application code or security controls. GitHub Issues is disabled in this repository; the record is kept on the diagnostics branch instead.
