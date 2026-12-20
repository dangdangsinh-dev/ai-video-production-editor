import { ProjectSyncConfig, ProjectSyncProvider } from '../types';
import { getValidCloudAuth } from './cloudAuthService';
import { uploadDropboxAssetSession } from './dropboxAssetSession.ts';
import { uploadDriveAssetSession, type DriveSessionCheckpoint } from './driveAssetSession.ts';
import { readBoundedCloudResponse } from './boundedCloudResponse.ts';
import { streamCloudAssetToStage } from './cloudStageDownload.ts';
import { downloadDropboxProjectManifest, parseDropboxManifestMetadata, uploadDropboxProjectManifest } from './dropboxProjectManifest.ts';
import { downloadDriveProjectManifest, getDriveManifestMetadata, selectUniqueDriveFileId, uploadDriveProjectManifest } from './driveProjectManifest.ts';

type CloudSyncResult = {
  sync: ProjectSyncConfig;
  modifiedAt?: string;
  rev?: string;
  driveVersion?: string;
};

type CloudSyncDownload = {
  content: string;
  sync: ProjectSyncConfig;
  modifiedAt?: string;
  rev?: string;
  driveVersion?: string;
};

const DROPBOX_ROOT = '/AI Video Production Editor';
const DRIVE_FOLDER_MIME = 'application/vnd.google-apps.folder';

