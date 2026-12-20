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
        if (endpoint === 'get_metadata') return new Response(null, { status: 403 });
        return new Response(null);
      }), new RegExp(failAt + ' failed'));
    assert.equal(calls.filter(call => call === failAt).length, 1);
  }
});

const metadata = (overrides: Record<string, unknown> = {}) => ({
  '.tag': 'file', path_lower: path, id: 'id:asset', rev: '123456789', size: 3, content_hash: hash, ...overrides,
});

test('lost finish response is recovered via exact verified destination without a second commit', async () => {
  for (const failure of ['network', '503', 'invalid-json']) {
    const calls: string[] = [];
    await uploadDropboxAssetSession(path, 'token', 3, hash, async () => new Uint8Array(3),
      async (url, init) => {
        const endpoint = String(url).split('/').pop()!;
        calls.push(endpoint);
        if (endpoint === 'start') return Response.json({ session_id: 's' });
        if (endpoint === 'finish') {
          if (failure === 'network') throw new TypeError('connection reset after commit');
          if (failure === 'invalid-json') return new Response('invalid json');
          return new Response(null, { status: 503 });
        }
        if (endpoint === 'get_metadata') {
          assert.equal(url, 'https://api.dropboxapi.com/2/files/get_metadata');
          assert.equal(init?.redirect, 'error');
          assert.equal(init?.method, 'POST');
          assert.deepEqual(JSON.parse(init?.body as string), { path, include_deleted: false });
          assert.equal(new Headers(init?.headers).get('Authorization'), 'Bearer token');
          return Response.json(metadata());
        }
        return new Response(null);
      });
    assert.deepEqual(calls, ['start', 'append_v2', 'finish', 'get_metadata']);
  }
});

test('ambiguous commit rejects metadata with wrong identity, path, size, hash or revision', async () => {
  for (const overrides of [
    { '.tag': 'folder' }, { path_lower: '/different/path' }, { size: 4 },
    { content_hash: 'b'.repeat(64) }, { id: '' }, { rev: '' },
  ]) {
    let finishCalls = 0, probes = 0;
    await assert.rejects(uploadDropboxAssetSession(path, 'token', 3, hash, async () => new Uint8Array(3),
      async url => {
        const endpoint = String(url).split('/').pop()!;
        if (endpoint === 'start') return Response.json({ session_id: 's' });
        if (endpoint === 'finish') { finishCalls++; return new Response(null, { status: 502 }); }
        if (endpoint === 'get_metadata') { probes++; return Response.json(metadata(overrides)); }
        return new Response(null);
      }), /remote identity, size or content hash not confirmed/);
    assert.equal(finishCalls, 1);
    assert.equal(probes, 1);
  }
});

test('read-only confirmation is bounded; missing files or transient errors never trigger another finish', async () => {
  for (const recover of [true, false]) {
    let probes = 0, finishes = 0;
    const upload = uploadDropboxAssetSession(path, 'token', 3, hash, async () => new Uint8Array(3),
      async url => {
        const endpoint = String(url).split('/').pop()!;
        if (endpoint === 'start') return Response.json({ session_id: 's' });
        if (endpoint === 'finish') { finishes++; return new Response(null, { status: 503 }); }
        if (endpoint === 'get_metadata') {
          probes++;
          if (recover && probes === 3) return Response.json(metadata());
          return probes === 1 ? new Response(null, { status: 503 }) :
            Response.json({ error: { '.tag': 'path', path: { '.tag': 'not_found' } } }, { status: 409 });
        }
        return new Response(null);
      });
    if (recover) await upload; else await assert.rejects(upload, /remote commit could not be confirmed/);
    assert.equal(probes, 3);
    assert.equal(finishes, 1);
  }
});

