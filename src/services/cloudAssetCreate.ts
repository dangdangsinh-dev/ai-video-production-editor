import { digestCloudAsset } from './cloudAssetSnapshot.ts';

const auth = (token: string) => ({ Authorization: `Bearer ${token}` });

/** Dropbox's content hash is SHA-256 of concatenated 4 MiB block digests. */
async function dropboxHash(data: ArrayBuffer): Promise<string> {
  const block = 4 * 1024 * 1024, pieces = new Uint8Array(Math.ceil(data.byteLength / block) * 32);
  for (let offset = 0, index = 0; offset < data.byteLength; offset += block, index += 32) {
    pieces.set(new Uint8Array(await crypto.subtle.digest('SHA-256', data.slice(offset, offset + block))), index);
  }
  return (await digestCloudAsset('asset', pieces)).sha256;
}

export async function createDropboxAsset(path: string, token: string, data: ArrayBuffer, request: typeof fetch = fetch): Promise<void> {
  const expected = await dropboxHash(data);
  const response = await request('https://content.dropboxapi.com/2/files/upload', {
    method: 'POST', redirect: 'error',
    headers: {
      ...auth(token), 'Content-Type': 'application/octet-stream',
      'Dropbox-API-Arg': JSON.stringify({ path, mode: 'add', strict_conflict: true, autorename: false, mute: true }),
    },
    body: data,
  });
  if (!response.ok) throw new Error(`Dropbox asset create failed (${response.status}).`);
  const result = await response.json();
  if (result?.path_lower !== path.toLowerCase() || result.size !== data.byteLength || result.content_hash !== expected) {
    throw new Error('Dropbox asset create identity, size or content hash not confirmed.');
  }
}

/** Multipart create sends metadata and content together, never PATCHes an existing file. */
export async function createDriveAsset(parent: string, name: string, token: string, data: ArrayBuffer, request: typeof fetch = fetch): Promise<string> {
  const expected = (await digestCloudAsset('asset', data)).sha256;
  const boundary = 'creative-studio-' + crypto.randomUUID();
  const body = new Blob([
    `--${boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify({ name, parents: [parent], mimeType: 'application/octet-stream' })}\r\n`,
    `--${boundary}\r\nContent-Type: application/octet-stream\r\n\r\n`,
    data, `\r\n--${boundary}--\r\n`,
  ]);
  const response = await request('https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,parents,size,sha256Checksum', {
    method: 'POST', redirect: 'error',
    headers: { ...auth(token), 'Content-Type': `multipart/related; boundary=${boundary}` },
    body,
  });
  if (!response.ok) throw new Error(`Google Drive asset create failed (${response.status}).`);
  const result = await response.json();
  if (typeof result?.id !== 'string' || !result.id || result.name !== name ||
      !Array.isArray(result.parents) || !result.parents.includes(parent) ||
      result.size !== String(data.byteLength) || result.sha256Checksum !== expected) {
    throw new Error('Google Drive asset create identity, size or SHA-256 not confirmed.');
  }
  return result.id;
}