const sanitizeName = (value: string) => value.trim().replace(/[\\/:*?"<>|]/g, '_');
const toArrayBuffer = (data: ArrayBuffer | Uint8Array) => {
  if (data instanceof ArrayBuffer) return data;
  if (data.buffer instanceof ArrayBuffer && data.byteOffset === 0 && data.byteLength === data.buffer.byteLength) return data.buffer;
  return new Uint8Array(data).buffer;
};

const ensureDropboxPath = (sync: ProjectSyncConfig, projectName: string) => {
  if (sync.remotePath) return sync.remotePath;
  const safeName = sanitizeName(projectName || 'untitled-project');
  return `${DROPBOX_ROOT}/${safeName}/project.json`;
};

const getDropboxRootPath = (sync: ProjectSyncConfig, projectName: string) => {
  const projectPath = ensureDropboxPath(sync, projectName);
  return projectPath.replace(/\/project\.json$/i, '');
};

const dropboxRequest = async (endpoint: string, accessToken: string, body?: any) => {
  const response = await fetch(`https://api.dropboxapi.com/2/${endpoint}`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const msg = await response.text().catch(() => '');
    throw new Error(`Dropbox API error: ${msg || response.statusText}`);
  }
  return response.json();
};

const getDropboxMetadata = async (path: string, accessToken: string) => {
  return dropboxRequest('files/get_metadata', accessToken, { path });
};

const driveRequest = async (
  endpoint: string,
  accessToken: string,
  opts?: { method?: string; query?: Record<string, string>; body?: any }
) => {
  const query = opts?.query ? `?${new URLSearchParams(opts.query).toString()}` : '';
  const response = await fetch(`https://www.googleapis.com/drive/v3/${endpoint}${query}`, {
    method: opts?.method || 'GET',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
    body: opts?.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!response.ok) {
    const msg = await response.text().catch(() => '');
    throw new Error(`Google Drive API error: ${msg || response.statusText}`);
  }
  return response.json();
};

const ensureDriveFolder = async (
  sync: ProjectSyncConfig,
  projectName: string,
  accessToken: string,
  createIfMissing: boolean
) => {
  if (sync.remoteFolderId) return { sync, folderId: sync.remoteFolderId };
  const safeName = sanitizeName(projectName || 'untitled-project');
  const existingId = await findDriveFile(safeName, 'root', accessToken, DRIVE_FOLDER_MIME);
  if (existingId) {
    return {
      sync: { ...sync, remoteFolderId: existingId },
      folderId: existingId,
    };
  }
  if (!createIfMissing) {
    throw new Error('Cloud folder not configured. Push first.');
  }
  const payload = await driveRequest('files', accessToken, {
    method: 'POST',
    body: {
      name: safeName,
      mimeType: DRIVE_FOLDER_MIME,
    },
  });
  return {
    sync: { ...sync, remoteFolderId: payload.id },
    folderId: payload.id,
  };
};

const findDriveFile = async (name: string, parentId: string, accessToken: string, mimeType?: string) => {
  const escapedName = name.replace(/'/g, "\\'");
  const typeFilter = mimeType ? ` and mimeType='${mimeType}'` : '';
  const query = `name='${escapedName}' and '${parentId}' in parents and trashed=false${typeFilter}`;
  const result = await driveRequest('files', accessToken, {
    query: { q: query, fields: 'nextPageToken,incompleteSearch,files(id,name)', pageSize: '2' },
  });
  return selectUniqueDriveFileId(result, name);
};

const resolveDriveManifestId = async (sync: ProjectSyncConfig, folderId: string, accessToken: string) =>
  sync.remoteFileId || await findDriveFile('project.json', folderId, accessToken);

const ensureDriveFolderPath = async (
  rootId: string,
  segments: string[],
  accessToken: string,
  createIfMissing: boolean,
  cache: Map<string, string>,
) => {
  let currentId = rootId;
  for (const segment of segments) {
    const key = `${currentId}/${segment}`;
    if (cache.has(key)) {
      currentId = cache.get(key)!;
      continue;
    }
    const existingId = await findDriveFile(segment, currentId, accessToken, DRIVE_FOLDER_MIME);
    if (existingId) {
      cache.set(key, existingId);
      currentId = existingId;
      continue;
    }
    if (!createIfMissing) {
      throw new Error('Cloud folder path not found. Push first.');
    }
    const payload = await driveRequest('files', accessToken, {
      method: 'POST',
      body: {
        name: segment,
        parents: [currentId],
        mimeType: DRIVE_FOLDER_MIME,
      },
    });
    cache.set(key, payload.id);
    currentId = payload.id;
  }
  return currentId;
};

export const uploadProjectJsonToCloud = async (
  provider: ProjectSyncProvider,
  sync: ProjectSyncConfig,
  projectName: string,
  content: string,
): Promise<CloudSyncResult> => {
  const auth = await getValidCloudAuth(provider);
  if (!auth?.accessToken) {
    throw new Error('Cloud provider is not connected.');
  }

  if (provider === 'dropbox') {
    const path = ensureDropboxPath(sync, projectName);
    const payload = await uploadDropboxProjectManifest(path, auth.accessToken, content, sync.remoteRev);
    return {
      sync: {
        ...sync,
        remotePath: path,
        remoteRev: payload.rev,
        remoteModifiedAt: payload.server_modified,
        lastSyncAt: new Date().toISOString(),
      },
      modifiedAt: payload.server_modified,
      rev: payload.rev,
    };
  }

  const folderResult = await ensureDriveFolder(sync, projectName, auth.accessToken, true);
  const fileId = await resolveDriveManifestId(folderResult.sync, folderResult.folderId, auth.accessToken);
  const payload = await uploadDriveProjectManifest(folderResult.folderId, fileId, folderResult.sync, auth.accessToken, content);
  return {
    sync: {
      ...folderResult.sync,
      remoteFileId: payload.id,
      remoteDriveVersion: payload.version,
      remoteModifiedAt: payload.modifiedTime,
      lastSyncAt: new Date().toISOString(),
    },
    modifiedAt: payload.modifiedTime,
    driveVersion: payload.version,
  };
};

export const fetchCloudProjectMeta = async (
  provider: ProjectSyncProvider,
  sync: ProjectSyncConfig,
  projectName: string,
): Promise<CloudSyncResult | null> => {
  const auth = await getValidCloudAuth(provider);
  if (!auth?.accessToken) {
    throw new Error('Cloud provider is not connected.');
  }

  if (provider === 'dropbox') {
    const path = ensureDropboxPath(sync, projectName);
    const payload = parseDropboxManifestMetadata(await getDropboxMetadata(path, auth.accessToken));
    return {
      sync: { ...sync, remotePath: path, remoteRev: payload.rev, remoteModifiedAt: payload.server_modified },
      modifiedAt: payload.server_modified,
      rev: payload.rev,
    };
  }

  const folderResult = await ensureDriveFolder(sync, projectName, auth.accessToken, false);
  const fileId = await resolveDriveManifestId(folderResult.sync, folderResult.folderId, auth.accessToken);
  if (!fileId) throw new Error('Cloud file not found. Push first.');
  const meta = await getDriveManifestMetadata(fileId, folderResult.folderId, auth.accessToken);
  return {
    sync: { ...folderResult.sync, remoteFileId: meta.id, remoteDriveVersion: meta.version, remoteModifiedAt: meta.modifiedTime },
    modifiedAt: meta.modifiedTime,
    driveVersion: meta.version,
  };
};

export const downloadProjectJsonFromCloud = async (
  provider: ProjectSyncProvider,
  sync: ProjectSyncConfig,
  projectName: string,
): Promise<CloudSyncDownload> => {
  const auth = await getValidCloudAuth(provider);
  if (!auth?.accessToken) {
    throw new Error('Cloud provider is not connected.');
  }

  if (provider === 'dropbox') {
    const path = ensureDropboxPath(sync, projectName);
    const { content, meta } = await downloadDropboxProjectManifest(path, auth.accessToken);
    return {
      content,
      sync: { ...sync, remotePath: path, remoteRev: meta.rev, remoteModifiedAt: meta.server_modified },
      modifiedAt: meta.server_modified,
      rev: meta.rev,
    };
  }

  const folderResult = await ensureDriveFolder(sync, projectName, auth.accessToken, false);
  const fileId = await resolveDriveManifestId(folderResult.sync, folderResult.folderId, auth.accessToken);
  if (!fileId) throw new Error('Cloud file not found. Push first.');
  const { content, meta } = await downloadDriveProjectManifest(fileId, folderResult.folderId, auth.accessToken);
  return {
    content,
    sync: { ...folderResult.sync, remoteFileId: meta.id, remoteDriveVersion: meta.version, remoteModifiedAt: meta.modifiedTime },
    modifiedAt: meta.modifiedTime,
    driveVersion: meta.version,
  };
};

const uploadDropboxAsset = async (
  rootPath: string,
  relativePath: string,
  accessToken: string,
  data: ArrayBuffer | Uint8Array
) => {
  const buffer = toArrayBuffer(data);
  const path = `${rootPath}/${relativePath}`.replace(/\\/g, '/');
  const response = await fetch('https://content.dropboxapi.com/2/files/upload', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Dropbox-API-Arg': JSON.stringify({
        path,
        mode: 'overwrite',
        autorename: false,
        mute: true,
      }),
      'Content-Type': 'application/octet-stream',
    },
    body: buffer as any,
  });
  if (!response.ok) {
    const msg = await response.text().catch(() => '');
    throw new Error(`Dropbox asset upload failed: ${msg || response.statusText}`);
  }
  return response.json();
};

