import { test } from 'node:test';
import assert from 'node:assert/strict';
import { uploadDriveProjectManifest, downloadDriveProjectManifest, selectUniqueDriveFileId } from './driveProjectManifest.ts';

const folder = 'folder-1', file = 'file-1';
const metadata = (version: string, extra = {}) => ({
  id: file, name: 'project.json', parents: [folder], trashed: false,
  modifiedTime: '2026-12-20T12:00:00Z', version, ...extra,
});
const baseline = { remoteFileId: file, remoteDriveVersion: '10' };

test('existing manifest without a verified version is not overwritten', async () => {
  await assert.rejects(uploadDriveProjectManifest(folder, file, { remoteFileId: file }, 'token', '{}',
    async () => { throw new Error('unexpected network request'); }), /Pull before uploading/);
});

test('a stale version stops the write before PATCH', async () => {
  let calls = 0;
  await assert.rejects(uploadDriveProjectManifest(folder, file, baseline, 'token', '{}', async (_url, init) => {
    calls++;
    assert.notEqual(init?.method, 'PATCH');
    return Response.json(metadata('11'));
  }), /changed since the last sync/);
  assert.equal(calls, 1);
});

test('verified existing version permits PATCH and returns published version', async () => {
  const methods: string[] = [];
  const result = await uploadDriveProjectManifest(folder, file, baseline, 'token', '{"title":"updated"}', async (_url, init) => {
    methods.push(init?.method ?? 'GET');
    if (init?.method === 'PATCH') {
      assert.equal(init.body, '{"title":"updated"}');
      return Response.json(metadata('11'));
    }
    return Response.json(metadata('10'));
  });
  assert.deepEqual(methods, ['GET', 'PATCH']);
  assert.equal(result.version, '11');
});

test('first creation sends content and file metadata in a single multipart request', async () => {
  let calls = 0;
  const result = await uploadDriveProjectManifest(folder, null, {}, 'token', '{"title":"new"}', async (url, init) => {
    calls++;
    assert.match(String(url), /uploadType=multipart/);
    assert.equal(init?.method, 'POST');
    const header = new Headers(init?.headers).get('Content-Type')!;
    const boundary = header.split('boundary=')[1];
    const body = String(init?.body);
    assert.match(header, /^multipart\/related/);
    assert.ok(body.startsWith('--' + boundary + '\r\n'));
    assert.ok(body.includes(JSON.stringify({ name: 'project.json', mimeType: 'application/json', parents: [folder] })));
    assert.ok(body.includes('{"title":"new"}'));
    assert.ok(body.endsWith('--' + boundary + '--\r\n'));
    return Response.json(metadata('1'));
  });
  assert.equal(calls, 1);
  assert.equal(result.id, file);
});

test('failed multipart creation does not retry or create a placeholder', async () => {
  let calls = 0;
  await assert.rejects(uploadDriveProjectManifest(folder, null, {}, 'token', '{}', async () => {
    calls++;
    return new Response('network failure', { status: 503 });
  }), /create failed/);
  assert.equal(calls, 1);
});

test('metadata must refer to the correct live file and folder', async () => {
  for (const extra of [{ trashed: true }, { parents: ['different'] }, { id: 'different' }, { version: null }]) {
    await assert.rejects(uploadDriveProjectManifest(folder, file, baseline, 'token', '{}',
      async () => Response.json(metadata('10', extra))), /file identity is invalid/);
  }
});

test('download rejects content if version changes during transfer', async () => {
  let calls = 0;
  await assert.rejects(downloadDriveProjectManifest(file, folder, 'token', async () => {
    calls++;
    return calls === 2 ? new Response('{"title":"old"}') : Response.json(metadata(calls === 1 ? '10' : '11'));
  }), /changed during download/);
  assert.equal(calls, 3);
});

test('download accepts matching before/after versions', async () => {
  const result = await downloadDriveProjectManifest(file, folder, 'token', async url =>
    String(url).includes('alt=media') ? new Response('{}') : Response.json(metadata('10')));
  assert.equal(result.content, '{}');
  assert.equal(result.meta.version, '10');
});

test('ambiguous and incomplete listings fail closed', () => {
  for (const listing of [{ files: [{ id: 'a' }, { id: 'b' }] }, { files: [], nextPageToken: 'next' }, { files: [], incompleteSearch: true }, { files: [{}] }]) {
    assert.throws(() => selectUniqueDriveFileId(listing, 'project.json'), /Google Drive/);
  }
  assert.equal(selectUniqueDriveFileId({ files: [] }, 'project.json'), null);
  assert.equal(selectUniqueDriveFileId({ files: [{ id: 'a' }] }, 'project.json'), 'a');
});
