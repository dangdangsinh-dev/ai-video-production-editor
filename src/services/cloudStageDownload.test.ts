import { test } from 'node:test';
import assert from 'node:assert/strict';
import { streamCloudAssetToStage } from './cloudStageDownload.ts';

test('downloads large response in bounded ordered chunks', async () => {
  const chunk = 4 * 1024 * 1024;
  const calls: number[][] = [];
  await streamCloudAssetToStage(new Response(new Uint8Array(chunk + 5)), chunk + 5, async (offset, data) => {
    calls.push([offset, data.byteLength]);
  });
  assert.deepEqual(calls, [[0, chunk], [chunk, 5]]);
});

test('short, excessive and failed sink downloads do not report success', async () => {
  await assert.rejects(streamCloudAssetToStage(new Response(new Uint8Array(2)), 3, async () => {}), /ended before/);
  await assert.rejects(streamCloudAssetToStage(new Response(new Uint8Array(4)), 3, async () => { throw new Error('unexpected write'); }), /exceeded/);
  await assert.rejects(streamCloudAssetToStage(new Response(new Uint8Array(3)), 3, async () => { throw new Error('disk full'); }), /disk full/);
});

test('resume requires precise range and sends absolute offsets', async () => {
  const calls: number[][] = [];
  await streamCloudAssetToStage(new Response(new Uint8Array(3), { status: 206, headers: { 'Content-Range': 'bytes 4-6/7' } }), 7,
    async (offset, data) => { calls.push([offset, data.byteLength]); }, 4);
  assert.deepEqual(calls, [[4, 3]]);
});
test('ignored, mismatched and short range cannot be appended as a valid complete response', async () => {
  let writes = 0;
  const append = async () => { writes++; };
  await assert.rejects(streamCloudAssetToStage(new Response(new Uint8Array(7)), 7, append, 4), /range was not honored/);
  await assert.rejects(streamCloudAssetToStage(new Response(new Uint8Array(3), { status: 206, headers: { 'Content-Range': 'bytes 3-5/7' } }), 7, append, 4), /range was not honored/);
  assert.equal(writes, 0);
  await assert.rejects(streamCloudAssetToStage(new Response(new Uint8Array(2), { status: 206, headers: { 'Content-Range': 'bytes 4-6/7' } }), 7, append, 4), /ended before/);
});
