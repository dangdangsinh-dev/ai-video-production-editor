import { test } from 'node:test';
import assert from 'node:assert/strict';
import { prepareCloudProjectRestore } from './cloudProjectRestore.ts';

const base = (overrides: Partial<Parameters<typeof prepareCloudProjectRestore<{ revision: number }>>[0]> = {}) => {
  const saved: Array<{ project: Record<string, unknown>; assets: Array<{ relativePath: string; data: Uint8Array }> }> = [];
  const options = {
    content: JSON.stringify({ title: 'Cloud project', mediaItems: [{ path: 'media/clip.mp4' }] }),
    sync: { revision: 1 },
    localManifest: '{"title":"Local project"}',
    mergeSync: (raw: string, sync: { revision: number }) => {
      const value = JSON.parse(raw);
      value.sync = sync;
      return JSON.stringify(value);
    },
    collectAssetPaths: () => ['media/clip.mp4'],
    downloadAsset: async (_path: string, sync: { revision: number }) => ({
      sync: { revision: sync.revision + 1 },
      data: new Uint8Array([9, 8, 7]),
    }),
    statLocalAsset: async () => ({ exists: false }),
    readLocalAsset: async () => null,
    saveProject: async (project: Record<string, unknown>, assets: Array<{ relativePath: string; data: Uint8Array }>) => {
      saved.push({ project, assets });
      return { ok: true };
    },
    ...overrides,
  };
  return { options, saved };
};

test('cloud restore downloads and stages all data before one successful transaction', async () => {
  const { options, saved } = base({
    statLocalAsset: async () => ({ exists: true }),
    readLocalAsset: async () => new Uint8Array([1, 2, 3]),
  });
  const result = await prepareCloudProjectRestore(options);
  assert.equal(saved.length, 1);
  assert.equal(result.sync.revision, 2);
  assert.equal(result.assetCount, 1);
  assert.equal(saved[0].project.title, 'Cloud project');
  assert.equal(saved[0].assets.length, 3);
  assert.ok(saved[0].assets[0].relativePath.startsWith('conflicts/project_conflict_'));
  assert.ok(saved[0].assets[1].relativePath.startsWith('conflicts/assets_'));
  assert.equal(saved[0].assets[1].data[0], 1);
  assert.equal(saved[0].assets[2].relativePath, 'media/clip.mp4');
  assert.equal(saved[0].assets[2].data[0], 9);
});

test('invalid cloud JSON never invokes the local transaction', async () => {
  const { options, saved } = base({ content: '{broken' });
  await assert.rejects(prepareCloudProjectRestore(options), /not valid JSON/);
  assert.equal(saved.length, 0);
});

test('a non-object cloud manifest never invokes the local transaction', async () => {
  const { options, saved } = base({ content: '[]' });
  await assert.rejects(prepareCloudProjectRestore(options), /must be a JSON object/);
  assert.equal(saved.length, 0);
});

test('failed remote asset download never invokes the local transaction', async () => {
  const { options, saved } = base({
    downloadAsset: async () => { throw new Error('network unavailable'); },
  });
  await assert.rejects(prepareCloudProjectRestore(options), /network unavailable/);
  assert.equal(saved.length, 0);
});

test('an unreadable existing local asset prevents destructive replacement', async () => {
  const { options, saved } = base({
    statLocalAsset: async () => ({ exists: true }),
    readLocalAsset: async () => null,
  });
  await assert.rejects(prepareCloudProjectRestore(options), /backup could not be read/);
  assert.equal(saved.length, 0);
});

test('an unconfirmed desktop transaction is reported as failure', async () => {
  const { options, saved } = base({
    saveProject: async (project, assets) => {
      saved.push({ project, assets });
      return { ok: false };
    },
  });
  await assert.rejects(prepareCloudProjectRestore(options), /not confirmed by desktop storage/);
  assert.equal(saved.length, 1);
});

test('invalid raw manifest is rejected before the metadata merger runs', async () => {
  for (const content of ['null', 'true', '42', '"text"', '[]']) {
    let merged = false;
    const { options, saved } = base({
      content,
      mergeSync: () => { merged = true; return '{}'; },
    });
    await assert.rejects(prepareCloudProjectRestore(options), /must be a JSON object/);
    assert.equal(merged, false);
    assert.equal(saved.length, 0);
  }
});