const fetchDropboxAssetResponse = async (rootPath: string, relativePath: string, accessToken: string, startOffset = 0) => {
  const path = `${rootPath}/${relativePath}`.replace(/\\/g, '/');
  const response = await fetch('https://content.dropboxapi.com/2/files/download', {
    method: startOffset ? 'GET' : 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Dropbox-API-Arg': JSON.stringify({ path }),
      ...(startOffset ? { Range: `bytes=${startOffset}-` } : {}),
    },
  });
  if (!response.ok) {
    const msg = await response.text().catch(() => '');
    throw new Error(`Dropbox asset download failed: ${msg || response.statusText}`);
  }
  return response;
};

const uploadDriveAsset = async (
  rootId: string,
  relativePath: string,
  accessToken: string,
  data: ArrayBuffer | Uint8Array,
  cache: Map<string, string>,
) => {
  const buffer = toArrayBuffer(data);
  const parts = relativePath.split('/').filter(Boolean);
  const fileName = parts.pop() || 'asset';
  const folderId = await ensureDriveFolderPath(rootId, parts, accessToken, true, cache);
  const existingId = await findDriveFile(fileName, folderId, accessToken);
  const fileId = existingId
    ? existingId
    : (await driveRequest('files', accessToken, {
      method: 'POST',
      body: { name: fileName, parents: [folderId] },
    })).id;

  const response = await fetch(`https://www.googleapis.com/upload/drive/v3/files/${fileId}?uploadType=media`, {
    method: 'PATCH',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/octet-stream',
    },
    body: buffer as any,
  });
  if (!response.ok) {
    const msg = await response.text().catch(() => '');
    throw new Error(`Google Drive asset upload failed: ${msg || response.statusText}`);
  }
  return fileId;
};

