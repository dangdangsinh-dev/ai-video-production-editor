const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const { createCloudUploadCheckpoint } = require('./cloud-upload-checkpoint');
const hash = 'a'.repeat(64);
async function fixture(t) {
  const base = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-upload-checkpoint-'));
  t.after(() => fs.rm(base, { recursive: true, force: true }));
  const directory = path.join(base, 'private'), root = path.join(base, 'project');
  return { directory, root, make: (now = () => 1000) => createCloudUploadCheckpoint({ fs, directory, now }) };
}
test('persists generation across process restart and retires it before publication', async t => {
  const { root, make } = await fixture(t);
  const old = await make().begin(root, 'drive:project', hash);
  const restarted = make();
  const next = await restarted.begin(root, 'drive:project', hash);
  assert.equal(next.generation, old.generation);
  assert.equal(next.resumed, true);
  assert.notEqual(next.lease, old.lease);
  await assert.rejects(restarted.clear(root, 'drive:project', next.generation, old.lease), /lease changed/);
  await restarted.clear(root, 'drive:project', next.generation, next.lease);
  const after = await make().begin(root, 'drive:project', hash);
  assert.notEqual(after.generation, old.generation);
  assert.equal(after.resumed, false);
});
test('lease prevents simultaneous use and stale release cannot unlock a new lease', async t => {
  const { root, make } = await fixture(t);
  const store = make();
  const one = await store.begin(root, 'dropbox', hash);
  await assert.rejects(store.begin(root, 'dropbox', hash), /already in use/);
  await store.release(root, 'dropbox', one.lease);
  const two = await store.begin(root, 'dropbox', hash);
  await store.release(root, 'dropbox', one.lease);
  await assert.rejects(store.begin(root, 'dropbox', hash), /already in use/);
  assert.equal(two.generation, one.generation);
  await store.release(root, 'dropbox', two.lease);
});
test('different project, provider scope, fingerprint and expired checkpoint produce isolated generations', async t => {
  const { root, make } = await fixture(t);
  const store = make();
  const one = await store.begin(root, 'dropbox', hash);
  const differentScope = await store.begin(root, 'drive', hash);
  const differentRoot = await store.begin(root + '-other', 'dropbox', hash);
  const changed = await make().begin(root, 'dropbox', 'b'.repeat(64));
  const expired = await make(() => 1000 + 24 * 60 * 60 * 1000).begin(root, 'dropbox', 'b'.repeat(64));
  assert.equal(new Set([one, differentScope, differentRoot, changed, expired].map(x => x.generation)).size, 5);
});
