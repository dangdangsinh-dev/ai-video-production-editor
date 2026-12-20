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

test('Drive detects exact modification time differences and unknown baselines', () => {
  const baseline = { remoteModifiedAt: '2026-12-20T12:00:00Z' };
  for (const modifiedAt of ['2026-12-20T12:00:01Z', '2026-12-20T11:59:59Z', 'bad-date']) {
    assert.equal(hasIncomingCloudManifest('google-drive', baseline, { modifiedAt }), true);
  }
  assert.equal(hasIncomingCloudManifest('google-drive', {}, { modifiedAt: baseline.remoteModifiedAt }), true);
  assert.equal(hasIncomingCloudManifest('google-drive', baseline, { modifiedAt: baseline.remoteModifiedAt }), false);
});
