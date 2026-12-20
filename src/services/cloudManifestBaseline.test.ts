import { test } from 'node:test';
import assert from 'node:assert/strict';
import { hasIncomingCloudManifest } from './cloudManifestBaseline.ts';

test('Dropbox detects a changed revision even within the same timestamp', () => {
  const baseline = { remoteRev: 'r1', remoteModifiedAt: '2026-12-20T12:00:00Z' };
  const remote = { rev: 'r2', modifiedAt: baseline.remoteModifiedAt };
  assert.equal(hasIncomingCloudManifest('dropbox', baseline, remote), true);
  assert.equal(baseline.remoteRev, 'r1');
  assert.equal(hasIncomingCloudManifest('dropbox', baseline, remote), true);
  assert.equal(hasIncomingCloudManifest('dropbox', baseline, { rev: 'r1' }), false);
});

test('first contact with an existing Dropbox project is considered incoming', () => {
  assert.equal(hasIncomingCloudManifest('dropbox', {}, { rev: 'r1' }), true);
  assert.equal(hasIncomingCloudManifest('dropbox', { remoteRev: 'r1' }, {}), true);
});

test('Drive compares exact versions, including when timestamps match', () => {
  const baseline = { remoteDriveVersion: '42', remoteModifiedAt: '2026-12-20T12:00:00Z' };
  const modifiedAt = baseline.remoteModifiedAt;
  assert.equal(hasIncomingCloudManifest('google-drive', baseline, { driveVersion: '43', modifiedAt }), true);
  assert.equal(hasIncomingCloudManifest('google-drive', baseline, { driveVersion: '42', modifiedAt }), false);
  assert.equal(hasIncomingCloudManifest('google-drive', baseline, { modifiedAt }), true);
  assert.equal(hasIncomingCloudManifest('google-drive', { remoteModifiedAt: modifiedAt }, { driveVersion: '42', modifiedAt }), true);
});
