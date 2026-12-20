import { test } from 'node:test';
import assert from 'node:assert/strict';
import { uploadDriveAssetSession } from './driveAssetSession.ts';
const CHUNK = 4 * 1024 * 1024, size = CHUNK + 17, hash = 'a'.repeat(64);
const uri = 'https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id=test-session';
const start = () => new Response(null, { headers: { Location: uri } });
const incomplete = (end: number) => new Response(null, { status: 308, headers: end < 0 ? {} : { Range: `bytes=0-${end}` } });
const complete = (extra = {}) => Response.json({ id: 'asset-id', name: 'video.mp4', parents: ['folder'], size: String(size), sha256Checksum: hash, ...extra });
const upload = (request: typeof fetch, reads: number[][] = []) =>
  uploadDriveAssetSession('folder', 'video.mp4', 'token', size, hash, async (offset, length) => {
    reads.push([offset, length]);
    return new Uint8Array(length);
  }, request);

test('Drive resumable upload uses bounded chunk ranges and verifies final identity and SHA-256', async () => {
  const reads: number[][] = [], ranges: string[] = [];
  const id = await upload(async (url, init) => {
    const headers = new Headers(init?.headers);
    if (init?.method === 'POST') {
      assert.match(String(url), /uploadType=resumable/);
      assert.equal(headers.get('X-Upload-Content-Length'), String(size));
      return start();
    }
    assert.equal(String(url), uri);
    assert.equal(init?.redirect, 'error');
    const range = headers.get('Content-Range')!;
    ranges.push(range);
    return ranges.length === 1 ? incomplete(CHUNK - 1) : complete();
  }, reads);
  assert.equal(id, 'asset-id');
  assert.deepEqual(reads, [[0, CHUNK], [CHUNK, 17]]);
  assert.deepEqual(ranges, [`bytes 0-${CHUNK - 1}/${size}`, `bytes ${CHUNK}-${size - 1}/${size}`]);
});

test('after a lost response probe server offset and continue from acknowledged bytes', async () => {
  let chunks = 0;
  const reads: number[][] = [];
  await upload(async (_url, init) => {
    if (init?.method === 'POST') return start();
    const range = new Headers(init?.headers).get('Content-Range');
    if (range === `bytes */${size}`) return incomplete(CHUNK - 1);
    if (++chunks === 1) throw new Error('connection lost');
    assert.equal(range, `bytes ${CHUNK}-${size - 1}/${size}`);
    return complete();
  }, reads);
  assert.deepEqual(reads, [[0, CHUNK], [CHUNK, 17]]);
});

test('a partial acknowledgement resumes from exact reported byte', async () => {
  const reads: number[][] = [];
  let chunks = 0;
  await upload(async (_url, init) => {
    if (init?.method === 'POST') return start();
    if (++chunks === 1) return incomplete(CHUNK / 2 - 1);
    return complete();
  }, reads);
  assert.deepEqual(reads, [[0, CHUNK], [CHUNK / 2, CHUNK / 2 + 17]]);
});

test('lost final response can be confirmed by status probe with verified metadata', async () => {
  let chunks = 0;
  const id = await upload(async (_url, init) => {
    if (init?.method === 'POST') return start();
    if (new Headers(init?.headers).get('Content-Range') === `bytes */${size}`) return complete();
    if (++chunks === 1) return incomplete(CHUNK - 1);
    return new Response('unavailable', { status: 503 });
  });
  assert.equal(id, 'asset-id');
});

test('untrusted session URI never receives data or credentials', async () => {
  let calls = 0;
  for (const bad of ['https://evil.example/upload/drive/v3/files?upload_id=x', 'http://www.googleapis.com/upload/drive/v3/files?upload_id=x', 'https://www.googleapis.com/other?upload_id=x']) {
    await assert.rejects(upload(async () => { calls++; return new Response(null, { headers: { Location: bad } }); }), /Untrusted/);
  }
  assert.equal(calls, 3);
});

test('invalid acknowledgement and no-progress loops fail closed', async () => {
  await assert.rejects(upload(async (_url, init) => init?.method === 'POST' ? start() : incomplete(CHUNK)), /invalid or regressed/i);
  let chunks = 0;
  await assert.rejects(upload(async (_url, init) => {
    if (init?.method === 'POST') return start();
    chunks++;
    return incomplete(-1);
  }), /no progress/);
  assert.equal(chunks, 3);
});

test('missing or wrong checksum and wrong destination are rejected', async () => {
  for (const extra of [{ sha256Checksum: undefined }, { sha256Checksum: 'b'.repeat(64) }, { parents: ['other'] }, { size: '1' }]) {
    await assert.rejects(upload(async (_url, init) => init?.method === 'POST' ? start() : complete(extra)), /not confirmed/);
  }
});

test('recovery status retries are bounded, and expired sessions are not blindly restarted', async () => {
  let probes = 0;
  await assert.rejects(upload(async (_url, init) => {
    if (init?.method === 'POST') return start();
    if (new Headers(init?.headers).get('Content-Range') === `bytes */${size}`) probes++;
    return new Response(null, { status: 503 });
  }), /could not be recovered/);
  assert.equal(probes, 3);
  await assert.rejects(upload(async (_url, init) => init?.method === 'POST' ? start() : new Response(null, { status: 404 })), /404/);
});
