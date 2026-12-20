const CHUNK = 4 * 1024 * 1024;

/** Forward decoded cloud response bytes sequentially to a bounded desktop sink. */
export async function streamCloudAssetToStage(
  response: Response, expectedSize: number, append: (offset: number, data: Uint8Array) => Promise<void>, startOffset = 0,
): Promise<void> {
  if (!Number.isSafeInteger(expectedSize) || expectedSize < 0) throw new Error('Invalid expected cloud asset size.');
  if (!Number.isSafeInteger(startOffset) || startOffset < 0 || (startOffset > 0 && startOffset >= expectedSize)) throw new Error('Invalid cloud checkpoint offset.');
  if (startOffset > 0 && (response.status !== 206 ||
      response.headers.get('Content-Range') !== `bytes ${startOffset}-${expectedSize - 1}/${expectedSize}`)) {
    await response.body?.cancel().catch(() => {});
    throw new Error('Cloud asset range was not honored.');
  }
  if (!response.ok) throw new Error(`Cloud asset download failed (${response.status}).`);
  if (!response.body) {
    if (expectedSize !== 0) throw new Error('Cloud asset response body is missing.');
    return;
  }
  const reader = response.body.getReader();
  let offset = startOffset;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value.byteLength > expectedSize - offset) throw new Error('Cloud asset exceeded its declared size.');
      for (let start = 0; start < value.byteLength; start += CHUNK) {
        const part = new Uint8Array(value.subarray(start, Math.min(start + CHUNK, value.byteLength)));
        await append(offset, part);
        offset += part.byteLength;
      }
    }
    if (offset !== expectedSize) throw new Error('Cloud asset ended before its declared size.');
  } catch (error) {
    await reader.cancel().catch(() => {});
    throw error;
  } finally { reader.releaseLock(); }
}
