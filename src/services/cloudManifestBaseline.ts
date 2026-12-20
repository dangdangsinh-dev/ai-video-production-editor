type ManifestIdentity = { remoteRev?: string; remoteDriveVersion?: string; remoteModifiedAt?: string };
type Observation = { rev?: string; driveVersion?: string; modifiedAt?: string };

/**
 * An observation is not a successful sync. Never promote remote metadata
 * to the local baseline until the corresponding content has been transferred.
 */
export function hasIncomingCloudManifest(
  provider: 'dropbox' | 'google-drive',
  baseline: ManifestIdentity,
  observation: Observation,
): boolean {
  if (provider === 'dropbox') {
    // Includes first contact with an existing manifest, and older timestamps.
    return !baseline.remoteRev || !observation.rev || baseline.remoteRev !== observation.rev;
  }
  // Older timestamp-only baselines require a pull before they can be used.
  return !baseline.remoteDriveVersion || !observation.driveVersion ||
    baseline.remoteDriveVersion !== observation.driveVersion;
}
