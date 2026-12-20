export const DROPBOX_ASSET_CHUNK_BYTES = 4 * 1024 * 1024;
const MAX_APPEND_ATTEMPTS = 3;
const MAX_SIZE = 2 ** 41 - DROPBOX_ASSET_CHUNK_BYTES;

/** Sequential session with bounded replay of an identical cursor and payload after uncertain append responses. */
export async function uploadDropboxAssetSession(
  path: string, accessToken: string, size: number, expectedContentHash: string,
  readChunk: (offset: number, length: number) => Promise<Uint8Array>,
  request: typeof fetch = fetch,
): Promise<void> {
  if (!Number.isSafeInteger(size) || size <= 0 || size > MAX_SIZE ||
      !/^[0-9a-f]{64}$/.test(expectedContentHash)) throw new Error('Invalid Dropbox asset session size or content hash.');
  const send = (endpoint: string, args: Record<string, unknown>, data: ArrayBuffer) =>
    request(`https://content.dropboxapi.com/2/files/upload_session/${endpoint}`, {
      method: 'POST',
      redirect: 'error',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Dropbox-API-Arg': JSON.stringify(args),
        'Content-Type': 'application/octet-stream',
      },
      body: data,
    });
  const call = async (endpoint: string, args: Record<string, unknown>, data: ArrayBuffer) => {
    const response = await send(endpoint, args, data);
    if (!response.ok) throw new Error(`Dropbox asset session ${endpoint} failed (${response.status}): ${await response.text().catch(() => '')}`);
    return response;
  };
  // Dropbox rejects duplicate cursor offsets and reports the server's committed offset.
  // Never infer success from a conflict unless the exact same append was previously uncertain.
  async function append(sessionId: string, offset: number, body: ArrayBuffer): Promise<void> {
    const args = { cursor: { session_id: sessionId, offset }, close: false };
    let uncertain = false;
    for (let attempt = 0; attempt < MAX_APPEND_ATTEMPTS; attempt++) {
      let response: Response | undefined;
      try { response = await send('append_v2', args, body); }
      catch { /* The server may have accepted the request before the connection failed. */ }
      if (response?.ok) return;
      if (!response || response.status >= 500) {
        uncertain = true;
        await response?.body?.cancel().catch(() => {});
        if (attempt + 1 < MAX_APPEND_ATTEMPTS) {
          await new Promise(resolve => setTimeout(resolve, 100 * 2 ** attempt));
          continue;
        }
        throw new Error('Dropbox asset session append_v2 failed: retry limit reached after uncertain responses.');
      }
      if (response.status === 409) {
        const payload = await response.json().catch(() => null);
        const error = payload?.error;
        const correct = error?.['.tag'] === 'incorrect_offset' ? error.correct_offset : undefined;
        if (uncertain && Number.isSafeInteger(correct) && correct === offset + body.byteLength) return;
        throw new Error('Dropbox asset session append_v2 failed: unexpected server cursor or conflict.');
      }
      throw new Error(`Dropbox asset session append_v2 failed (${response.status}): ${await response.text().catch(() => '')}`);
    }
    throw new Error('Dropbox asset session append_v2 failed.');
  }
  const empty = new ArrayBuffer(0);
  const started = await (await call('start', { close: false }, empty)).json();
  const sessionId = started?.session_id;
  if (typeof sessionId !== 'string' || !sessionId) throw new Error('Dropbox asset session ID missing.');
  let offset = 0;
  while (offset < size) {
    const length = Math.min(DROPBOX_ASSET_CHUNK_BYTES, size - offset);
    const data = await readChunk(offset, length);
    if (!(data instanceof Uint8Array) || data.byteLength !== length) throw new Error('Invalid Dropbox asset chunk length.');
    // Own the bytes so a retry cannot observe modifications to the caller's buffer.
    const body = new Uint8Array(data).buffer;
    await append(sessionId, offset, body);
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
