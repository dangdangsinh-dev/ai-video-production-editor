/**
 * Media browser (Media page): read-only directory listing for the import
 * browser. Never writes, renames or deletes anything. Hidden files are
 * skipped unless asked for; listings are capped so huge folders stay fast.
 *
 * Wiring (main.js):   const { registerMediaBrowseIpc } = require('./media-browse');
 *                     registerMediaBrowseIpc(ipcMain, { getPath: (name) => app.getPath(name) });
 * Wiring (preload.js): mediaBrowse: { listDir: (p) => ipcRenderer.invoke('media:listDir', p),
 *                                     places: () => ipcRenderer.invoke('media:places') },
 */
const path = require('path');
const fs = require('fs/promises');
const os = require('os');
const { pathToFileURL } = require('url');

const VIDEO_EXT = new Set(['mp4', 'mov', 'm4v', 'webm', 'avi', 'mkv', 'mxf', 'mts', 'm2ts']);
const AUDIO_EXT = new Set(['mp3', 'wav', 'm4a', 'aac', 'ogg', 'flac', 'aif', 'aiff']);
const IMAGE_EXT = new Set(['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'svg', 'tif', 'tiff', 'heic', 'avif']);
const MAX_ENTRIES = 5000;

const isInternalProjectEntry = (name) => {
  const normalized = name.toLowerCase();
  return normalized === '.creative-studio-operation.lock' ||
    normalized === '.creative-studio-transaction.json' ||
    normalized.startsWith('..creative-studio-transaction.json.') ||
    normalized.startsWith('.creative-studio-operation.lock.pending.') ||
    normalized.startsWith('.creative-studio-stale-lock');
};

const kindFromName = (name) => {
  const dot = name.lastIndexOf('.');
  const ext = dot >= 0 ? name.slice(dot + 1).toLowerCase() : '';
  if (VIDEO_EXT.has(ext)) return 'video';
  if (AUDIO_EXT.has(ext)) return 'audio';
  if (IMAGE_EXT.has(ext)) return 'image';
  return 'other';
};

const isWithinRoot = (root, target) => {
  const relative = path.relative(root, target);
  return relative === '' || (relative !== '..' && !relative.startsWith('..' + path.sep) && !path.isAbsolute(relative));
};

async function listDir(dirPath, { showHidden = false, limit = MAX_ENTRIES, allowedRoots = [] } = {}) {
  if (!dirPath || typeof dirPath !== 'string' || !path.isAbsolute(dirPath)) throw new Error('An absolute folder path is required.');
  if (!Array.isArray(allowedRoots) || allowedRoots.length === 0) throw new Error('No approved media folders are available.');
  const canonicalRoots = [];
  for (const candidate of allowedRoots) {
    try {
      const root = await fs.realpath(candidate);
      const info = await fs.lstat(root);
      if (info.isDirectory() && !info.isSymbolicLink()) canonicalRoots.push(root);
    } catch { /* stale or inaccessible approved roots are ignored */ }
  }
  const requestedPath = path.resolve(dirPath);
  const containingRoots = canonicalRoots.filter((root) => isWithinRoot(root, requestedPath));
  if (containingRoots.length === 0) {
    throw new Error('Folder is outside the approved media and project folders.');
  }
  for (const root of containingRoots) {
    const relative = path.relative(root, requestedPath);
    const segments = relative ? relative.split(path.sep) : [];
    if (segments.some(isInternalProjectEntry) || isInternalProjectEntry(path.basename(root))) {
      throw new Error('Creative Studio internal project directories cannot be browsed.');
    }
    let current = root;
    for (const segment of segments) {
      current = path.join(current, segment);
      const info = await fs.lstat(current);
      if (info.isSymbolicLink()) throw new Error('Symbolic links are not allowed in media browser paths.');
      if (!info.isDirectory()) throw new Error('Only real directories can be browsed.');
    }
  }
  const resolved = await fs.realpath(requestedPath);
  const dirInfo = await fs.lstat(resolved);
  if (!dirInfo.isDirectory() || dirInfo.isSymbolicLink()) throw new Error('Only real directories can be browsed.');
  const dirents = await fs.readdir(resolved, { withFileTypes: true });
  const entries = [];
  let truncated = false;
  for (const dirent of dirents) {
    if (isInternalProjectEntry(dirent.name)) continue;
    if (!showHidden && dirent.name.startsWith('.')) continue;
    if (dirent.isSymbolicLink()) continue;
    if (entries.length >= limit) { truncated = true; break; }
    const fullPath = path.join(resolved, dirent.name);
    let stats = null;
    try { stats = await fs.lstat(fullPath); } catch { /* removed or inaccessible entry */ }
    if (!stats || stats.isSymbolicLink() || (!stats.isDirectory() && !stats.isFile())) continue;
    const isDir = stats.isDirectory();
    entries.push({
      name: dirent.name,
      path: fullPath,
      isDir,
      size: !isDir ? stats.size : 0,
      mtime: stats.mtimeMs,
      kind: isDir ? 'folder' : kindFromName(dirent.name),
      url: isDir ? undefined : pathToFileURL(fullPath).href,
    });
  }
  const parent = path.dirname(resolved);
  const visibleParent = parent !== resolved && canonicalRoots.some((root) => isWithinRoot(root, parent)) ? parent : null;
  return { ok: true, path: resolved, parent: visibleParent, entries, truncated };
}

function places({ getPath } = {}) {
  const home = os.homedir();
  const pick = (name, fallback) => {
    try { if (getPath) return getPath(name); } catch { /* not available */ }
    return path.join(home, fallback);
  };
  return {
    ok: true,
    sep: path.sep,
    home,
    desktop: pick('desktop', 'Desktop'),
    downloads: pick('downloads', 'Downloads'),
    movies: pick('videos', process.platform === 'darwin' ? 'Movies' : 'Videos'),
    music: pick('music', 'Music'),
    pictures: pick('pictures', 'Pictures'),
    documents: pick('documents', 'Documents'),
    volumes: process.platform === 'darwin' ? '/Volumes' : null,
  };
}

function registerMediaBrowseIpc(ipcMain, { getPath, getAllowedRoots = () => [] } = {}) {
  ipcMain.handle('media:listDir', async (_event, payload = {}) => {
    try {
      return await listDir(payload.dirPath, { showHidden: Boolean(payload.showHidden), allowedRoots: getAllowedRoots() });
    } catch (error) {
      return { ok: false, path: payload && payload.dirPath, entries: [], error: error instanceof Error ? error.message : String(error) };
    }
  });
  ipcMain.handle('media:places', async () => {
    try {
      return places({ getPath });
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  });
}

module.exports = { registerMediaBrowseIpc, listDir, places, kindFromName };