const fetchDriveAssetResponse = async (
  rootId: string,
  relativePath: string,
  accessToken: string,
  cache: Map<string, string>,
  startOffset = 0,
) => {
  const parts = relativePath.split('/').filter(Boolean);
  const fileName = parts.pop() || 'asset';
  const folderId = await ensureDriveFolderPath(rootId, parts, accessToken, false, cache);
  const fileId = await findDriveFile(fileName, folderId, accessToken);
  if (!fileId) {
    throw new Error(`Cloud asset not found: ${relativePath}`);
  }
  const response = await fetch(`https://www.googleapis.com/drive/v3/files/${fileId}?alt=media`, {
    headers: { Authorization: `Bearer ${accessToken}`, ...(startOffset ? { Range: `bytes=${startOffset}-` } : {}) },
  });
  if (!response.ok) {
    const msg = await response.text().catch(() => '');
    throw new Error(`Google Drive asset download failed: ${msg || response.statusText}`);
  }
  return response;
};

export const uploadProjectAssetToDropboxInChunks = async (
  sync: ProjectSyncConfig, projectName: string, relativePath: string, size: number,
  expectedContentHash: string | undefined, readChunk: (offset: number, length: number) => Promise<Uint8Array>,
): Promise<ProjectSyncConfig> => {
  if (!expectedContentHash) throw new Error('Missing Dropbox asset content hash.');
  const auth = await getValidCloudAuth('dropbox');
  if (!auth?.accessToken) throw new Error('Dropbox is not connected.');
  const rootPath = getDropboxRootPath(sync, projectName);
  const path = `${rootPath}/${relativePath}`.replace(/\\/g, '/');
  await uploadDropboxAssetSession(path, auth.accessToken, size, expectedContentHash, readChunk);
  return { ...sync, remotePath: ensureDropboxPath(sync, projectName) };
};

export const uploadProjectAssetToDriveInChunks = async (
  sync: ProjectSyncConfig, projectName: string, relativePath: string, size: number,
  expectedSha256: string, readChunk: (offset: number, length: number) => Promise<Uint8Array>, checkpoint?: DriveSessionCheckpoint,
): Promise<ProjectSyncConfig> => {
  const auth = await getValidCloudAuth('google-drive');
  if (!auth?.accessToken) throw new Error('Google Drive is not connected.');
  const folder = await ensureDriveFolder(sync, projectName, auth.accessToken, true);
  const parts = relativePath.split('/').filter(Boolean);
  const fileName = parts.pop();
  if (!fileName) throw new Error('Invalid Google Drive asset path.');
  const parentId = await ensureDriveFolderPath(folder.folderId, parts, auth.accessToken, true, new Map<string, string>());
  if (await findDriveFile(fileName, parentId, auth.accessToken)) {
    throw new Error('Google Drive asset already exists in this snapshot. Refusing overwrite.');
  }
  await uploadDriveAssetSession(parentId, fileName, auth.accessToken, size, expectedSha256, readChunk, fetch, checkpoint);
  return folder.sync;
};

