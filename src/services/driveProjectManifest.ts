const FIELDS = 'id,name,parents,trashed,modifiedTime,version';

type DriveManifestMetadata = { id: string; version: string; modifiedTime: string };
type DriveBaseline = { remoteFileId?: string; remoteDriveVersion?: string };

async function checkedJson(response: Response, action: string): Promise<unknown> {
  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    throw new Error(`Google Drive manifest ${action} failed: ${detail || response.statusText}`);
  }
  return response.json();
}

function parseMetadata(value: unknown, folderId: string, fileId?: string): DriveManifestMetadata {
  if (!value || typeof value !== 'object') throw new Error('Google Drive manifest metadata is missing.');
  const { id, version, modifiedTime, name, parents, trashed } = value as Record<string, unknown>;
  if (typeof id !== 'string' || !id || (fileId !== undefined && id !== fileId) ||
      typeof version !== 'string' || !/^\d+$/.test(version) ||
      typeof modifiedTime !== 'string' || !Number.isFinite(Date.parse(modifiedTime)) ||
      name !== 'project.json' || trashed !== false ||
      !Array.isArray(parents) || !parents.includes(folderId)) {
    throw new Error('Google Drive manifest metadata or file identity is invalid.');
  }
  return { id, version, modifiedTime };
}

export async function getDriveManifestMetadata(
  fileId: string, folderId: string, accessToken: string, request: typeof fetch = fetch,
): Promise<DriveManifestMetadata> {
  const response = await request(`https://www.googleapis.com/drive/v3/files/${encodeURIComponent(fileId)}?fields=${FIELDS}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  return parseMetadata(await checkedJson(response, 'metadata'), folderId, fileId);
}

/** Preflight only: Drive file version is not a documented atomic write condition. */
export async function uploadDriveProjectManifest(
  folderId: string, fileId: string | null, baseline: DriveBaseline, accessToken: string,
  content: string, request: typeof fetch = fetch,
): Promise<DriveManifestMetadata> {
  if (fileId !== null) {
    if (baseline.remoteFileId !== fileId || !baseline.remoteDriveVersion) {
      throw new Error('Google Drive project already exists without a verified local baseline. Pull before uploading.');
    }
    const meta = await getDriveManifestMetadata(fileId, folderId, accessToken, request);
    if (meta.version !== baseline.remoteDriveVersion) {
      throw new Error('Google Drive manifest changed since the last sync. Pull before uploading.');
    }
    const response = await request(`https://www.googleapis.com/upload/drive/v3/files/${encodeURIComponent(fileId)}?uploadType=media&fields=${FIELDS}`, {
      method: 'PATCH',
      headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
      body: content,
    });
    return parseMetadata(await checkedJson(response, 'update'), folderId, fileId);
  }
  if (baseline.remoteFileId || baseline.remoteDriveVersion) {
    throw new Error('Previously synchronized Google Drive manifest was not found. Review before uploading.');
  }
  // Create metadata and content together: no metadata-only placeholder.
  const boundary = `creative-studio-${globalThis.crypto.randomUUID()}`;
  const meta = JSON.stringify({ name: 'project.json', mimeType: 'application/json', parents: [folderId] });
  const body = [
    `--${boundary}`, 'Content-Type: application/json; charset=UTF-8', '', meta,
    `--${boundary}`, 'Content-Type: application/json', '', content,
    `--${boundary}--`, '',
  ].join('\r\n');
  const response = await request(`https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=${FIELDS}`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': `multipart/related; boundary=${boundary}` },
    body,
  });
  return parseMetadata(await checkedJson(response, 'create'), folderId);
}

/** Do not associate downloaded bytes with a newer version observed afterward. */
export async function downloadDriveProjectManifest(
  fileId: string, folderId: string, accessToken: string, request: typeof fetch = fetch,
): Promise<{ content: string; meta: DriveManifestMetadata }> {
  const before = await getDriveManifestMetadata(fileId, folderId, accessToken, request);
  const response = await request(`https://www.googleapis.com/drive/v3/files/${encodeURIComponent(fileId)}?alt=media`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!response.ok) throw new Error(`Google Drive manifest download failed: ${response.status}`);
  const content = await response.text();
  const after = await getDriveManifestMetadata(fileId, folderId, accessToken, request);
  if (before.version !== after.version) {
    throw new Error('Google Drive manifest changed during download. Retry before restoring.');
  }
  return { content, meta: after };
}

/** Reject an ambiguous/incomplete lookup rather than selecting an arbitrary file. */
export function selectUniqueDriveFileId(value: unknown, name: string): string | null {
  if (!value || typeof value !== 'object') throw new Error('Invalid Google Drive file listing.');
  const { files, nextPageToken, incompleteSearch } = value as Record<string, unknown>;
  if (incompleteSearch || nextPageToken || !Array.isArray(files) || files.length > 1) {
    throw new Error(`Ambiguous or incomplete Google Drive path: ${name}. Review duplicate files before syncing.`);
  }
  if (files.length === 0) return null;
  const id = files[0]?.id;
  if (typeof id !== 'string' || !id) throw new Error('Google Drive listing returned an invalid file ID.');
  return id;
}
