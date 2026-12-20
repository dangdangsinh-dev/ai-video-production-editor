import { test } from 'node:test';
import assert from 'node:assert/strict';
import { downloadDropboxProjectManifest, uploadDropboxProjectManifest } from './dropboxProjectManifest.ts';

const path = '/project/project.json';
const stamp = '2026-12-20T12:00:00Z';
const meta = (rev: string) => ({ rev, server_modified: stamp });

test('first upload uses strict create-only mode, later upload uses exact expected revision', async () => {
  const calls: unknown[] = [];
  const request: typeof fetch = async (_url, init) => {
    const headers = new Headers(init?.headers);
    calls.push(JSON.parse(headers.get('Dropbox-API-Arg')!));
    return Response.json(meta('new-rev'));
  };
  await uploadDropboxProjectManifest(path, 'token', '{}', undefined, request);
  const updated = await uploadDropboxProjectManifest(path, 'token', '{}', 'known-rev', request);
  assert.deepEqual(calls, [
    { path, mode: 'add', autorename: false, mute: true, strict_conflict: true },
    { path, mode: { '.tag': 'update', update: 'known-rev' }, autorename: false, mute: true, strict_conflict: true },
  ]);
  assert.equal(updated.rev, 'new-rev');
});

test('two writers with the same baseline cannot overwrite one another', async () => {
  let current = 'base-rev';
  let content = 'base';
  let calls = 0;
  const request: typeof fetch = async (_url, init) => {
    calls++;
    const args = JSON.parse(new Headers(init?.headers).get('Dropbox-API-Arg')!);
    assert.equal(args.strict_conflict, true);
    assert.equal(args.autorename, false);
    if (args.mode.update !== current) return new Response('path/conflict/file', { status: 409 });
    current = 'next-rev';
    content = String(init?.body);
    return Response.json(meta(current));
  };
  await uploadDropboxProjectManifest(path, 'token', 'writer-one', 'base-rev', request);
  await assert.rejects(uploadDropboxProjectManifest(path, 'token', 'writer-two', 'base-rev', request), /Pull or review/);
  assert.equal(content, 'writer-one');
  assert.equal(calls, 2);
});

test('invalid known revision is rejected without sending a request', async () => {
  await assert.rejects(uploadDropboxProjectManifest(path, 'token', '{}', '', async () => {
    throw new Error('unexpected network request');
  }), /Invalid local Dropbox revision/);
});

test('download uses metadata from the same response as the manifest body', async () => {
  let calls = 0;
  const result = await downloadDropboxProjectManifest(path, 'token', async () => {
    calls++;
    return new Response('{"title":"snapshot A"}', {
      headers: { 'Dropbox-API-Result': JSON.stringify(meta('rev-A')) },
    });
  });
  assert.equal(calls, 1);
  assert.equal(result.content, '{"title":"snapshot A"}');
  assert.equal(result.meta.rev, 'rev-A');
});

test('download rejects missing, malformed, or invalid response metadata', async () => {
  for (const header of [null, '{broken', '{}', JSON.stringify(meta(''))]) {
    const request: typeof fetch = async () => new Response('{}', {
      headers: header === null ? {} : { 'Dropbox-API-Result': header },
    });
    await assert.rejects(downloadDropboxProjectManifest(path, 'token', request), /metadata/);
  }
});

test('unverified upload response is not accepted as a successful baseline', async () => {
  await assert.rejects(uploadDropboxProjectManifest(path, 'token', '{}', undefined,
    async () => Response.json({ rev: 'new-rev' })), /metadata is invalid/);
});
