import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readBoundedCloudResponse } from './boundedCloudResponse.ts';

test('bounded reader rejects an oversized declared length before reading', async () => {
  let cancelled = false;
  const stream = new ReadableStream<Uint8Array>({ cancel() { cancelled = true; } });
  await assert.rejects(readBoundedCloudResponse(new Response(stream, { headers: { 'Content-Length': '20' } }), 10), /budget/);
  assert.equal(cancelled, true);
});

test('bounded reader checks actual bytes when content length is absent', async () => {
  let cancelled = false;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) { controller.enqueue(new Uint8Array(4)); controller.enqueue(new Uint8Array(4)); },
    cancel() { cancelled = true; },
  });
  await assert.rejects(readBoundedCloudResponse(new Response(stream), 6), /budget/);
  assert.equal(cancelled, true);
});

test('bounded reader returns correct bytes across chunks at the exact limit', async () => {
  const stream = new ReadableStream<Uint8Array>({
    start(controller) { controller.enqueue(new Uint8Array([1, 2])); controller.enqueue(new Uint8Array([3])); controller.close(); },
  });
  assert.deepEqual([...new Uint8Array(await readBoundedCloudResponse(new Response(stream), 3))], [1, 2, 3]);
});
