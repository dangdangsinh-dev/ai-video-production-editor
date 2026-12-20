const CHUNK = 4 * 1024 * 1024;
const FIELDS = 'id,name,parents,size,sha256Checksum';
const MAX_RECOVERY = 3;

function validateSessionUri(location: string | null): string {
  if (!location) throw new Error('Google Drive resumable upload session URI missing.');
  let uri: URL;
  try { uri = new URL(location); } catch { throw new Error('Invalid Google Drive upload session URI.'); }
  if (uri.protocol !== 'https:' || !['www.googleapis.com', 'upload.googleapis.com'].includes(uri.hostname) ||
      uri.port || uri.username || uri.password || uri.hash ||
      uri.pathname !== '/upload/drive/v3/files' || !uri.searchParams.get('upload_id')) {
    throw new Error('Untrusted Google Drive upload session URI.');
  }
  return uri.href;
}

function nextOffset(response: Response, offset: number, maxOffset: number): number {
  const range = response.headers.get('Range');
  const match = range === null ? null : /^bytes=0-(\d+)$/.exec(range);
  const next = range === null ? 0 : match ? Number(match[1]) + 1 : NaN;
  if (!Number.isSafeInteger(next) || next < offset || next > maxOffset) {
    throw new Error('Invalid or regressed Google Drive upload offset.');
  }
  return next;
}

export type DriveSessionCheckpoint = {
  load: (binding: string) => Promise<string | null>;
  save: (binding: string, uri: string | null) => Promise<void>;
};

/** Bounded upload with status probes after uncertain chunk responses. */
export async function uploadDriveAssetSession(
  folderId: string, fileName: string, accessToken: string, size: number, expectedSha256: string,
  readChunk: (offset: number, length: number) => Promise<Uint8Array>,
  request: typeof fetch = fetch,
  checkpoint?: DriveSessionCheckpoint,
): Promise<string> {
  if (!folderId || !fileName || !Number.isSafeInteger(size) || size <= 0 ||
      !/^[0-9a-f]{64}$/.test(expectedSha256)) throw new Error('Invalid Drive asset size, identity or checksum.');
  const auth = { Authorization: `Bearer ${accessToken}` };
  const binding = JSON.stringify([folderId, fileName, size, expectedSha256]);
  const savedUri = await checkpoint?.load(binding);
  let uri: string;
  if (savedUri) {
    uri = validateSessionUri(savedUri);
  } else {
    const started = await request(`https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=${FIELDS}`, {
      method: 'POST',
      redirect: 'error',
      headers: {
        ...auth, 'Content-Type': 'application/json; charset=UTF-8',
        'X-Upload-Content-Type': 'application/octet-stream',
        'X-Upload-Content-Length': String(size),
      },
      body: JSON.stringify({ name: fileName, parents: [folderId], mimeType: 'application/octet-stream' }),
    });
    if (!started.ok) throw new Error(`Google Drive asset session start failed (${started.status}).`);
    uri = validateSessionUri(started.headers.get('Location'));
    await checkpoint?.save(binding, uri);
  }
  const put = (range: string, data: ArrayBuffer) => request(uri, {
    method: 'PUT', redirect: 'error',
    headers: { ...auth, 'Content-Type': 'application/octet-stream', 'Content-Range': range },
    body: data,
  });

  async function probe(): Promise<Response> {
    for (let attempt = 0; attempt < MAX_RECOVERY; attempt++) {
      let response: Response;
      try { response = await put(`bytes */${size}`, new ArrayBuffer(0)); }
      catch { continue; }
      if (response.status < 500) return response;
      await response.body?.cancel().catch(() => {});
    }
    throw new Error('Google Drive upload status could not be recovered.');
  }

  async function complete(response: Response): Promise<string> {
    const result = await response.json();
    if (typeof result?.id !== 'string' || !result.id || result.name !== fileName ||
        !Array.isArray(result.parents) || !result.parents.includes(folderId) ||
        result.size !== String(size) || result.sha256Checksum !== expectedSha256) {
      throw new Error('Google Drive asset identity, size or SHA-256 was not confirmed. Manifest not published.');
    }
    await checkpoint?.save(binding, null);
    return result.id;
  }
  async function rejectStatus(response: Response): Promise<never> {
    if (response.status === 404 || response.status === 410) {
      await checkpoint?.save(binding, null);
      // A new project-level probe must verify absence before any new session is created.
      throw new Error(`Google Drive asset session expired (${response.status}); retry upload after checking remote asset.`);
    }
    throw new Error(`Google Drive asset session failed (${response.status}).`);
  }
  let offset = 0;
  if (savedUri) {
    const status = await probe();
    if (status.status === 200 || status.status === 201) return complete(status);
    if (status.status !== 308) return rejectStatus(status);
    offset = nextOffset(status, 0, size);
  }
  let stalls = 0;
  while (offset < size) {
    const length = Math.min(CHUNK, size - offset);
    const data = await readChunk(offset, length);
    if (!(data instanceof Uint8Array) || data.byteLength !== length) throw new Error('Invalid Drive asset chunk length.');
    const body = data.buffer instanceof ArrayBuffer && data.byteOffset === 0 && data.byteLength === data.buffer.byteLength
      ? data.buffer : new Uint8Array(data).buffer;
    let response: Response | undefined;
    try { response = await put(`bytes ${offset}-${offset + length - 1}/${size}`, body); }
    catch { /* The server may have received some bytes. Probe before retrying. */ }
    if (!response || response.status >= 500) {
      await response?.body?.cancel().catch(() => {});
      response = await probe();
    }
    if (response.status === 200 || response.status === 201) return complete(response);
    if (response.status !== 308) return rejectStatus(response);
    const next = nextOffset(response, offset, offset + length);
    if (next === offset) {
      if (++stalls >= MAX_RECOVERY) throw new Error('Google Drive asset session made no progress.');
    } else {
      stalls = 0;
      offset = next;
    }
  }
  throw new Error('Google Drive asset session did not confirm completion.');
}
