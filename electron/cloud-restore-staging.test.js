const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { createCloudRestoreStaging, MAX_CHUNK, PREFIX } = require('./cloud-restore-staging');
const { createProjectTransactionJournal } = require('./project-transaction-journal');
const { prepareProjectAssetWrites } = require('./project-asset-batch');
const { normalizeProjectRelativePath } = require('./project-path-security');
const digest = data => createHash('sha256').update(data).digest('hex');
async function fixture(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-cloud-stage-'));
  t.after(() => fs.rm(root, { force: true, recursive: true }));
  return { root, staging: createCloudRestoreStaging({ fs }) };
}

test('streamed file is finalized, installed through journal, then discarded without losing target', async t => {
  const { root, staging } = await fixture(t);
  const bytes = Buffer.alloc(MAX_CHUNK + 13, 42);
  const id = await staging.begin(root, bytes.length, digest(bytes));
  await staging.append(root, id, 0, bytes.subarray(0, MAX_CHUNK));
  await staging.append(root, id, MAX_CHUNK, bytes.subarray(MAX_CHUNK));
  const descriptor = await staging.finish(root, id);
  assert.throws(() => normalizeProjectRelativePath(descriptor.sourceRelativePath), /internal/);
  const writes = await prepareProjectAssetWrites({
    assets: [{ relativePath: 'video.bin', ...descriptor }],
    resolveTargetPath: async p => path.resolve(root, p),
    resolveSourcePath: p => staging.resolve(root, p),
  });
  const result = await createProjectTransactionJournal({ fs, rootPath: root }).write(writes);
  assert.equal(result.committed, true);
  await staging.discard(root, id);
  assert.deepEqual(await fs.readFile(path.join(root, 'video.bin')), bytes);
  assert.deepEqual(await fs.readdir(root), ['video.bin']);
});

test('rejects offset, overflow, cross-project token and unfinished source', async t => {
  const { root, staging } = await fixture(t);
  const id = await staging.begin(root, 3, digest(Buffer.from('abc')));
  await assert.rejects(staging.resolve(root, PREFIX + id), /not finalized/);
  await assert.rejects(staging.append(root, id, 1, Buffer.from('a')), /offset/);
  await assert.rejects(staging.append(root, id, 0, Buffer.from('abcd')), /offset/);
  await assert.rejects(staging.append(root + '-other', id, 0, Buffer.from('a')), /Unknown/);
  await assert.rejects(staging.finish(root, id), /incomplete/);
  await staging.discard(root, id);
  assert.deepEqual(await fs.readdir(root), []);
});

test('wrong checksum never finalizes and can be discarded safely', async t => {
  const { root, staging } = await fixture(t);
  const id = await staging.begin(root, 3, digest(Buffer.from('abc')));
  await staging.append(root, id, 0, Buffer.from('xyz'));
  await assert.rejects(staging.finish(root, id), /integrity/);
  await assert.rejects(staging.resolve(root, PREFIX + id), /not finalized/);
  await staging.discard(root, id);
  assert.deepEqual(await fs.readdir(root), []);
});

test('empty files can be staged and finalized', async t => {
  const { root, staging } = await fixture(t);
  const id = await staging.begin(root, 0, digest(Buffer.alloc(0)));
  const result = await staging.finish(root, id);
  assert.equal(result.sourceSize, 0);
  await staging.discard(root, id);
});
