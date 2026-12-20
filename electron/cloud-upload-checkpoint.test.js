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

const sessionUri = 'https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id=secret-session-id';
function testEncryption() {
  const { randomBytes, createCipheriv, createDecipheriv } = require('node:crypto');
  const key = randomBytes(32);
  return {
    isAvailable: () => true,
    encrypt(value) {
      const iv = randomBytes(12), cipher = createCipheriv('aes-256-gcm', key, iv);
      const data = Buffer.concat([cipher.update(value, 'utf8'), cipher.final()]);
      return Buffer.concat([iv, cipher.getAuthTag(), data]);
    },
    decrypt(value) {
      const decipher = createDecipheriv('aes-256-gcm', key, value.subarray(0, 12));
      decipher.setAuthTag(value.subarray(12, 28));
      return Buffer.concat([decipher.update(value.subarray(28)), decipher.final()]).toString('utf8');
    },
  };
}
test('encrypted Drive session survives restart, is bound to the generation and asset, and is cleared on completion', async t => {
  const { root, directory } = await fixture(t);
  const encryption = testEncryption();
  const make = () => createCloudUploadCheckpoint({ fs, directory, encryption });
  const first = make(), started = await first.begin(root, 'drive:project', hash);
  await first.saveDriveSession(root, 'drive:project', started.lease, 'asset-A', sessionUri);
  const recordFile = path.join(directory, (await fs.readdir(directory))[0]);
  assert.ok(!(await fs.readFile(recordFile, 'utf8')).includes('secret-session-id'));
  const restarted = make(), next = await restarted.begin(root, 'drive:project', hash);
  assert.equal(await restarted.loadDriveSession(root, 'drive:project', next.lease, 'asset-A'), sessionUri);
  assert.equal(await restarted.loadDriveSession(root, 'drive:project', next.lease, 'asset-B'), null);
  await assert.rejects(restarted.loadDriveSession(root, 'drive:project', started.lease, 'asset-A'), /lease changed/);
  await restarted.saveDriveSession(root, 'drive:project', next.lease, 'asset-A', null);
  assert.equal(await restarted.loadDriveSession(root, 'drive:project', next.lease, 'asset-A'), null);
  await restarted.clear(root, 'drive:project', next.generation, next.lease);
  assert.deepEqual(await fs.readdir(directory), []);
});
test('unavailable encryption never writes a session URI; untrusted URIs are rejected', async t => {
  const { root, directory } = await fixture(t);
  const store = createCloudUploadCheckpoint({ fs, directory, encryption: { isAvailable: () => false } });
  const { lease } = await store.begin(root, 'drive', hash);
  await store.saveDriveSession(root, 'drive', lease, 'asset', sessionUri);
  assert.equal(await store.loadDriveSession(root, 'drive', lease, 'asset'), null);
  const raw = await fs.readFile(path.join(directory, (await fs.readdir(directory))[0]), 'utf8');
  assert.ok(!raw.includes('driveSession'));
  await assert.rejects(store.saveDriveSession(root, 'drive', lease, 'asset', 'https://evil.example/upload/drive/v3/files?upload_id=x'), /Invalid Drive session URI/);
});

test('existing encrypted checkpoint fails closed when the key store is unavailable', async t => {
  const { root, directory } = await fixture(t);
  const old = createCloudUploadCheckpoint({ fs, directory, encryption: testEncryption() });
  const first = await old.begin(root, 'drive', hash);
  await old.saveDriveSession(root, 'drive', first.lease, 'asset', sessionUri);
  const restarted = createCloudUploadCheckpoint({ fs, directory, encryption: { isAvailable: () => false } });
  const next = await restarted.begin(root, 'drive', hash);
  await assert.rejects(restarted.loadDriveSession(root, 'drive', next.lease, 'asset'), /requires the operating system encryption store/);
});

test('Dropbox cursor stays encrypted and isolated, persists across restart, and retains finishing marker', async t => {
  const { root, directory } = await fixture(t);
  const encryption = testEncryption();
  const make = () => createCloudUploadCheckpoint({ fs, directory, encryption });
  const first = make(), started = await first.begin(root, 'dropbox', hash);
  const state = { sessionId: 'private-dropbox-session', offset: 4194304, finishing: true };
  await first.saveDropboxSession(root, 'dropbox', started.lease, 'asset-A', state);
  const raw = await fs.readFile(path.join(directory, (await fs.readdir(directory))[0]), 'utf8');
  assert.ok(!raw.includes(state.sessionId));
  const restarted = make(), next = await restarted.begin(root, 'dropbox', hash);
  assert.deepEqual(await restarted.loadDropboxSession(root, 'dropbox', next.lease, 'asset-A'), state);
  assert.equal(await restarted.loadDropboxSession(root, 'dropbox', next.lease, 'asset-B'), null);
  await assert.rejects(restarted.saveDropboxSession(root, 'dropbox', next.lease, 'asset-A', { ...state, offset: -1 }), /Invalid Dropbox/);
  await restarted.saveDropboxSession(root, 'dropbox', next.lease, 'asset-A', null);
  assert.equal(await restarted.loadDropboxSession(root, 'dropbox', next.lease, 'asset-A'), null);
});
