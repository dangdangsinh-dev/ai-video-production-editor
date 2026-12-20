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
  const finishArgs = {
    cursor: { session_id: sessionId, offset },
    commit: { path, mode: 'add', autorename: false, mute: true, strict_conflict: true },
  };
  // A lost finish response is not evidence that the file was committed.
  // Never resend finish or overwrite the destination: inspect only its metadata.
  async function confirmCommittedAsset(): Promise<void> {
    for (let attempt = 0; attempt < MAX_APPEND_ATTEMPTS; attempt++) {
      let response: Response | undefined;
      try {
        response = await request('https://api.dropboxapi.com/2/files/get_metadata', {
          method: 'POST', redirect: 'error',
          headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
          body: JSON.stringify({ path, include_deleted: false }),
        });
      } catch { /* Read-only probe may be retried. */ }
      if (response?.ok) {
        const metadata = await response.json().catch(() => null);
        if (metadata?.['.tag'] === 'file' && metadata.path_lower === path.toLowerCase() &&
            typeof metadata.id === 'string' && metadata.id && typeof metadata.rev === 'string' && metadata.rev &&
            metadata.size === size && metadata.content_hash === expectedContentHash) return;
        throw new Error('Dropbox asset session finish failed: remote identity, size or content hash not confirmed. Manifest not published.');
      }
      let retryable = !response || response.status >= 500;
      if (response?.status === 409) {
        const payload = await response.json().catch(() => null);
        retryable = payload?.error?.['.tag'] === 'path' && payload.error.path?.['.tag'] === 'not_found';
      } else {
        await response?.body?.cancel().catch(() => {});
      }
      if (!retryable || attempt + 1 === MAX_APPEND_ATTEMPTS) break;
      await new Promise(resolve => setTimeout(resolve, 100 * 2 ** attempt));
    }
    throw new Error('Dropbox asset session finish failed: remote commit could not be confirmed. Manifest not published.');
  }
  let finishResponse: Response | undefined;
  try { finishResponse = await send('finish', finishArgs, empty); }
  catch { /* Commit may already have succeeded. Confirm using the exact destination. */ }
  if (!finishResponse || finishResponse.status >= 500) {
    await finishResponse?.body?.cancel().catch(() => {});
    return confirmCommittedAsset();
  }
  if (!finishResponse.ok) {
    throw new Error(`Dropbox asset session finish failed (${finishResponse.status}): ${await finishResponse.text().catch(() => '')}`);
  }
  let finished;
  try { finished = await finishResponse.json(); }
  catch { return confirmCommittedAsset(); }
  if (finished?.size !== size || finished?.content_hash !== expectedContentHash ||
      (finished.path_lower !== undefined && finished.path_lower !== path.toLowerCase())) {
    throw new Error('Dropbox asset session finished with unexpected size or content hash or destination. Manifest not published.');
  }
}
