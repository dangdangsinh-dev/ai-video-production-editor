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

test('persistent uncertain failure stops after bounded replays and never commits', async () => {
  const calls: string[] = [];
  await assert.rejects(uploadDropboxAssetSession(path, 'token', size, hash, async (_offset, length) => new Uint8Array(length),
    async url => {
      const endpoint = String(url).split('/').pop()!;
      calls.push(endpoint);
      return endpoint === 'start' ? Response.json({ session_id: 's' }) : new Response('lost connection', { status: 503 });
    }), /append_v2 failed/);
  assert.deepEqual(calls, ['start', 'append_v2', 'append_v2', 'append_v2']);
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

const offsetError = (correct_offset: unknown) => Response.json({
  error: { '.tag': 'incorrect_offset', correct_offset },
}, { status: 409 });

test('lost acknowledgement reconciles exact server cursor without rereading or duplicating data', async () => {
  const reads: number[][] = [], offsets: number[] = [];
  let committed = 0, appendCalls = 0;
  let source: Uint8Array;
  await uploadDropboxAssetSession(path, 'token', CHUNK + 1, hash, async (offset, length) => {
    reads.push([offset, length]); source = new Uint8Array(length).fill(17); return source;
  }, async (url, init) => {
    const endpoint = String(url).split('/').pop()!;
    const args = JSON.parse(new Headers(init?.headers).get('Dropbox-API-Arg')!);
    assert.equal(init?.redirect, 'error');
    if (endpoint === 'start') return Response.json({ session_id: 's' });
    if (endpoint === 'finish') {
      assert.equal(args.cursor.offset, committed);
      return Response.json({ size: CHUNK + 1, content_hash: hash });
    }
    const data = new Uint8Array(init?.body as ArrayBuffer);
    offsets.push(args.cursor.offset);
    assert.equal(data[0], 17);
    if (++appendCalls === 1) {
      committed += data.byteLength;
      source!.fill(99); // Original caller buffer changed; retry must retain its own bytes.
      throw new TypeError('connection reset after acceptance');
    }
    if (args.cursor.offset !== committed) return offsetError(committed);
    committed += data.byteLength;
    return new Response(null);
  });
  assert.equal(committed, CHUNK + 1);
  assert.deepEqual(reads, [[0, CHUNK], [CHUNK, 1]]);
  assert.deepEqual(offsets, [0, 0, CHUNK]);
});

test('server did not accept first request: retries unchanged cursor and finishes', async () => {
  let tries = 0, reads = 0;
  await uploadDropboxAssetSession(path, 'token', 3, hash, async () => {
    reads++; return new Uint8Array([5, 6, 7]);
  }, async (url, init) => {
    const endpoint = String(url).split('/').pop()!;
    if (endpoint === 'start') return Response.json({ session_id: 's' });
    if (endpoint === 'finish') return Response.json({ size: 3, content_hash: hash });
    assert.equal(JSON.parse(new Headers(init?.headers).get('Dropbox-API-Arg')!).cursor.offset, 0);
    assert.deepEqual(Array.from(new Uint8Array(init?.body as ArrayBuffer)), [5, 6, 7]);
    return ++tries === 1 ? new Response(null, { status: 502 }) : new Response(null);
  });
  assert.equal(tries, 2);
  assert.equal(reads, 1);
});

test('unexplained or inconsistent offsets fail closed even after uncertainty', async () => {
  for (const [uncertain, correct] of [[false, 3], [true, 0], [true, 2], [true, 4], [true, '3'], [true, null]] as const) {
    let calls = 0, finish = false;
    await assert.rejects(uploadDropboxAssetSession(path, 'token', 3, hash, async () => new Uint8Array(3),
      async url => {
        const endpoint = String(url).split('/').pop()!;
        if (endpoint === 'start') return Response.json({ session_id: 's' });
        if (endpoint === 'finish') { finish = true; return Response.json({ size: 3, content_hash: hash }); }
        if (++calls === 1 && uncertain) return new Response(null, { status: 503 });
        return offsetError(correct);
      }), /unexpected server cursor or conflict/);
    assert.equal(finish, false);
    assert.equal(calls, uncertain ? 2 : 1);
  }
});

test('authorization failure and ambiguous finish are not retried blindly', async () => {
  for (const failAt of ['append_v2', 'finish']) {
    const calls: string[] = [];
    await assert.rejects(uploadDropboxAssetSession(path, 'token', 3, hash, async () => new Uint8Array(3),
      async url => {
        const endpoint = String(url).split('/').pop()!;
        calls.push(endpoint);
        if (endpoint === 'start') return Response.json({ session_id: 's' });
        if (endpoint === failAt) return new Response(null, { status: endpoint === 'finish' ? 503 : 401 });
        return new Response(null);
      }), new RegExp(failAt + ' failed'));
    assert.equal(calls.filter(call => call === failAt).length, 1);
  }
});
