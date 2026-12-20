const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { prepareProjectAssetWrites } = require('./project-asset-batch');

test('prepares all binary and text writes before persistence', async () => {
  const writes = await prepareProjectAssetWrites({
    assets: [
      { relativePath: 'media/a.bin', data: Buffer.from([1, 2]) },
      { relativePath: 'scripts/caption.txt', data: 'hello' },
    ],
    resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
  });
  assert.equal(writes.length, 2);
  assert.deepEqual(writes[0].data, Buffer.from([1, 2]));
  assert.equal(writes[1].data, 'hello');
  assert.equal(writes[1].encoding, 'utf8');
});

test('rejects duplicate paths before returning any writes', async () => {
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [
        { relativePath: 'media/same.bin', data: Buffer.from('one') },
        { relativePath: 'media/same.bin', data: Buffer.from('two') },
      ],
      resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
    }),
    /Duplicate project asset path/,
  );
});

test('rejects reserved project metadata paths', async () => {
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [{ relativePath: 'project.json', data: '{}' }],
      resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
    }),
    /reserved/,
  );
});

test('rejects malformed asset lists and payloads', async () => {
  await assert.rejects(
    prepareProjectAssetWrites({ assets: {}, resolveTargetPath: async () => '/project/a' }),
    /array/,
  );
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [{ relativePath: 'media/a.bin', data: { unexpected: true } }],
      resolveTargetPath: async () => '/project/a',
    }),
    /unsupported data payload/,
  );
});

test('rejects reserved metadata names with Windows-style separators on every platform', async () => {
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [{ relativePath: 'nested\\project.json', data: '{}' }],
      resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
    }),
    /reserved/,
  );
});

test('rejects NUL bytes in asset paths before resolving targets', async () => {
  let resolverCalled = false;
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [{ relativePath: 'media/invalid\0name.bin', data: Buffer.from('x') }],
      resolveTargetPath: async () => { resolverCalled = true; return '/project/invalid'; },
    }),
    /invalid path/,
  );
  assert.equal(resolverCalled, false);
});

test('rejects file and descendant asset path conflicts before writes', async () => {
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [
        { relativePath: 'media', data: Buffer.from('file') },
        { relativePath: 'media/clip.bin', data: Buffer.from('child') },
      ],
      resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
    }),
    /Conflicting project asset paths/,
  );
});

test('rejects case-insensitive duplicate and parent paths on macOS filesystems', async () => {
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [
        { relativePath: 'Media/Clip.bin', data: Buffer.from('one') },
        { relativePath: 'media/clip.BIN', data: Buffer.from('two') },
      ],
      platform: 'darwin',
      resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
    }),
    /Duplicate project asset path/,
  );

  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [
        { relativePath: 'Media', data: Buffer.from('file') },
        { relativePath: 'media/clip.bin', data: Buffer.from('child') },
      ],
      platform: 'darwin',
      resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
    }),
    /Conflicting project asset paths/,
  );
});

test('rejects case-insensitive file and descendant conflicts on Windows', async () => {
  await assert.rejects(
    prepareProjectAssetWrites({
      assets: [
        { relativePath: 'Media', data: Buffer.from('file') },
        { relativePath: 'media/clip.bin', data: Buffer.from('child') },
      ],
      platform: 'win32',
      resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
    }),
    /Conflicting project asset paths/,
  );
});

test('does not confuse similarly prefixed sibling paths', async () => {
  const writes = await prepareProjectAssetWrites({
    assets: [
      { relativePath: 'media', data: Buffer.from('file') },
      { relativePath: 'media-old/clip.bin', data: Buffer.from('child') },
    ],
    platform: 'darwin',
    resolveTargetPath: async (relativePath) => path.join('/project', relativePath),
  });
  assert.equal(writes.length, 2);
});

test('file-backed asset resolves both source and target and preserves expected checksum', async () => {
  const path = require('node:path');
  const root = path.resolve('project');
  const descriptor = { relativePath: 'conflicts/clip.bin', sourceRelativePath: 'media/clip.bin', sourceSize: 17, sourceSha256: 'a'.repeat(64) };
  const writes = await prepareProjectAssetWrites({ assets: [descriptor], resolveTargetPath: async p => path.resolve(root, p) });
  assert.deepEqual(writes, [{ targetPath: path.resolve(root, descriptor.relativePath), sourcePath: path.resolve(root, descriptor.sourceRelativePath), sourceSize: 17, sourceSha256: 'a'.repeat(64) }]);
  for (const asset of [{ ...descriptor, data: 'also' }, { ...descriptor, sourceRelativePath: 'project.json' }, { ...descriptor, sourceRelativePath: descriptor.relativePath }]) {
    await assert.rejects(prepareProjectAssetWrites({ assets: [asset], resolveTargetPath: async p => path.resolve(root, p) }), /unsupported|reserved|equals/);
  }
});
