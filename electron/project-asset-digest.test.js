const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { hashProjectAssetFile, CHUNK_BYTES } = require('./project-asset-digest');

async function fixture(t, data) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-digest-'));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const targetPath = path.join(root, 'video.bin');
  await fs.writeFile(targetPath, data);
  const { size, mtimeMs, ctimeMs } = await fs.stat(targetPath);
  return { targetPath, expected: { size, mtimeMs, ctimeMs } };
}

test('large assets are hashed with bounded reads, including partial reads', async t => {
  const data = Buffer.alloc(CHUNK_BYTES * 4 + 19, 0x7a);
  const args = await fixture(t, data);
  let largest = 0, calls = 0, closed = false;
  const wrapped = {
    ...fs,
    open: async (...openArgs) => {
      const handle = await fs.open(...openArgs);
      return {
        stat: () => handle.stat(),
        read: (buffer, start, length, offset) => {
          largest = Math.max(largest, buffer.length, length);
          calls++;
          return handle.read(buffer, start, Math.max(1, Math.floor(length / 2)), offset);
        },
        close: async () => { closed = true; await handle.close(); },
      };
    },
  };
  const result = await hashProjectAssetFile({ fs: wrapped, ...args });
  assert.equal(result.sha256, createHash('sha256').update(data).digest('hex'));
  assert.equal(result.size, data.length);
  assert.ok(calls > 4);
  assert.ok(largest <= CHUNK_BYTES);
  assert.equal(closed, true);
});

test('empty regular files produce the SHA-256 of empty input', async t => {
  const args = await fixture(t, Buffer.alloc(0));
  const result = await hashProjectAssetFile({ fs, ...args });
  assert.equal(result.sha256, createHash('sha256').digest('hex'));
  assert.equal(result.size, 0);
});

test('invalid or stale preconditions fail closed', async t => {
  const args = await fixture(t, Buffer.from('abc'));
  await assert.rejects(hashProjectAssetFile({ fs, ...args, expected: { ...args.expected, size: -1 } }), /Invalid/);
  await assert.rejects(hashProjectAssetFile({ fs, ...args, expected: { ...args.expected, size: 2 } }), /changed/);
});

test('a change during hashing is detected and the file handle is closed', async t => {
  const args = await fixture(t, Buffer.alloc(CHUNK_BYTES * 2, 1));
  let modified = false, closed = false;
  const wrapped = {
    ...fs,
    open: async (...openArgs) => {
      const handle = await fs.open(...openArgs);
      return {
        stat: () => handle.stat(),
        read: async (...readArgs) => {
          const result = await handle.read(...readArgs);
          if (!modified) {
            modified = true;
            await fs.appendFile(args.targetPath, 'x');
          }
          return result;
        },
        close: async () => { closed = true; await handle.close(); },
      };
    },
  };
  await assert.rejects(hashProjectAssetFile({ fs: wrapped, ...args }), /changed/);
  assert.equal(closed, true);
});

test('non-regular targets are rejected', async t => {
  const args = await fixture(t, Buffer.from('abc'));
  const directory = path.dirname(args.targetPath);
  const { size, mtimeMs, ctimeMs } = await fs.stat(directory);
  await assert.rejects(hashProjectAssetFile({ fs, targetPath: directory, expected: { size, mtimeMs, ctimeMs } }), /changed/);
});

test('Dropbox content hash matches independent multi-block calculation', async t => {
  const { ASSET_RANGE_MAX } = require('./project-asset-digest');
  const data = Buffer.alloc(ASSET_RANGE_MAX + 17, 0x4a);
  data[ASSET_RANGE_MAX] = 9;
  const args = await fixture(t, data);
  const blocks = [data.subarray(0, ASSET_RANGE_MAX), data.subarray(ASSET_RANGE_MAX)];
  const expected = createHash('sha256').update(Buffer.concat(blocks.map(block => createHash('sha256').update(block).digest()))).digest('hex');
  const result = await hashProjectAssetFile({ fs, ...args });
  assert.equal(result.dropboxContentHash, expected);
});

test('range reader returns exact bounded data and rejects invalid range or stale file', async t => {
  const { readProjectAssetRange, ASSET_RANGE_MAX } = require('./project-asset-digest');
  const data = Buffer.from('0123456789');
  const args = await fixture(t, data);
  assert.deepEqual(await readProjectAssetRange({ fs, ...args, offset: 3, length: 4 }), data.subarray(3, 7));
  for (const range of [{ offset: -1, length: 1 }, { offset: 9, length: 2 }, { offset: 0, length: ASSET_RANGE_MAX + 1 }]) {
    await assert.rejects(readProjectAssetRange({ fs, ...args, ...range }), /Invalid/);
  }
  await fs.appendFile(args.targetPath, 'x');
  await assert.rejects(readProjectAssetRange({ fs, ...args, offset: 0, length: 1 }), /changed/);
});
