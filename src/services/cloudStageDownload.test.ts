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
