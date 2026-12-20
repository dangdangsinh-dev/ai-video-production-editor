const test = require('node:test');
const assert = require('node:assert/strict');
const { prepareProjectSave, assertProjectManifestUnchanged, assertProjectAssetsUnchanged } = require('./project-save-preflight');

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

test('cloud asset preconditions reject modified, created and deleted targets', async () => {
  const values = new Map([['media/a', Buffer.from([1, 2])], ['media/empty', Buffer.alloc(0)]]);
  const fs = { readFile: async path => {
    if (!values.has(path)) throw Object.assign(new Error('missing'), { code: 'ENOENT' });
    return values.get(path);
  } };
  const verify = expectedAssets => assertProjectAssetsUnchanged({ fs, expectedAssets, resolveTargetPath: async path => path });
  await verify([{ relativePath: 'media/a', expectedData: new Uint8Array([1, 2]) },
    { relativePath: 'media/missing', expectedData: null },
    { relativePath: 'media/empty', expectedData: new Uint8Array(0) }]);
  await assert.rejects(verify([{ relativePath: 'media/a', expectedData: new Uint8Array([1, 3]) }]), /Local project asset changed/);
  await assert.rejects(verify([{ relativePath: 'media/a', expectedData: null }]), /Local project asset changed/);
  await assert.rejects(verify([{ relativePath: 'media/missing', expectedData: new Uint8Array(0) }]), /Local project asset changed/);
});

test('cloud asset preconditions propagate access failures and reject malformed snapshots', async () => {
  const fs = { readFile: async () => { throw Object.assign(new Error('access denied'), { code: 'EACCES' }); } };
  const verify = expectedAssets => assertProjectAssetsUnchanged({ fs, expectedAssets, resolveTargetPath: async path => path });
  await verify(undefined);
  await assert.rejects(verify([{ relativePath: 'media/a', expectedData: null }]), /access denied/);
  await assert.rejects(verify([{ relativePath: 'media/a' }]), /Invalid expected project asset snapshot/);
  await assert.rejects(verify(null), /must be an array/);
});
