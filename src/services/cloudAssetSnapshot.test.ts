import { test } from 'node:test';
import assert from 'node:assert/strict';
import { publishCloudProject } from './cloudProjectUpload.ts';
import { prepareCloudProjectRestore } from './cloudProjectRestore.ts';
import { cloudAssetPath, createCloudAssetGeneration, getCloudAssetGeneration } from './cloudAssetSnapshot.ts';

test('a failed or later upload cannot corrupt a previously published asset snapshot', async () => {
  const storage = new Map<string, Uint8Array>();
  let published = '';
  let local = JSON.stringify({ mediaItems: [{ path: 'media/a' }, { path: 'media/b' }] });
  const paths = ['media/a', 'media/b'];
  const mergeSync = (raw: string, sync: number) => JSON.stringify({ ...JSON.parse(raw), sync });
  const push = (byte: number, fail = false) => publishCloudProject({
    sync: 0,
    readManifest: async () => local,
    readPreviousManifest: async () => published || null,
    collectAssetPaths: () => paths,
    statAsset: async () => ({ exists: true, isFile: true, size: 1, mtimeMs: 1, ctimeMs: 1 }),
    readAsset: async () => new Uint8Array([byte]),
    uploadAsset: async (path, data, sync) => {
      if (fail && path.endsWith('/media/b')) throw new Error('connection lost');
      storage.set(path, new Uint8Array(data instanceof ArrayBuffer ? data : data.slice()));
      return sync;
    },
    uploadManifest: async (raw, sync) => { published = raw; return { sync }; },
    mergeSync,
    saveManifest: async project => { local = JSON.stringify(project); return { ok: true }; },
  });
  const pull = async (content: string) => {
    let output: Record<string, number> = {};
    await prepareCloudProjectRestore({
      content, sync: 0, localManifest: null, mergeSync,
      collectAssetPaths: () => paths,
      downloadAsset: async (path, sync) => {
        const data = storage.get(path);
        assert.ok(data, path);
        return { data, sync };
      },
      statLocalAsset: async () => ({ exists: false }),
      readLocalAsset: async () => null,
      saveProject: async (project, assets) => {
        assert.equal(Object.hasOwn(project, 'cloudAssetSnapshot'), false);
        output = Object.fromEntries(assets.map(a => [a.relativePath, a.data[0]]));
        return { ok: true };
      },
    });
    return output;
  };
  await push(1);
  const original = published;
  const firstGeneration = getCloudAssetGeneration(JSON.parse(original));
  assert.ok(firstGeneration);
  assert.equal(Object.hasOwn(JSON.parse(local), 'cloudAssetSnapshot'), false);
  const originalCount = storage.size;
  local = JSON.stringify({ ...JSON.parse(local), title: 'metadata-only edit' });
  const reused = await push(1);
  assert.equal(reused.reusedAssetSnapshot, true);
  assert.equal(storage.size, originalCount);
  assert.equal(getCloudAssetGeneration(JSON.parse(published)), firstGeneration);
  assert.equal(JSON.parse(published).title, 'metadata-only edit');
  const beforeFailed = published;
  await assert.rejects(push(2, true), /connection lost/);
  assert.equal(published, beforeFailed);
  assert.deepEqual(await pull(original), { 'media/a': 1, 'media/b': 1 });
  await push(3);
  assert.notEqual(getCloudAssetGeneration(JSON.parse(published)), firstGeneration);
  assert.deepEqual(await pull(original), { 'media/a': 1, 'media/b': 1 });
  assert.deepEqual(await pull(published), { 'media/a': 3, 'media/b': 3 });
  const latestGeneration = getCloudAssetGeneration(JSON.parse(published));
  storage.set(cloudAssetPath('media/a', latestGeneration), new Uint8Array([99]));
  await assert.rejects(pull(published), /integrity check failed/);
});

test('legacy manifests retain their original remote paths', () => {
  assert.equal(getCloudAssetGeneration({}), null);
  assert.equal(cloudAssetPath('media/a', null), 'media/a');
});

test('a namespaced path rejects invalid generations and traversal', () => {
  const generation = createCloudAssetGeneration();
  assert.throws(() => cloudAssetPath('media/a', '../bad'), /Invalid cloud asset snapshot generation/);
  for (const path of ['../a', 'media/../a', '/media/a', 'media//a', 'C:/a', 'media\\a']) {
    assert.throws(() => cloudAssetPath(path, generation), /Invalid cloud asset relative path/);
  }
  assert.equal(cloudAssetPath('media/a', generation), `__creative_studio_cloud_assets_v1_${generation}/media/a`);
});

test('SHA-256 hashes only the requested typed-array view', async () => {
  const { digestCloudAsset } = await import('./cloudAssetSnapshot.ts');
  const backing = new Uint8Array([99, 1, 2, 88]);
  assert.deepEqual(await digestCloudAsset('media/a', backing.subarray(1, 3)),
    await digestCloudAsset('media/a', new Uint8Array([1, 2]).buffer));
});
