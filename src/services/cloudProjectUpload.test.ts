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
    statAsset: async path => { events.push('stat:' + path); return { exists: true }; },
    readAsset: async () => new Uint8Array([1, 2]),
    uploadAsset: async (path, _data, sync) => { events.push('asset:' + path); return { rev: sync.rev + 1 }; },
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
  assert.deepEqual(f.events, ['stat:media/a', 'stat:media/b', 'asset:media/a', 'asset:media/b', 'publish', 'save']);
  assert.deepEqual(result, { sync: { rev: 3 }, assetCount: 2 });
  assert.deepEqual(JSON.parse(f.getLocal()), { title: 'Original', sync: { rev: 3 } });
});

test('rejects invalid manifest or missing assets before remote publication', async () => {
  const bad = fixture({ readManifest: async () => '[]' });
  await assert.rejects(publishCloudProject(bad.options), /must be a JSON object/);
  assert.deepEqual(bad.events, []);
  const missing = fixture({ statAsset: async path => ({ exists: path === 'media/a' }) });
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
