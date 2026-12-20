import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DROPBOX_ASSET_CHUNK_BYTES as CHUNK, uploadDropboxAssetSession } from './dropboxAssetSession.ts';
const hash = 'a'.repeat(64), path = '/snapshot/media/video.mp4', size = CHUNK * 2 + 17;

test('sequential Dropbox session uses exact cursor offsets, bounded chunks and strict create-only commit', async () => {
  const calls: Array<{ endpoint: string; args: any; size: number }> = [];
  const reads: number[][] = [];
  const request: typeof fetch = async (url, init) => {
    const endpoint = String(url).split('/').pop()!;
    const args = JSON.parse(new Headers(init?.headers).get('Dropbox-API-Arg')!);
    calls.push({ endpoint, args, size: (init?.body as ArrayBuffer).byteLength });
    return endpoint === 'start' ? Response.json({ session_id: 'session' }) :
      endpoint === 'finish' ? Response.json({ size, content_hash: hash }) : new Response(null);
  };
  await uploadDropboxAssetSession(path, 'token', size, hash, async (offset, length) => {
    reads.push([offset, length]);
    return new Uint8Array(length);
  }, request);
  assert.deepEqual(reads, [[0, CHUNK], [CHUNK, CHUNK], [CHUNK * 2, 17]]);
  assert.deepEqual(calls.map(c => [c.endpoint, c.args.cursor?.offset, c.size]), [
    ['start', undefined, 0], ['append_v2', 0, CHUNK], ['append_v2', CHUNK, CHUNK],
    ['append_v2', CHUNK * 2, 17], ['finish', size, 0],
  ]);
  assert.deepEqual(calls.at(-1)!.args.commit, { path, mode: 'add', autorename: false, mute: true, strict_conflict: true });
});

test('network failure aborts before finish and does not replay a possibly accepted offset', async () => {
  const calls: string[] = [];
  await assert.rejects(uploadDropboxAssetSession(path, 'token', size, hash, async (_offset, length) => new Uint8Array(length),
    async url => {
      const endpoint = String(url).split('/').pop()!;
      calls.push(endpoint);
      return endpoint === 'start' ? Response.json({ session_id: 's' }) : new Response('lost connection', { status: 503 });
    }), /append_v2 failed/);
  assert.deepEqual(calls, ['start', 'append_v2']);
});

test('short read and mismatched server hash fail closed', async () => {
  let finished = false;
  const request: typeof fetch = async url => {
    const endpoint = String(url).split('/').pop()!;
    if (endpoint === 'start') return Response.json({ session_id: 's' });
    if (endpoint === 'finish') { finished = true; return Response.json({ size: 1, content_hash: 'b'.repeat(64) }); }
    return new Response(null);
  };
  await assert.rejects(uploadDropboxAssetSession(path, 'token', 1, hash, async () => new Uint8Array(0), request), /chunk length/);
  assert.equal(finished, false);
  await assert.rejects(uploadDropboxAssetSession(path, 'token', 1, hash, async () => new Uint8Array(1), request), /unexpected size or content hash/);
  assert.equal(finished, true);
});