test('explicit finish conflict or wrong checksum is never overridden with a metadata probe', async () => {
  for (const status of [409, 200]) {
    let probes = 0;
    await assert.rejects(uploadDropboxAssetSession(path, 'token', 3, hash, async () => new Uint8Array(3),
      async url => {
        const endpoint = String(url).split('/').pop()!;
        if (endpoint === 'start') return Response.json({ session_id: 's' });
        if (endpoint === 'finish') return Response.json(metadata({ content_hash: 'b'.repeat(64) }), { status });
        if (endpoint === 'get_metadata') { probes++; return Response.json(metadata()); }
        return new Response(null);
      }), /finish/);
    assert.equal(probes, 0);
  }
});

test('restart resumes durable Dropbox cursor and accepts exactly one lost acknowledgement', async () => {
  const reads: number[][] = [], calls: string[] = [], offsets: number[] = [];
  let value: import('./dropboxAssetSession.ts').DropboxSessionState | null = { sessionId: 's', offset: CHUNK, finishing: false };
  await uploadDropboxAssetSession(path, 'token', size, hash, async (offset, length) => {
    reads.push([offset, length]); return new Uint8Array(length);
  }, async (url, init) => {
    const endpoint = String(url).split('/').pop()!;
    calls.push(endpoint);
    const args = JSON.parse(new Headers(init?.headers).get('Dropbox-API-Arg')!);
    offsets.push(args.cursor.offset);
    if (endpoint === 'finish') {
      assert.equal(value?.finishing, true);
      return Response.json({ size, content_hash: hash });
    }
    if (args.cursor.offset === CHUNK) return offsetError(CHUNK * 2);
    return new Response(null);
  }, { load: async () => value, save: async (_binding, next) => { value = next; } });
  assert.deepEqual(reads, [[CHUNK, CHUNK], [CHUNK * 2, 17]]);
  assert.deepEqual(calls, ['append_v2', 'append_v2', 'finish']);
  assert.deepEqual(offsets, [CHUNK, CHUNK * 2, size]);
  assert.equal(value, null);
});
test('checkpoint is saved before first byte and after each acknowledged append', async () => {
  let value: import('./dropboxAssetSession.ts').DropboxSessionState | null = null;
  let reads = 0;
  await assert.rejects(uploadDropboxAssetSession(path, 'token', size, hash, async (offset, length) => {
    assert.equal(value?.offset, offset);
    if (++reads === 2) throw new Error('simulated restart');
    return new Uint8Array(length);
  }, async url => String(url).endsWith('/start') ? Response.json({ session_id: 's' }) : new Response(null),
  { load: async () => value, save: async (_binding, next) => { value = next; } }), /simulated restart/);
  assert.deepEqual(value, { sessionId: 's', offset: CHUNK, finishing: false });
});
test('persisted finishing marker confirms metadata without a second finish', async () => {
  const calls: string[] = [];
  let cleared = false;
  await uploadDropboxAssetSession(path, 'token', 3, hash, async () => { throw new Error('unexpected read'); },
    async url => { calls.push(String(url)); return Response.json(metadata()); }, {
      load: async () => ({ sessionId: 's', offset: 3, finishing: true }),
      save: async (_binding, value) => { assert.equal(value, null); cleared = true; },
    });
  assert.deepEqual(calls, ['https://api.dropboxapi.com/2/files/get_metadata']);
  assert.equal(cleared, true);
});
test('expired resumed session clears checkpoint and stops without creating another session', async () => {
  let calls = 0, cleared = false;
  await assert.rejects(uploadDropboxAssetSession(path, 'token', size, hash, async (_offset, length) => new Uint8Array(length),
    async url => { calls++; assert.ok(String(url).endsWith('/append_v2')); return Response.json({ error: { '.tag': 'not_found' } }, { status: 409 }); },
    { load: async () => ({ sessionId: 's', offset: CHUNK, finishing: false }), save: async (_binding, value) => { assert.equal(value, null); cleared = true; } }), /expired or closed/);
  assert.equal(calls, 1);
  assert.equal(cleared, true);
});
