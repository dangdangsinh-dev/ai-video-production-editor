const test = require('node:test');
const assert = require('node:assert/strict');
const { prepareProjectSave, assertProjectManifestUnchanged, assertProjectAssetsUnchanged, assertProjectAssetStatsUnchanged } = require('./project-save-preflight');

test('preflights project JSON before asset persistence', () => {
  const project = { id: 'p1', title: 'Test' };
  const result = prepareProjectSave({ project, assets: [], resolveTargetPath: async () => '/project/a' });
  assert.equal(result.serializedProject, JSON.stringify(project, null, 2));
});

test('rejects project values that are not JSON objects', () => {
  for (const project of [null, undefined, [], 'project', 42]) {
    assert.throws(
      () => prepareProjectSave({ project, assets: [] }),
      /must be a JSON object/,
    );
  }
});

test('rejects cyclic and BigInt project data before any asset writes', () => {
  const cyclic = {};
  cyclic.self = cyclic;
  assert.throws(
    () => prepareProjectSave({ project: cyclic, assets: [] }),
    /cannot be serialized as JSON/,
  );
  assert.throws(
    () => prepareProjectSave({ project: { count: 1n }, assets: [] }),
    /cannot be serialized as JSON/,
  );
});

test('rejects project objects whose JSON serialization returns undefined', () => {
  const project = { toJSON: () => undefined };
  assert.throws(
    () => prepareProjectSave({ project, assets: [] }),
    /cannot be serialized as JSON/,
  );
});

test('cloud manifest precondition accepts only the captured content', async () => {
  const fs = { readFile: async () => Buffer.from('{"title":"Local"}') };
  await assertProjectManifestUnchanged({ fs, targetPath: 'project.json', expectedManifest: '{"title":"Local"}' });
  await assert.rejects(assertProjectManifestUnchanged({ fs, targetPath: 'project.json', expectedManifest: '{"title":"Old"}' }), /Local project changed/);
  await assert.rejects(assertProjectManifestUnchanged({ fs, targetPath: 'project.json', expectedManifest: null }), /Local project changed/);
});

test('cloud manifest precondition distinguishes missing from unreadable files', async () => {
  const fs = { readFile: async () => { throw Object.assign(new Error('missing'), { code: 'ENOENT' }); } };
  await assertProjectManifestUnchanged({ fs, targetPath: 'project.json', expectedManifest: null });
  await assert.rejects(assertProjectManifestUnchanged({ fs, targetPath: 'project.json', expectedManifest: '{}' }), /Local project changed/);
  const unreadable = { readFile: async () => { throw Object.assign(new Error('access denied'), { code: 'EACCES' }); } };
  await assert.rejects(assertProjectManifestUnchanged({ fs: unreadable, targetPath: 'project.json', expectedManifest: null }), /access denied/);
});

test('ordinary saves without a manifest precondition do not read the file', async () => {
  const fs = { readFile: async () => { throw new Error('unexpected read'); } };
  await assertProjectManifestUnchanged({ fs, targetPath: 'project.json' });
  await assert.rejects(assertProjectManifestUnchanged({ fs, targetPath: 'project.json', expectedManifest: false }), /must be a string or null/);
});

test('cloud manifest comparison uses the same BOM handling as the renderer', async () => {
  const fs = { readFile: async () => Buffer.from('\uFEFF{}') };
  await assertProjectManifestUnchanged({ fs, targetPath: 'project.json', expectedManifest: '{}' });
});

