type DropboxManifestMetadata = { rev: string; server_modified: string };

/** Accept a revision only when the corresponding response supplied valid metadata. */
export function parseDropboxManifestMetadata(value: unknown): DropboxManifestMetadata {
  if (!value || typeof value !== 'object') throw new Error('Dropbox manifest metadata is missing.');
  const { rev, server_modified } = value as Record<string, unknown>;
  if (typeof rev !== 'string' || !rev.trim() || typeof server_modified !== 'string' ||
      !Number.isFinite(Date.parse(server_modified))) {
    throw new Error('Dropbox manifest metadata is invalid.');
  }
  return { rev, server_modified };
}

export async function uploadDropboxProjectManifest(
  path: string, accessToken: string, content: string, expectedRev?: string,
  request: typeof fetch = fetch,
): Promise<DropboxManifestMetadata> {
  if (expectedRev !== undefined && (typeof expectedRev !== 'string' || !expectedRev.trim())) {
    throw new Error('Invalid local Dropbox revision. Pull the cloud project before uploading.');
  }
  const response = await request('https://content.dropboxapi.com/2/files/upload', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Dropbox-API-Arg': JSON.stringify({
        path,
        mode: expectedRev === undefined ? 'add' : { '.tag': 'update', update: expectedRev },
        autorename: false,
        mute: true,
        strict_conflict: true,
      }),
      'Content-Type': 'application/octet-stream',
    },
    body: content,
  });
  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    if (response.status === 409) {
      throw new Error(`Dropbox manifest upload rejected (409). Pull or review the cloud project before retrying. ${detail}`);
    }
    throw new Error(`Dropbox manifest upload failed: ${detail || response.statusText}`);
  }
  return parseDropboxManifestMetadata(await response.json());
}

export async function downloadDropboxProjectManifest(
  path: string, accessToken: string, request: typeof fetch = fetch,
): Promise<{ content: string; meta: DropboxManifestMetadata }> {
  const response = await request('https://content.dropboxapi.com/2/files/download', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Dropbox-API-Arg': JSON.stringify({ path }),
    },
  });
  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    throw new Error(`Dropbox manifest download failed: ${detail || response.statusText}`);
  }
  const header = response.headers.get('Dropbox-API-Result');
  if (!header) throw new Error('Dropbox manifest response is missing its revision metadata.');
  let value: unknown;
  try { value = JSON.parse(header); } catch { throw new Error('Dropbox manifest response metadata is not valid JSON.'); }
  const meta = parseDropboxManifestMetadata(value);
  return { content: await response.text(), meta };
}
