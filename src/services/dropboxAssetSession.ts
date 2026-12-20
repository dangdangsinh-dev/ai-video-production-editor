export const DROPBOX_ASSET_CHUNK_BYTES = 4 * 1024 * 1024;
const MAX_SIZE = 2 ** 41 - DROPBOX_ASSET_CHUNK_BYTES;

/** Sequential session. A failed/ambiguous request aborts; no unsafe retry of an offset. */
export async function uploadDropboxAssetSession(
  path: string, accessToken: string, size: number, expectedContentHash: string,
  readChunk: (offset: number, length: number) => Promise<Uint8Array>,
  request: typeof fetch = fetch,
): Promise<void> {
  if (!Number.isSafeInteger(size) || size <= 0 || size > MAX_SIZE ||
      !/^[0-9a-f]{64}$/.test(expectedContentHash)) throw new Error('Invalid Dropbox asset session size or content hash.');
  const call = async (endpoint: string, args: Record<string, unknown>, data: ArrayBuffer) => {
    const response = await request(`https://content.dropboxapi.com/2/files/upload_session/${endpoint}`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Dropbox-API-Arg': JSON.stringify(args),
        'Content-Type': 'application/octet-stream',
      },
      body: data,
    });
    if (!response.ok) throw new Error(`Dropbox asset session ${endpoint} failed (${response.status}): ${await response.text().catch(() => '')}`);
    return response;
  };
  const empty = new ArrayBuffer(0);
  const started = await (await call('start', { close: false }, empty)).json();
  const sessionId = started?.session_id;
  if (typeof sessionId !== 'string' || !sessionId) throw new Error('Dropbox asset session ID missing.');
  let offset = 0;
  while (offset < size) {
    const length = Math.min(DROPBOX_ASSET_CHUNK_BYTES, size - offset);
    const data = await readChunk(offset, length);
    if (!(data instanceof Uint8Array) || data.byteLength !== length) throw new Error('Invalid Dropbox asset chunk length.');
    const body = data.buffer instanceof ArrayBuffer && data.byteOffset === 0 && data.byteLength === data.buffer.byteLength
      ? data.buffer : new Uint8Array(data).buffer;
    await call('append_v2', { cursor: { session_id: sessionId, offset }, close: false }, body);
    offset += length;
  }
  const finished = await (await call('finish', {
    cursor: { session_id: sessionId, offset },
    commit: { path, mode: 'add', autorename: false, mute: true, strict_conflict: true },
  }, empty)).json();
  if (finished?.size !== size || finished?.content_hash !== expectedContentHash) {
    throw new Error('Dropbox asset session finished with unexpected size or content hash. Manifest not published.');
  }
}
