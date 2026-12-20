import { test } from 'node:test';
import assert from 'node:assert/strict';
import { publishCloudProject } from './cloudProjectUpload.ts';

type Options = Parameters<typeof publishCloudProject<{ rev: number }>>[0];
const fixture = (overrides: Partial<Options> = {}) => {
  const raw = '{"title":"Original"}';
  const events: string[] = [];
  let local = raw;
  const options: Options = {
    sync: { rev: 0 },
    readManifest: async () => local,
    collectAssetPaths: () => ['media/a', 'media/b'],
    statAsset: async path => { events.push('stat:' + path); return { exists: true, isFile: true, size: 2, mtimeMs: 1, ctimeMs: 1 }; },
    readAsset: async () => new Uint8Array([1, 2]),
    uploadAsset: async (path, _data, sync) => { events.push('asset:' + path.split('/').slice(-2).join('/')); return { rev: sync.rev + 1 }; },
    uploadManifest: async (_raw, sync) => { events.push('publish'); return { sync: { rev: sync.rev + 1 } }; },
    mergeSync: (raw, sync) => JSON.stringify({ ...JSON.parse(raw), sync }),
    saveManifest: async (project, expected) => {
      events.push('save');
      assert.equal(expected, raw);
      if (local !== expected) throw new Error('Local project changed');
      local = JSON.stringify(project);
      return { ok: true };
    },
    ...overrides,
  };
  return { options, events, raw, getLocal: () => local, edit: (value: string) => { local = value; } };
};

test('uploads assets before the manifest and saves metadata with the original precondition', async () => {
  const f = fixture();
  const result = await publishCloudProject(f.options);
  assert.deepEqual(f.events, ['stat:media/a', 'stat:media/b', 'stat:media/a', 'stat:media/a', 'asset:media/a', 'stat:media/b', 'stat:media/b', 'asset:media/b', 'stat:media/a', 'stat:media/b', 'publish', 'save']);
  assert.deepEqual(result, { sync: { rev: 3 }, assetCount: 2, reusedAssetSnapshot: false });
  assert.deepEqual(JSON.parse(f.getLocal()), { title: 'Original', sync: { rev: 3 } });
});

test('rejects invalid manifest or missing assets before remote publication', async () => {
  const bad = fixture({ readManifest: async () => '[]' });
  await assert.rejects(publishCloudProject(bad.options), /must be a JSON object/);
  assert.deepEqual(bad.events, []);
  const missing = fixture({ statAsset: async path => ({ exists: path === 'media/a', isFile: true, size: 2, mtimeMs: 1, ctimeMs: 1 }) });
  await assert.rejects(publishCloudProject(missing.options), /missing or unavailable/);
  assert.deepEqual(missing.events, []);
});

test('a failed asset upload never publishes the manifest or saves metadata', async () => {
  const f = fixture({ uploadAsset: async () => { throw new Error('network error'); } });
  await assert.rejects(publishCloudProject(f.options), /network error/);
  assert.ok(!f.events.includes('publish'));
  assert.ok(!f.events.includes('save'));
});

test('a local edit during asset upload stops remote manifest publication', async () => {
  const f = fixture();
  f.options.uploadAsset = async (_path, _data, sync) => { f.edit('{"title":"New edit"}'); return sync; };
  await assert.rejects(publishCloudProject(f.options), /remote manifest was not published/);
  assert.ok(!f.events.includes('publish'));
  assert.ok(!f.events.includes('save'));
  assert.equal(f.getLocal(), '{"title":"New edit"}');
});

test('a local edit during remote publication cannot be overwritten by sync metadata', async () => {
  const f = fixture();
  f.options.uploadManifest = async (_raw, sync) => { f.edit('{"title":"New edit"}'); return { sync }; };
  await assert.rejects(publishCloudProject(f.options), /Cloud manifest was published, but local sync metadata was not saved/);
  assert.equal(f.getLocal(), '{"title":"New edit"}');
});

test('an unconfirmed local metadata transaction is not reported as full success', async () => {
  const f = fixture({ saveManifest: async () => ({ ok: false }) });
  await assert.rejects(publishCloudProject(f.options), /Cloud manifest was published, but local sync metadata was not saved/);
  assert.equal(f.getLocal(), f.raw);
});

test('asset changed after its upload stops manifest publication', async () => {
  const f = fixture();
  let changed = false;
  f.options.statAsset = async path => ({ exists: true, isFile: true, size: 2, mtimeMs: 1, ctimeMs: changed && path === 'media/a' ? 2 : 1 });
  f.options.uploadAsset = async (path, _data, sync) => { if (path.endsWith('/media/a')) changed = true; return sync; };
  await assert.rejects(publishCloudProject(f.options), /asset changed during upload/);
  assert.ok(!f.events.includes('publish'));
});