test('invalid merged manifest is rejected before asset preparation', async () => {
  const { options, saved } = base({
    mergeSync: () => '{broken',
    collectAssetPaths: () => { throw new Error('unexpected asset collection'); },
  });
  await assert.rejects(prepareCloudProjectRestore(options), /not valid JSON/);
  assert.equal(saved.length, 0);
});

test('an indeterminate local asset status prevents destructive replacement', async () => {
  for (const stat of [null, undefined, {}]) {
    const { options, saved } = base({ statLocalAsset: async () => stat });
    await assert.rejects(prepareCloudProjectRestore(options), /status could not be verified/);
    assert.equal(saved.length, 0);
  }
});

test('cloud restore snapshots every local target before downloading and forwards the exact backups', async () => {
  const events: string[] = [];
  const original = new Uint8Array([1, 2]).buffer;
  let checked = false;
  const { options } = base({
    collectAssetPaths: () => ['media/a', 'media/b'],
    statLocalAsset: async path => {
      events.push('stat:' + path);
      return { exists: path === 'media/a' };
    },
    readLocalAsset: async () => original,
    downloadAsset: async (path, sync) => {
      events.push('download:' + path);
      new Uint8Array(original)[0] = 99;
      return { sync, data: new Uint8Array([7]) };
    },
    saveProject: async (_project, assets, expectedAssets) => {
      assert.deepEqual(expectedAssets.map(a => [a.relativePath, a.expectedData && [...a.expectedData]]),
        [['media/a', [1, 2]], ['media/b', null]]);
      const backup = assets.find(a => a.relativePath.startsWith('conflicts/assets_'));
      assert.deepEqual([...backup!.data], [1, 2]);
      checked = true;
      return { ok: true };
    },
  });
  await prepareCloudProjectRestore(options);
  assert.equal(checked, true);
  assert.deepEqual(events, ['stat:media/a', 'stat:media/b', 'download:media/a', 'download:media/b']);
});

test('a malformed or unsupported snapshot descriptor never downloads or changes local data', async () => {
  for (const descriptor of [null, {}, { version: 2, generation: 'abc' }, { version: 1, generation: '../escape' }]) {
    const { options, saved } = base({
      content: JSON.stringify({ cloudAssetSnapshot: descriptor }),
      downloadAsset: async () => { throw new Error('unexpected download'); },
      statLocalAsset: async () => { throw new Error('unexpected local stat'); },
    });
    await assert.rejects(prepareCloudProjectRestore(options), /cloud asset snapshot descriptor/);
    assert.equal(saved.length, 0);
  }
});

test('invalid digest index blocks restore before local preparation', async () => {
  const { options, saved } = base({
    content: JSON.stringify({ cloudAssetSnapshot: {
      version: 1, generation: '12345678-1234-4123-8123-123456789abc',
      assets: [{ relativePath: 'media/other.mp4', size: 1, sha256: 'a'.repeat(64) }],
    } }),
    statLocalAsset: async () => { throw new Error('unexpected local stat'); },
  });
  await assert.rejects(prepareCloudProjectRestore(options), /digest index does not match/);
  assert.equal(saved.length, 0);
});

const snapshotContent = (size: number, sha256 = 'a'.repeat(64)) => JSON.stringify({
  cloudAssetSnapshot: { version: 1, generation: '12345678-1234-4123-8123-123456789abc',
    assets: [{ relativePath: 'media/clip.mp4', size, sha256 }] },
});

test('matching large local file is reused even when it exceeds buffer budget; digest forwarded for recheck', async () => {
  const size = 1024 * 1024 * 1024;
  const { options } = base({
    content: snapshotContent(size), localManifest: null, maxBufferedBytes: 16,
    statLocalAsset: async () => ({ exists: true, isFile: true, size, mtimeMs: 1, ctimeMs: 2 }),
    hashLocalAsset: async asset => ({ relativePath: asset.relativePath, size, sha256: 'a'.repeat(64) }),
    readLocalAsset: async () => { throw new Error('unexpected local full read'); },
    downloadAsset: async () => { throw new Error('unexpected cloud download'); },
    saveProject: async (_project, assets, expectedAssets, expectedDigests) => {
      assert.deepEqual(assets, []);
      assert.deepEqual(expectedAssets, []);
      assert.deepEqual(expectedDigests, [{ relativePath: 'media/clip.mp4', size, mtimeMs: 1, ctimeMs: 2, sha256: 'a'.repeat(64) }]);
      return { ok: true };
    },
  });
  assert.equal((await prepareCloudProjectRestore(options)).assetCount, 1);
});

