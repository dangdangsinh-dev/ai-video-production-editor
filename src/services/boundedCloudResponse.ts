/** Limit decoded response bytes before building a contiguous buffer. */
export async function readBoundedCloudResponse(response: Response, maxBytes?: number): Promise<ArrayBuffer> {
  if (maxBytes === undefined) return response.arrayBuffer();
  if (!Number.isSafeInteger(maxBytes) || maxBytes < 0) throw new Error('Invalid cloud download buffer budget.');
  const fail = () => new Error('Cloud asset exceeds the remaining safe restore buffer budget.');
  const length = response.headers.get('Content-Length');
  if (length !== null && /^\d+$/.test(length) && Number(length) > maxBytes) {
    await response.body?.cancel().catch(() => {});
    throw fail();
  }
  if (!response.body) return new ArrayBuffer(0);
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value.byteLength > maxBytes - total) throw fail();
      chunks.push(value);
      total += value.byteLength;
    }
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally { reader.releaseLock(); }
  const output = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) { output.set(chunk, offset); offset += chunk.byteLength; }
  return output.buffer;
}
