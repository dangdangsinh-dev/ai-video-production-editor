# Creative Studio Windows test build security
The Windows installer is unsigned until a real code-signing process is approved and configured. A successful build, checksum, or malware scan is not a guarantee of safety and does not guarantee that Chrome or SmartScreen will accept a download.

The CI workflow stages a ZIP explicitly labeled DO NOT INSTALL. The independent Ubuntu job checks the inner and outer SHA-256 manifests, extracts the NSIS installer and Electron payload without executing them, refreshes the ClamAV signature database and scans the ZIP, installer and extracted files. Any scan error, detection or unreadable payload prevents the final upload. Only the final artifact named `creative-studio-windows-integration-test` is intended for integration testing; the intermediate artifact is not for installation.

The final artifact includes SHA256SUMS.txt and SECURITY-SCAN.txt. The scan records the commit, UTC time and scanner version. GitHub build provenance attestation authenticates the ZIP's build origin; it is not Windows Authenticode signing. Refer to https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations for verification with GitHub CLI.

If a browser or Windows blocks the final artifact, do not disable protection or override the warning. Investigate the exact detection and submit to the relevant vendor if appropriate. Google guidance: https://support.google.com/chrome/answer/6261569.

Free signing candidate: https://signpath.org/terms and https://signpath.org/. Eligibility, licensing and release requirements must be verified; an application and approval are required before configuring signing. No paid signing service or new credentials have been requested, purchased or configured.