test('cloud asset preconditions reject modified, created and deleted targets', async (t) => {
  const fs = require('node:fs/promises');
  const path = require('node:path');
  const root = await fs.mkdtemp(path.join(require('node:os').tmpdir(), 'restore-preflight-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  await fs.writeFile(path.join(root, 'a'), Buffer.from([1, 2]));
  await fs.writeFile(path.join(root, 'empty'), Buffer.alloc(0));
  const verify = expectedAssets => assertProjectAssetsUnchanged({ fs, expectedAssets, resolveTargetPath: async name => path.join(root, name) });
  await verify([{ relativePath: 'a', expectedData: new Uint8Array([1, 2]) },
    { relativePath: 'missing', expectedData: null },
    { relativePath: 'empty', expectedData: new Uint8Array(0) }]);
  await assert.rejects(verify([{ relativePath: 'a', expectedData: new Uint8Array([1, 3]) }]), /Local project asset changed/);
  await assert.rejects(verify([{ relativePath: 'a', expectedData: null }]), /Local project asset changed/);
  await assert.rejects(verify([{ relativePath: 'missing', expectedData: new Uint8Array(0) }]), /Local project asset changed/);
  await assert.rejects(verify([{ relativePath: '.', expectedData: new Uint8Array(0) }]), /Local project asset changed/);
});

test('cloud asset preconditions propagate access failures and reject malformed snapshots', async () => {
  const fs = { lstat: async () => { throw Object.assign(new Error('access denied'), { code: 'EACCES' }); } };
  const verify = expectedAssets => assertProjectAssetsUnchanged({ fs, expectedAssets, resolveTargetPath: async path => path });
  await verify(undefined);
  await assert.rejects(verify([{ relativePath: 'media/a', expectedData: null }]), /access denied/);
  await assert.rejects(verify([{ relativePath: 'media/a' }]), /Invalid expected project asset snapshot/);
  await assert.rejects(verify(null), /must be an array/);
});

test('large asset validation uses bounded chunks and handles short reads', async () => {
  const data = Buffer.alloc(700000, 42);
  const info = { isFile: () => true, isSymbolicLink: () => false, size: data.length, mtimeMs: 1, ctimeMs: 1 };
  let closed = 0;
  let largestRead = 0;
  const fs = {
    lstat: async () => info,
    open: async () => ({
      stat: async () => info,
      read: async (buffer, start, length, position) => {
        largestRead = Math.max(largestRead, length);
        const bytesRead = Math.min(length, 79000);
        data.copy(buffer, start, position, position + bytesRead);
        return { bytesRead };
      },
      close: async () => { closed++; },
    }),
  };
  const expectedData = new Uint8Array(data);
  const verify = () => assertProjectAssetsUnchanged({ fs, expectedAssets: [{ relativePath: 'media/a', expectedData }], resolveTargetPath: async path => path });
  await verify();
  assert.ok(largestRead <= 256 * 1024);
  assert.equal(closed, 1);
  data[data.length - 1] = 9;
  await assert.rejects(verify(), /Local project asset changed/);
  assert.equal(closed, 2);
});

test('asset comparison closes its file handle on read errors and rejects mid-read changes', async () => {
  const info = { isFile: () => true, isSymbolicLink: () => false, size: 2, mtimeMs: 1, ctimeMs: 1 };
  let closed = 0;
  const fs = {
    lstat: async () => info,
    open: async () => ({
      stat: async () => info,
      read: async () => { throw Object.assign(new Error('read failed'), { code: 'EIO' }); },
      close: async () => { closed++; },
    }),
  };
  const verify = () => assertProjectAssetsUnchanged({ fs, expectedAssets: [{ relativePath: 'media/a', expectedData: new Uint8Array([1, 2]) }], resolveTargetPath: async path => path });
  await assert.rejects(verify(), /read failed/);
  assert.equal(closed, 1);
  let stats = 0;
  fs.open = async () => ({
    stat: async () => ++stats === 1 ? info : { ...info, mtimeMs: 2 },
    read: async buffer => { buffer.set([1, 2]); return { bytesRead: 2 }; },
    close: async () => { closed++; },
  });
  await assert.rejects(verify(), /Local project asset changed/);
  assert.equal(closed, 2);
});

test('cloud upload stats precondition rejects changed, removed and non-regular assets', async (t) => {
  const fs = require('node:fs/promises');
  const path = require('node:path');
  const root = await fs.mkdtemp(path.join(require('node:os').tmpdir(), 'upload-preflight-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const target = path.join(root, 'clip');
  await fs.writeFile(target, 'original');
  const { size, mtimeMs, ctimeMs } = await fs.stat(target);
  const expectedAssetStats = [{ relativePath: 'clip', size, mtimeMs, ctimeMs }];
  const verify = () => assertProjectAssetStatsUnchanged({ fs, expectedAssetStats, resolveTargetPath: async name => path.join(root, name) });
  await verify();
  await fs.appendFile(target, 'modified');
  await assert.rejects(verify(), /asset changed during cloud upload/);
  await fs.unlink(target);
  await assert.rejects(verify(), /asset changed during cloud upload/);
  await fs.mkdir(target);
  await assert.rejects(verify(), /asset changed during cloud upload/);
});

test('ordinary saves omit asset stats and malformed snapshots are rejected', async () => {
  const fs = { lstat: async () => { throw new Error('unexpected read'); } };
  await assertProjectAssetStatsUnchanged({ fs });
  await assert.rejects(assertProjectAssetStatsUnchanged({ fs, expectedAssetStats: [{ relativePath: 'clip', size: 1 }] }), /Invalid expected project asset stats/);
});

test('retained asset digest is rechecked from disk under the preflight API', async t => {
  const fs = require('node:fs/promises');
  const os = require('node:os');
  const path = require('node:path');
  const { createHash } = require('node:crypto');
  const { assertProjectAssetDigestsUnchanged } = require('./project-save-preflight');
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-retain-'));
  t.after(() => fs.rm(root, { force: true, recursive: true }));
  const target = path.join(root, 'clip');
  await fs.writeFile(target, 'abc');
  const { size, mtimeMs, ctimeMs } = await fs.stat(target);
  const expected = { relativePath: 'clip', size, mtimeMs, ctimeMs, sha256: createHash('sha256').update('abc').digest('hex') };
  const options = { fs, expectedAssetDigests: [expected], resolveTargetPath: async () => target };
  await assertProjectAssetDigestsUnchanged(options);
  await assert.rejects(assertProjectAssetDigestsUnchanged({ ...options, expectedAssetDigests: [{ ...expected, sha256: 'a'.repeat(64) }] }), /changed during cloud restore/);
  await fs.writeFile(target, 'abcd');
  await assert.rejects(assertProjectAssetDigestsUnchanged(options), /changed while hashing/);
});