test('changed large asset fails budget preflight before backups or downloading', async () => {
  const { options, saved } = base({
    content: snapshotContent(100), localManifest: null, maxBufferedBytes: 99,
    statLocalAsset: async () => ({ exists: true, isFile: true, size: 100, mtimeMs: 1, ctimeMs: 2 }),
    hashLocalAsset: async asset => ({ relativePath: asset.relativePath, size: 100, sha256: 'b'.repeat(64) }),
    readLocalAsset: async () => { throw new Error('unexpected local full read'); },
    downloadAsset: async () => { throw new Error('unexpected cloud download'); },
  });
  await assert.rejects(prepareCloudProjectRestore(options), /buffer budget/);
  assert.equal(saved.length, 0);
});

test('legacy download receives remaining byte budget and oversized result is rejected', async () => {
  const { options, saved } = base({
    localManifest: null, maxBufferedBytes: 5,
    downloadAsset: async (_path, sync, maxBytes) => {
      assert.equal(maxBytes, 5);
      return { sync, data: new Uint8Array(6) };
    },
  });
  await assert.rejects(prepareCloudProjectRestore(options), /buffer budget/);
  assert.equal(saved.length, 0);
});

test('changed large local original is backed up by file reference, not a renderer buffer', async () => {
  const remote = new Uint8Array([9, 8, 7]);
  const { digestCloudAsset } = await import('./cloudAssetSnapshot.ts');
  const digest = await digestCloudAsset('media/clip.mp4', remote);
  const localSize = 1024 * 1024 * 1024;
  const { options } = base({
    content: snapshotContent(remote.byteLength, digest.sha256), localManifest: null, maxBufferedBytes: 3,
    statLocalAsset: async () => ({ exists: true, isFile: true, size: localSize, mtimeMs: 1, ctimeMs: 2 }),
    hashLocalAsset: async asset => ({ relativePath: asset.relativePath, size: localSize, sha256: 'b'.repeat(64) }),
    readLocalAsset: async () => { throw new Error('unexpected renderer full read'); },
    downloadAsset: async (_path, sync, maxBytes) => { assert.equal(maxBytes, 3); return { data: remote, sync }; },
    saveProject: async (_project, assets, expectedAssets, expectedDigests) => {
      assert.equal(assets.length, 2);
      assert.equal('data' in assets[0], false);
      assert.deepEqual(assets[0], { relativePath: assets[0].relativePath, sourceRelativePath: 'media/clip.mp4', sourceSize: localSize, sourceSha256: 'b'.repeat(64) });
      assert.equal(assets[1].relativePath, 'media/clip.mp4');
      assert.deepEqual(expectedAssets, []);
      assert.deepEqual(expectedDigests, [{ relativePath: 'media/clip.mp4', size: localSize, mtimeMs: 1, ctimeMs: 2, sha256: 'b'.repeat(64) }]);
      return { ok: true };
    },
  });
  await prepareCloudProjectRestore(options);
});

test('hashed asset larger than memory budget uses disk staging descriptor', async () => {
  const size = 1024 * 1024 * 1024;
  const { options } = base({
    content: snapshotContent(size), localManifest: null, maxBufferedBytes: 16,
    downloadAsset: async () => { throw new Error('unexpected buffered download'); },
    downloadStagedAsset: async (_path, sync, expected) => {
      assert.equal(expected.size, size);
      return { sync, sourceRelativePath: '.creative-studio-cloud-stage-id', sourceSize: size, sourceSha256: expected.sha256 };
    },
    saveProject: async (_project, assets) => {
      assert.deepEqual(assets, [{ relativePath: 'media/clip.mp4', sourceRelativePath: '.creative-studio-cloud-stage-id', sourceSize: size, sourceSha256: 'a'.repeat(64) }]);
      return { ok: true };
    },
  });
  await prepareCloudProjectRestore(options);
});

test('bad staging descriptor prevents save', async () => {
  const { options, saved } = base({
    content: snapshotContent(3),
    downloadStagedAsset: async (_path, sync) => ({ sync, sourceRelativePath: 'stage', sourceSize: 3, sourceSha256: 'b'.repeat(64) }),
  });
  await assert.rejects(prepareCloudProjectRestore(options), /descriptor did not match/);
  assert.equal(saved.length, 0);
});