test('asset snapshots are forwarded to the atomic metadata save', async () => {
  const f = fixture();
  let verified = false;
  f.options.saveManifest = async (_project, expected, stats) => {
    assert.equal(expected, f.raw);
    assert.deepEqual(stats, ['media/a', 'media/b'].map(relativePath => ({ relativePath, size: 2, mtimeMs: 1, ctimeMs: 1 })));
    verified = true;
    return { ok: true };
  };
  await publishCloudProject(f.options);
  assert.ok(verified);
});

test('asset data size mismatch stops upload before publication', async () => {
  const f = fixture({ readAsset: async () => new Uint8Array(1) });
  await assert.rejects(publishCloudProject(f.options), /asset changed during upload/);
  assert.ok(!f.events.includes('asset:media/a'));
  assert.ok(!f.events.includes('publish'));
});

test('a legacy snapshot without a digest index is restaged', async () => {
  const f = fixture({ readPreviousManifest: async () => JSON.stringify({
    cloudAssetSnapshot: { version: 1, generation: '12345678-1234-4123-8123-123456789abc' },
  }) });
  const result = await publishCloudProject(f.options);
  assert.equal(result.reusedAssetSnapshot, false);
  assert.ok(f.events.includes('asset:media/a'));
});

test('unverified previous manifest blocks publication before asset upload', async () => {
  const f = fixture({ readPreviousManifest: async () => { throw new Error('Remote baseline mismatch'); } });
  await assert.rejects(publishCloudProject(f.options), /baseline mismatch/);
  assert.ok(!f.events.includes('asset:media/a'));
  assert.ok(!f.events.includes('publish'));
});

test('native hash reuses an unchanged snapshot without reading asset bytes into the renderer', async () => {
  const { digestCloudAsset, withCloudAssetGeneration } = await import('./cloudAssetSnapshot.ts');
  const generation = '12345678-1234-4123-8123-123456789abc';
  const digests = await Promise.all(['media/a', 'media/b'].map(path => digestCloudAsset(path, new Uint8Array([1, 2]))));
  const hashed: string[] = [];
  const f = fixture({
    readPreviousManifest: async () => withCloudAssetGeneration({}, generation, digests),
    readAsset: async () => { throw new Error('unexpected renderer binary read'); },
    hashAsset: async snapshot => {
      hashed.push(snapshot.relativePath);
      return digests.find(digest => digest.relativePath === snapshot.relativePath)!;
    },
  });
  const result = await publishCloudProject(f.options);
  assert.equal(result.reusedAssetSnapshot, true);
  assert.deepEqual(hashed, ['media/a', 'media/b']);
  assert.ok(!f.events.includes('asset:media/a'));
});

test('invalid native digest stops publication, without a binary fallback', async () => {
  const { digestCloudAsset, withCloudAssetGeneration } = await import('./cloudAssetSnapshot.ts');
  const generation = '12345678-1234-4123-8123-123456789abc';
  const digests = await Promise.all(['media/a', 'media/b'].map(path => digestCloudAsset(path, new Uint8Array([1, 2]))));
  const f = fixture({
    readPreviousManifest: async () => withCloudAssetGeneration({}, generation, digests),
    readAsset: async () => { throw new Error('unexpected renderer fallback'); },
    hashAsset: async snapshot => ({ relativePath: snapshot.relativePath, size: 2, sha256: 'invalid' }),
  });
  await assert.rejects(publishCloudProject(f.options), /Invalid desktop asset digest/);
  assert.ok(!f.events.includes('publish'));
});

test('large assets use chunked upload and never read full bytes into renderer', async () => {
  const size = 8 * 1024 * 1024;
  const f = fixture({
    statAsset: async () => ({ exists: true, isFile: true, size, mtimeMs: 1, ctimeMs: 1 }),
    readAsset: async () => { throw new Error('unexpected full read'); },
    uploadAsset: async () => { throw new Error('unexpected full upload'); },
    hashAsset: async snapshot => ({ relativePath: snapshot.relativePath, size, sha256: 'a'.repeat(64), dropboxContentHash: 'b'.repeat(64) }),
    uploadAssetChunked: async (path, snapshot, digest, sync) => {
      assert.equal(digest.dropboxContentHash, 'b'.repeat(64));
      assert.equal(digest.sha256, 'a'.repeat(64));
      assert.ok(path.endsWith(snapshot.relativePath));
      return { rev: sync.rev + 1 };
    },
  });
  const result = await publishCloudProject(f.options);
  assert.equal(result.sync.rev, 3);
  assert.equal(result.assetCount, 2);
});

