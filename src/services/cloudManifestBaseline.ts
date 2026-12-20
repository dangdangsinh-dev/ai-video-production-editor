type ManifestIdentity = { remoteRev?: string; remoteModifiedAt?: string };
type Observation = { rev?: string; modifiedAt?: string };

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
  // Drive currently supplies modification times, not an atomic write token.
  const localTime = Date.parse(baseline.remoteModifiedAt ?? '');
  const remoteTime = Date.parse(observation.modifiedAt ?? '');
  return !Number.isFinite(localTime) || !Number.isFinite(remoteTime) || localTime !== remoteTime;
}