/** Read-only verification of the exact unpublished snapshot asset. */
export const probeCloudUploadAsset = async (
  provider: ProjectSyncProvider, sync: ProjectSyncConfig, projectName: string, relativePath: string,
  digest: { size: number; sha256: string; dropboxContentHash?: string },
): Promise<{ state: 'match' | 'missing' | 'mismatch'; sync: ProjectSyncConfig }> => {
  const auth = await getValidCloudAuth(provider);
  if (!auth?.accessToken) throw new Error('Cloud provider is not connected.');
  if (provider === 'dropbox') {
    if (!digest.dropboxContentHash) throw new Error('Missing Dropbox checkpoint content hash.');
    const path = `${getDropboxRootPath(sync, projectName)}/${relativePath}`;
    const nextSync = { ...sync, remotePath: ensureDropboxPath(sync, projectName) };
    const response = await fetch('https://api.dropboxapi.com/2/files/get_metadata', {
      method: 'POST', redirect: 'error',
      headers: { Authorization: `Bearer ${auth.accessToken}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, include_deleted: false }),
    });
    if (response.status === 409) {
      const result = await response.json().catch(() => null);
      if (result?.error?.['.tag'] === 'path' && result.error.path?.['.tag'] === 'not_found') return { state: 'missing', sync: nextSync };
      throw new Error('Dropbox checkpoint metadata conflict.');
    }
    if (!response.ok) throw new Error(`Dropbox checkpoint metadata failed (${response.status}).`);
    const file = await response.json();
    const matches = file?.['.tag'] === 'file' && file.path_lower === path.toLowerCase() &&
      file.size === digest.size && file.content_hash === digest.dropboxContentHash;
    return { state: matches ? 'match' : 'mismatch', sync: nextSync };
  }
  const rootId = sync.remoteFolderId || await findDriveFile(sanitizeName(projectName || 'untitled-project'), 'root', auth.accessToken, DRIVE_FOLDER_MIME);
  if (!rootId) return { state: 'missing', sync };
  const nextSync = { ...sync, remoteFolderId: rootId };
  const segments = relativePath.split('/'), name = segments.pop()!;
  let parent = rootId;
  for (const segment of segments) {
    const folder = await findDriveFile(segment, parent, auth.accessToken, DRIVE_FOLDER_MIME);
    if (!folder) return { state: 'missing', sync: nextSync };
    parent = folder;
  }
  const id = await findDriveFile(name, parent, auth.accessToken);
  if (!id) return { state: 'missing', sync: nextSync };
  const file = await driveRequest(`files/${encodeURIComponent(id)}`, auth.accessToken, {
    query: { fields: 'id,name,parents,trashed,size,sha256Checksum' },
  });
  const matches = file?.id === id && file.name === name && file.trashed === false &&
    Array.isArray(file.parents) && file.parents.includes(parent) &&
    file.size === String(digest.size) && file.sha256Checksum === digest.sha256;
  return { state: matches ? 'match' : 'mismatch', sync: nextSync };
};

export const uploadProjectAssetToCloud = async (
  provider: ProjectSyncProvider,
  sync: ProjectSyncConfig,
  projectName: string,
  relativePath: string,
  data: ArrayBuffer | Uint8Array,
): Promise<ProjectSyncConfig> => {
  const auth = await getValidCloudAuth(provider);
  if (!auth?.accessToken) {
    throw new Error('Cloud provider is not connected.');
  }
  if (provider === 'dropbox') {
    const rootPath = getDropboxRootPath(sync, projectName);
    await uploadDropboxAsset(rootPath, relativePath, auth.accessToken, data);
    return { ...sync, remotePath: ensureDropboxPath(sync, projectName) };
  }
  const folderResult = await ensureDriveFolder(sync, projectName, auth.accessToken, true);
  const cache = new Map<string, string>();
  await uploadDriveAsset(folderResult.folderId, relativePath, auth.accessToken, data, cache);
  return folderResult.sync;
};

export const downloadProjectAssetFromCloud = async (
  provider: ProjectSyncProvider,
  sync: ProjectSyncConfig,
  projectName: string,
  relativePath: string,
  maxBytes?: number,
): Promise<{ data: ArrayBuffer; sync: ProjectSyncConfig }> => {
  const auth = await getValidCloudAuth(provider);
  if (!auth?.accessToken) {
    throw new Error('Cloud provider is not connected.');
  }
  if (provider === 'dropbox') {
    const rootPath = getDropboxRootPath(sync, projectName);
    const data = await readBoundedCloudResponse(await fetchDropboxAssetResponse(rootPath, relativePath, auth.accessToken), maxBytes);
    return { data, sync: { ...sync, remotePath: ensureDropboxPath(sync, projectName) } };
  }
  const folderResult = await ensureDriveFolder(sync, projectName, auth.accessToken, false);
  const cache = new Map<string, string>();
  const data = await readBoundedCloudResponse(await fetchDriveAssetResponse(folderResult.folderId, relativePath, auth.accessToken, cache), maxBytes);
  return { data, sync: folderResult.sync };
};

export const downloadProjectAssetToStage = async (
  provider: ProjectSyncProvider, sync: ProjectSyncConfig, projectName: string, relativePath: string,
  size: number, append: (offset: number, data: Uint8Array) => Promise<void>, startOffset = 0,
): Promise<ProjectSyncConfig> => {
  const auth = await getValidCloudAuth(provider);
  if (!auth?.accessToken) throw new Error('Cloud provider is not connected.');
  if (provider === 'dropbox') {
    const response = await fetchDropboxAssetResponse(getDropboxRootPath(sync, projectName), relativePath, auth.accessToken, startOffset);
    await streamCloudAssetToStage(response, size, append, startOffset);
    return { ...sync, remotePath: ensureDropboxPath(sync, projectName) };
  }
  const folder = await ensureDriveFolder(sync, projectName, auth.accessToken, false);
  const response = await fetchDriveAssetResponse(folder.folderId, relativePath, auth.accessToken, new Map<string, string>(), startOffset);
  await streamCloudAssetToStage(response, size, append, startOffset);
  return folder.sync;
};