test('failed chunked asset upload does not publish manifest', async () => {
  const size = 8 * 1024 * 1024;
  const f = fixture({
    statAsset: async () => ({ exists: true, isFile: true, size, mtimeMs: 1, ctimeMs: 1 }),
    hashAsset: async snapshot => ({ relativePath: snapshot.relativePath, size, sha256: 'a'.repeat(64), dropboxContentHash: 'b'.repeat(64) }),
    uploadAssetChunked: async () => { throw new Error('session lost'); },
  });
  await assert.rejects(publishCloudProject(f.options), /session lost/);
  assert.ok(!f.events.includes('publish'));
});

test('chunked Drive upload uses SHA-256 without requiring a Dropbox-specific hash', async () => {
  const size = 8 * 1024 * 1024;
  const f = fixture({
    statAsset: async () => ({ exists: true, isFile: true, size, mtimeMs: 1, ctimeMs: 1 }),
    readAsset: async () => { throw new Error('unexpected full read'); },
    hashAsset: async snapshot => ({ relativePath: snapshot.relativePath, size, sha256: 'a'.repeat(64) }),
    uploadAssetChunked: async (_path, _snapshot, digest, sync) => {
      assert.equal(digest.sha256, 'a'.repeat(64));
      assert.equal(digest.dropboxContentHash, undefined);
      return sync;
    },
  });
  assert.equal((await publishCloudProject(f.options)).assetCount, 2);
});

const checkpointGeneration = '12345678-1234-4234-8234-123456789abc';
async function checkpointFixture() {
  const { digestCloudAsset } = await import('./cloudAssetSnapshot.ts');
  const remote = new Map<string, string>();
  let retained = false, uploads = 0, cleared = 0, fail = true;
  const f = fixture({
    hashAsset: snapshot => digestCloudAsset(snapshot.relativePath, new Uint8Array([1, 2])),
    checkpoint: {
      begin: async () => { const resumed = retained; retained = true; return { generation: checkpointGeneration, resumed }; },
      clear: async generation => { assert.equal(generation, checkpointGeneration); retained = false; cleared++; },
      probe: async (path, digest, sync) => ({ state: remote.has(path) ? remote.get(path) === digest.sha256 ? 'match' : 'mismatch' : 'missing', sync }),
    },
    uploadAsset: async (path, data, sync) => {
      if (fail && path.endsWith('/media/b')) throw new Error('network interrupted');
      uploads++;
      remote.set(path, (await digestCloudAsset(path, data)).sha256);
      return sync;
    },
  });
  return { f, remote, stopFailing: () => { fail = false; }, counts: () => ({ retained, uploads, cleared }) };
}
test('interrupted snapshot reuses only verified uploaded assets, retires checkpoint before publishing', async () => {
  const c = await checkpointFixture();
  await assert.rejects(publishCloudProject(c.f.options), /network interrupted/);
  assert.deepEqual(c.counts(), { retained: true, uploads: 1, cleared: 0 });
  assert.ok(!c.f.events.includes('publish'));
  c.stopFailing();
  const publish = c.f.options.uploadManifest;
  c.f.options.uploadManifest = async (raw, sync) => {
    assert.equal(c.counts().retained, false);
    assert.equal(JSON.parse(raw).cloudAssetSnapshot.generation, checkpointGeneration);
    assert.equal(JSON.parse(raw).cloudAssetSnapshot.assets.length, 2);
    return publish(raw, sync);
  };
  await publishCloudProject(c.f.options);
  assert.deepEqual(c.counts(), { retained: false, uploads: 2, cleared: 1 });
});
test('mismatched existing asset retires generation without overwriting or publishing', async () => {
  const c = await checkpointFixture();
  await assert.rejects(publishCloudProject(c.f.options), /network interrupted/);
  c.remote.set([...c.remote.keys()][0], 'b'.repeat(64));
  c.stopFailing();
  await assert.rejects(publishCloudProject(c.f.options), /generation retired/);
  assert.deepEqual(c.counts(), { retained: false, uploads: 1, cleared: 1 });
  assert.ok(!c.f.events.includes('publish'));
});
test('no confirmed uploaded asset means manifest is never published', async () => {
  const c = await checkpointFixture();
  c.f.options.checkpoint!.probe = async (_path, _digest, sync) => ({ state: 'missing', sync });
  c.stopFailing();
  await assert.rejects(publishCloudProject(c.f.options), /upload not confirmed/);
  assert.ok(!c.f.events.includes('publish'));
});
