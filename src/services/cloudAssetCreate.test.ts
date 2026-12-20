import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createDriveAsset, createDropboxAsset } from './cloudAssetCreate.ts';
const bytes = new Uint8Array([0, 255, 13, 10, 7]);
const sha = createHash('sha256').update(bytes).digest('hex');
const dropboxHash = createHash('sha256').update(createHash('sha256').update(bytes).digest()).digest('hex');
test('small Drive asset is created in one multipart request with exact bytes and parent', async () => {
  const id = await createDriveAsset('parent', 'video.bin', 'token', bytes.buffer, async (url, init) => {
    assert.match(String(url), /uploadType=multipart/);
    assert.equal(init?.method, 'POST');
    assert.equal(init?.redirect, 'error');
    const header = new Headers(init?.headers).get('Content-Type')!;
    const boundary = header.split('boundary=')[1];
    const raw = Buffer.from(await (init?.body as Blob).arrayBuffer());
    assert.ok(raw.includes(Buffer.from(JSON.stringify({ name: 'video.bin', parents: ['parent'], mimeType: 'application/octet-stream' }))));
    assert.ok(raw.includes(bytes));
    assert.ok(raw.toString('latin1').endsWith(`--${boundary}--\r\n`));
    return Response.json({ id: 'id', name: 'video.bin', parents: ['parent'], size: String(bytes.length), sha256Checksum: sha });
  });
  assert.equal(id, 'id');
});
test('small Dropbox asset has strict create-only mode and verifies expected content hash', async () => {
  await createDropboxAsset('/Snapshot/asset.bin', 'token', bytes.buffer, async (_url, init) => {
    const args = JSON.parse(new Headers(init?.headers).get('Dropbox-API-Arg')!);
    assert.deepEqual(args, { path: '/Snapshot/asset.bin', mode: 'add', strict_conflict: true, autorename: false, mute: true });
    assert.deepEqual(new Uint8Array(init?.body as ArrayBuffer), bytes);
    return Response.json({ path_lower: '/snapshot/asset.bin', size: bytes.length, content_hash: dropboxHash });
  });
});
test('small uploads fail closed on explicit conflicts or mismatched content', async () => {
  await assert.rejects(createDropboxAsset('/a', 'token', bytes.buffer, async () => new Response(null, { status: 409 })), /409/);
  await assert.rejects(createDropboxAsset('/a', 'token', bytes.buffer, async () => Response.json({ path_lower: '/a', size: bytes.length, content_hash: 'b'.repeat(64) })), /not confirmed/);
  await assert.rejects(createDriveAsset('parent', 'video.bin', 'token', bytes.buffer, async () =>
    Response.json({ id: 'id', name: 'video.bin', parents: ['other'], size: String(bytes.length), sha256Checksum: sha })), /not confirmed/);
});
