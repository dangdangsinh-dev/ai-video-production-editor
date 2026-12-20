
const { app, BrowserWindow, shell, ipcMain, dialog, safeStorage } = require('electron');
const { acquireSingleInstance } = require('./single-instance');
const isPrimaryInstance = acquireSingleInstance({ app, BrowserWindow });
const path = require('path');
const fs = require('fs/promises');
const fsSync = require('fs');
const { pathToFileURL, fileURLToPath } = require('url');
const { spawn } = require('child_process');
const { renderTimeline, prepareVideoProxy, resolveSourcePath, ffmpegBinaryPath } = require('./ffmpeg-handler');
const { registerFxBakeIpc } = require('./fx-bake');
const { registerOfxIpc } = require('./ofx/registerOfxIpc');
const { registerMediaBrowseIpc } = require('./media-browse');
const { registerPlaybackCacheIpc } = require('./playback-cache');
const { registerLibrary3dIpc } = require('./library-download');
const {
  ensureAudioMasteringEnvironment,
  probeAudioMasteringEnvironment,
  runAudioMasteringProcess,
} = require('./audio-mastering-runtime');
const {
  ensureMatcheringEnvironment,
  probeMatcheringEnvironment,
  runAudioRemasterProcess,
} = require('./audio-remaster-runtime');
const {
  probeCorridorKeyEnvironment,
  runCorridorKeyProcess,
  setupCorridorKeyEnvironment,
} = require('./corridor-key-runtime');
const {
  probeSurfaceMapEnvironment,
  runSurfaceMapProcess,
  setupSurfaceMapEnvironment,
} = require('./surface-map-runtime');
const fontList = require('font-list');
const midjourneyAgent = require('./midjourney-agent');
const localAgents = require('./local-agents');
const studioMcp = require('./studio-mcp-server');
const agentConnect = require('./agent-connect');
const localAi = require('./local-ai');
const { isTrustedStudioUrl, isTrustedIpcSender } = require('./ipc-security');
const { isWithinRoot, resolveProjectPath } = require('./project-path-security');
const { createProjectRootRegistry } = require('./project-root-registry');
const { parseProjectJson, classifyProjectJsonPath } = require('./project-json-validation');
const { prepareProjectAssetWrites } = require('./project-asset-batch');
const { hashProjectAssetFile, readProjectAssetRange } = require('./project-asset-digest');
const { createCloudRestoreStaging, PREFIX: CLOUD_STAGE_PREFIX } = require('./cloud-restore-staging');
const { createCloudStageOwnership } = require('./cloud-stage-ownership');
const { createCloudUploadCheckpoint } = require('./cloud-upload-checkpoint');
const cloudUploadCheckpoint = createCloudUploadCheckpoint({
  fs, directory: path.join(app.getPath('userData'), 'cloud-upload-checkpoints'),
  encryption: {
    isAvailable: () => safeStorage.isEncryptionAvailable() &&
      (process.platform !== 'linux' || (typeof safeStorage.getSelectedStorageBackend === 'function' && ['gnome_libsecret', 'kwallet', 'kwallet5', 'kwallet6'].includes(safeStorage.getSelectedStorageBackend()))),
    encrypt: value => safeStorage.encryptString(value),
    decrypt: value => safeStorage.decryptString(value),
  },
});
const { prepareProjectSave, assertProjectManifestUnchanged, assertProjectAssetsUnchanged, assertProjectAssetStatsUnchanged, assertProjectAssetDigestsUnchanged } = require('./project-save-preflight');
const { runProjectOperation, acquireProjectOperation, configureProjectOperationLock } = require('./project-operation-queue');
const { createProjectOperationLock } = require('./project-operation-lock');
const { createProjectTransactionJournal } = require('./project-transaction-journal');
const { deleteProjectFile } = require('./project-file-operations');
const { createStoryboardPdfWindow } = require('./storyboard-pdf-window');
const { createStoryboardHtmlTempFile } = require('./storyboard-html-temp-file');
const { findApprovedProjectOutput, findApprovedProjectOutputDirectory, ensureApprovedProjectOutputDirectory } = require('./project-output-target');
const { normalizeDeliveryOptions, resolveDeliveryOutputPath } = require('./export-settings');
const { finalizeStoryboardPdfResources } = require('./storyboard-pdf-finalizer');

const cloudRestoreStaging = createCloudRestoreStaging({ fs, ownership: createCloudStageOwnership({
  fs, registryDir: path.join(app.getPath('userData'), 'cloud-stage-ownership'),
}) });
const projectOperationLock = createProjectOperationLock({ fs });
configureProjectOperationLock((rootPath) => projectOperationLock.acquire(rootPath));

const projectRootRegistry = createProjectRootRegistry({
  fs,
  registryFile: path.join(app.getPath('userData'), 'approved-project-roots.json'),
});
// Media folders are read-only source locations and deliberately separate from writable project roots.
const approvedMediaRootRegistry = createProjectRootRegistry({
  fs,
  registryFile: path.join(app.getPath('userData'), 'approved-media-roots.json'),
});
const requireApprovedMediaFile = async (filePath) => {
  try {
    return await projectRootRegistry.requireApprovedFile(filePath);
  } catch (projectError) {
    try {
      return await approvedMediaRootRegistry.requireApprovedFile(filePath);
    } catch (_mediaError) {
      throw new Error('Media file is outside approved project and media folders. Select its folder in the Media browser first.');
    }
  }
};

const requireApprovedProjectRoot = (rootPath) => projectRootRegistry.requireApproved(rootPath);
const resolveApprovedProjectPath = async (rootPath, relativePath, options = {}) => {
  const approvedRoot = await requireApprovedProjectRoot(rootPath);
  return resolveProjectPath(approvedRoot, relativePath, { fs, ...options });
};


const acquireApprovedProjectOperation = async (rootPath) => {
  const approvedRoot = await requireApprovedProjectRoot(rootPath);
  const release = await acquireProjectOperation(approvedRoot);
  try {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    return { approvedRoot, release };
  } catch (error) {
    await release();
    throw error;
  }
};

const runApprovedProjectOperation = async (rootPath, operation) => {
  const lease = await acquireApprovedProjectOperation(rootPath);
  try { return await operation(lease.approvedRoot); }
  finally { await lease.release(); }
};

const writeApprovedProjectFile = async (approvedRoot, relativePath, data) => {
  const targetPath = await resolveProjectPath(approvedRoot, relativePath, { fs, createParents: true });
  await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).write([{ targetPath, data }]);
  return targetPath;
};

const runApprovedProjectProcessing = async (payload, processor) => {
  const request = payload || {};
  if (!request.projectPath) {
    return processor(request);
  }

  const approvedRoot = await requireApprovedProjectRoot(request.projectPath);
  const safeRequest = { ...request, projectPath: approvedRoot };
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    return processor(safeRequest);
  });
};

// Wrap both renderer-to-main IPC APIs once. This also covers handlers registered
// by feature modules that receive the shared ipcMain instance.
const isTrustedStudioIpcSender = (event) => isTrustedIpcSender(event, {
  isPackaged: app.isPackaged,
  packagedEntryPath: path.join(__dirname, '../dist/studio.html'),
});

const registerIpcHandler = ipcMain.handle.bind(ipcMain);
ipcMain.handle = (channel, listener) => registerIpcHandler(channel, async (event, ...args) => {
  if (!isTrustedStudioIpcSender(event)) {
    throw new Error(`Blocked IPC call from an untrusted renderer: ${channel}`);
  }
  return listener(event, ...args);
});

const registerIpcListener = ipcMain.on.bind(ipcMain);
ipcMain.on = (channel, listener) => registerIpcListener(channel, (event, ...args) => {
  if (!isTrustedStudioIpcSender(event)) {
    console.warn(`Blocked IPC event from an untrusted renderer: ${channel}`);
    return;
  }
  return listener(event, ...args);
});

process.on('uncaughtException', (error) => {
  console.error('Uncaught exception:', error);
});

process.on('unhandledRejection', (reason) => {
  console.error('Unhandled rejection:', reason);
});

const PROJECT_FOLDERS = [
  'media/images',
  'media/images/references',
  'media/images/avatars',
  'media/images/storyboards',
  'media/videos',
  'media/videos/storyboards',
  'media/audio',
  'scripts',
  'exports',
];

const ensureProjectFolders = async (rootPath) => {
  for (const folder of PROJECT_FOLDERS) {
    const targetPath = await resolveProjectPath(rootPath, folder, { fs, createParents: true });
    await fs.mkdir(targetPath, { recursive: true });
    await resolveProjectPath(rootPath, folder, { fs });
  }
};

const PROJECT_FILE_NAME = 'project.json';
const PROJECT_FILE_BACKUP_NAME = 'project.backup.json';


const writeProjectTransaction = async (rootPath, assets) => createProjectTransactionJournal({
  fs,
  rootPath,
}).write(assets);

const toFileUrl = async (rootPath, relativePath) => {
  try {
    const targetPath = await resolveProjectPath(rootPath, relativePath, { fs });
    return pathToFileURL(targetPath).toString();
  } catch (_error) {
    return '';
  }
};

function createWindow() {
  const win = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    backgroundColor: '#0f1115', // Match --app-bg so resizes never flash a foreign colour
    // macOS: hide the title bar and let the toolbar host the traffic lights (Finder/Xcode style).
    ...(process.platform === 'darwin'
      ? { titleBarStyle: 'hiddenInset', trafficLightPosition: { x: 18, y: 18 } }
      : {}),
    // Window/taskbar icon (Windows/Linux; macOS uses the bundle icon). public/ is copied to dist/ by Vite.
    icon: path.join(__dirname, app.isPackaged ? '../dist/app-icon.png' : '../public/app-icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      nodeIntegration: false,
      contextIsolation: true,
      webSecurity: false, // Disabled to allow direct calls to Replicate API from localhost/file protocol
    },
  });

  // Remove the default menu bar for a cinematic look
  win.setMenuBarVisibility(false);

  const resetZoom = () => {
    if (win.isDestroyed()) return;
    win.webContents.setZoomFactor(1);
    win.webContents.setZoomLevel(0);
  };

  // Prevent accidental pinch-zoom from leaving the UI huge.
  win.webContents.setVisualZoomLevelLimits(1, 1).catch(() => {});
  win.webContents.on('zoom-changed', resetZoom);

  win.webContents.on('before-input-event', (event, input) => {
    const isZoomShortcut =
      (input.control || input.meta) &&
      !input.alt &&
      (input.key === '+' || input.key === '=' || input.key === '-' || input.key === '0');
    const isPinchGesture =
      input.type === 'gesturePinchBegin' ||
      input.type === 'gesturePinchUpdate' ||
      input.type === 'gesturePinchEnd';

    if (isZoomShortcut || isPinchGesture) {
      event.preventDefault();
      resetZoom();
    }
  });

  // In production, load the built index.html
  // In development, load the Vite dev server
  const isDev = !app.isPackaged;

  const devServerCandidates = [
    process.env.ELECTRON_START_URL,
    process.env.VITE_DEV_SERVER_URL,
    'http://localhost:5173/studio.html',
    'http://127.0.0.1:5173/studio.html',
    'http://localhost:5174/studio.html',
    'http://127.0.0.1:5174/studio.html',
  ].filter(Boolean);

  let devServerIndex = 0;
  const showDevServerHelp = (reason) => {
    const message = `
      <html>
        <body style="background:#0b0f19;color:#e5e7eb;font-family:system-ui;padding:24px;">
          <h2>Dev server not reachable</h2>
          <p>${reason || 'Electron could not load the Vite dev server.'}</p>
          <p>Try:</p>
          <ul>
            <li>Run <code>npm run electron:dev</code> (recommended)</li>
            <li>Or start Vite on port 5173 and then relaunch Electron</li>
          </ul>
        </body>
      </html>
    `;
    win.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(message)}`);
  };

  const tryLoadDevServer = () => {
    if (devServerIndex >= devServerCandidates.length) {
      showDevServerHelp('No reachable dev server URL found.');
      return;
    }
    const targetUrl = devServerCandidates[devServerIndex];
    devServerIndex += 1;
    win.loadURL(targetUrl).catch((error) => {
      console.error(`Failed to load dev server ${targetUrl}:`, error);
      setTimeout(tryLoadDevServer, 600);
    });
  };

  if (isDev) {
    win.webContents.on('did-fail-load', (_event, errorCode, errorDescription, validatedURL, isMainFrame) => {
      if (!isMainFrame) return;
      console.error(`did-fail-load (${errorCode}) ${errorDescription} for ${validatedURL}`);
      setTimeout(tryLoadDevServer, 600);
    });
    tryLoadDevServer();
    win.webContents.openDevTools(); // Open DevTools to see errors
  } else {
    win.loadFile(path.join(__dirname, '../dist/studio.html'));
  }

  win.webContents.on('did-finish-load', resetZoom);
  win.on('focus', resetZoom);

  // Keep the application window on its trusted document. External destinations
  // are opened explicitly in the system browser; no new renderer windows are allowed.
  win.webContents.on('will-navigate', (event, navigationUrl) => {
    if (!isTrustedStudioUrl(navigationUrl, {
      isPackaged: app.isPackaged,
      packagedEntryPath: path.join(__dirname, '../dist/studio.html'),
    })) {
      event.preventDefault();
    }
  });

  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) {
      shell.openExternal(url).catch((error) => {
        console.error('Could not open external URL:', error);
      });
    }
    return { action: 'deny' };
  });
}

ipcMain.handle('project:selectFolder', async () => {
  const result = await dialog.showOpenDialog({
    properties: ['openDirectory', 'createDirectory'],
  });
  if (result.canceled || result.filePaths.length === 0) {
    return null;
  }
  await projectRootRegistry.approve(result.filePaths[0]);
  return result.filePaths[0];
});

ipcMain.handle('media:selectFolder', async () => {
  const result = await dialog.showOpenDialog({ properties: ['openDirectory'] });
  if (result.canceled || result.filePaths.length === 0) return null;
  return approvedMediaRootRegistry.approve(result.filePaths[0]);
});

ipcMain.handle('project:selectFile', async () => {
  const result = await dialog.showOpenDialog({
    properties: ['openFile'],
    filters: [
      { name: 'Project Files', extensions: ['json'] },
      { name: 'All Files', extensions: ['*'] },
    ],
  });
  if (result.canceled || result.filePaths.length === 0) {
    return null;
  }
  await projectRootRegistry.approve(path.dirname(result.filePaths[0]));
  return result.filePaths[0];
});

ipcMain.handle('project:probe', async (_event, { folderPath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const primaryPath = await resolveProjectPath(approvedRoot, PROJECT_FILE_NAME, { fs });
    const exists = fsSync.existsSync(primaryPath);
    return { exists };
  });
});

ipcMain.handle('project:init', async (_event, { folderPath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    await ensureProjectFolders(approvedRoot);
    return { ok: true };
  });
});

ipcMain.handle('project:save', async (_event, { folderPath, project, assets, expectedManifest, expectedAssets, expectedAssetStats, expectedAssetDigests }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const savePreflight = prepareProjectSave({ project, assets });
    const primaryPath = await resolveProjectPath(approvedRoot, PROJECT_FILE_NAME, { fs });
    // Compare the captured manifest under the same project lock as the write.
    await assertProjectManifestUnchanged({ fs, targetPath: primaryPath, expectedManifest });
    await assertProjectAssetsUnchanged({
      fs,
      expectedAssets,
      resolveTargetPath: (relativePath) => resolveProjectPath(approvedRoot, relativePath, { fs }),
    });
    await assertProjectAssetStatsUnchanged({
      fs,
      expectedAssetStats,
      resolveTargetPath: (relativePath) => resolveProjectPath(approvedRoot, relativePath, { fs }),
    });
    await assertProjectAssetDigestsUnchanged({ fs, expectedAssetDigests, resolveTargetPath: (relativePath) => resolveProjectPath(approvedRoot, relativePath, { fs }) });
    const preparedAssets = await prepareProjectAssetWrites({
      assets: savePreflight.assets,
      resolveTargetPath: (relativePath) => resolveProjectPath(approvedRoot, relativePath, { fs }),
      resolveSourcePath: (relativePath) => relativePath.startsWith(CLOUD_STAGE_PREFIX)
        ? cloudRestoreStaging.resolve(approvedRoot, relativePath)
        : resolveProjectPath(approvedRoot, relativePath, { fs }),
    });

    await ensureProjectFolders(approvedRoot);
    const backupPath = await resolveProjectPath(approvedRoot, PROJECT_FILE_BACKUP_NAME, { fs });
    const transactionResult = await writeProjectTransaction(approvedRoot, [
      ...preparedAssets,
      { targetPath: primaryPath, data: savePreflight.serializedProject, encoding: 'utf8' },
      { targetPath: backupPath, data: savePreflight.serializedProject, encoding: 'utf8' },
    ]);
    return {
      ok: true,
      cleanupPending: Boolean(transactionResult.cleanupPending),
    };
  });
});

ipcMain.handle('project:load', async (_event, { folderPath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
  await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
  try {
    const stagingCleanup = await cloudRestoreStaging.reapOwned(approvedRoot);
    if (stagingCleanup.errors) console.warn('Cloud staging cleanup incomplete', stagingCleanup);
  } catch (error) { console.warn('Cloud staging cleanup unavailable', error); }
  const primaryPath = await resolveProjectPath(approvedRoot, PROJECT_FILE_NAME, { fs });
  const backupPath = await resolveProjectPath(approvedRoot, PROJECT_FILE_BACKUP_NAME, { fs });
  let project;
  let recoveredFromBackup = false;
  try {
    const raw = await fs.readFile(primaryPath, 'utf8');
    project = parseProjectJson(raw, PROJECT_FILE_NAME);
  } catch (primaryError) {
    try {
      const backupRaw = await fs.readFile(backupPath, 'utf8');
      project = parseProjectJson(backupRaw, PROJECT_FILE_BACKUP_NAME);
      recoveredFromBackup = true;
      const serialized = JSON.stringify(project, null, 2);
      await writeProjectTransaction(approvedRoot, [
        { targetPath: primaryPath, data: serialized, encoding: 'utf8' },
        { targetPath: backupPath, data: serialized, encoding: 'utf8' },
]);
    } catch (backupError) {
      const primaryReason = primaryError instanceof Error ? primaryError.message : String(primaryError);
      const backupReason = backupError instanceof Error ? backupError.message : String(backupError);
      throw new Error(`Failed to load project JSON. Primary: ${primaryReason}. Backup: ${backupReason}.`);
    }
  }

  const mediaItems = await Promise.all((project.mediaItems || []).map(async (item) => ({
    ...item,
    url: item.path ? await toFileUrl(approvedRoot, item.path) : '',
  })));

  const references = await Promise.all((project.references || []).map(async (ref) => ({
    ...ref,
    imageUrl: ref.imagePath ? await toFileUrl(approvedRoot, ref.imagePath) : null,
  })));

  let storyBible = project.storyBible;
  if (project.storyBible) {
    const posterValue = project.storyBible.posterUrl;
    let posterUrl = '';
    if (typeof posterValue === 'string' && posterValue) {
      if (/^https?:\/\//i.test(posterValue) || /^data:/i.test(posterValue)) {
        posterUrl = posterValue;
      } else if (/^file:/i.test(posterValue)) {
        try {
          const posterPath = fileURLToPath(posterValue);
          posterUrl = await toFileUrl(approvedRoot, path.relative(approvedRoot, posterPath));
        } catch (_error) {
          posterUrl = '';
        }
      } else {
        posterUrl = await toFileUrl(approvedRoot, posterValue);
      }
    }
    storyBible = { ...project.storyBible, posterUrl };
  }

  return {
    project: {
      ...project,
      storyBible,
      mediaItems,
      references,
    },
    recoveredFromBackup,
  };
  });
});

ipcMain.handle('project:stat', async (_event, { folderPath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const targetPath = await resolveProjectPath(approvedRoot, PROJECT_FILE_NAME, { fs });
    try {
      const stats = await fs.stat(targetPath);
      return { exists: true, mtimeMs: stats.mtimeMs, size: stats.size };
    } catch (error) {
      if (error && error.code === 'ENOENT') {
        return { exists: false };
      }
      throw error;
    }
  });
});

ipcMain.handle('project:readProjectFile', async (_event, { folderPath, relativePath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const targetPath = await resolveProjectPath(approvedRoot, relativePath, { fs });
    try {
      const data = await fs.readFile(targetPath);
      return data;
    } catch (error) {
      if (error && error.code === 'ENOENT') {
        return null;
      }
      throw error;
    }
  });
});

ipcMain.handle('project:writeProjectFile', async (_event, { folderPath, relativePath, data, encoding }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const targetPath = await resolveProjectPath(approvedRoot, relativePath, { fs, createParents: true });
    const projectJsonPathKind = classifyProjectJsonPath(relativePath);
    const resolvedEncoding = encoding || 'utf8';
    if (projectJsonPathKind === 'backup' || projectJsonPathKind === 'backup-alias') {
      throw new Error('The project backup file is managed automatically; write project.json instead.');
    }
    if (projectJsonPathKind === 'primary-alias') {
      throw new Error('Use the canonical lowercase project.json path.');
    }
    if (projectJsonPathKind === 'primary') {
      if (resolvedEncoding !== 'utf8' || typeof data !== 'string') {
        throw new Error('The project JSON file must be written as UTF-8 text.');
      }
      const parsedProject = parseProjectJson(data, PROJECT_FILE_NAME);
      const serialized = JSON.stringify(parsedProject, null, 2);
      const transactionResult = await writeProjectTransaction(approvedRoot, [
        { targetPath, data: serialized, encoding: 'utf8' },
        { targetPath: await resolveProjectPath(approvedRoot, PROJECT_FILE_BACKUP_NAME, { fs }), data: serialized, encoding: 'utf8' },
      ]);
      return { ok: true, cleanupPending: Boolean(transactionResult.cleanupPending) };
    }
    const transactionResult = await writeProjectTransaction(approvedRoot, [
      { targetPath, data, encoding: resolvedEncoding },
    ]);
    return { ok: true, cleanupPending: Boolean(transactionResult.cleanupPending) };
  });
});

ipcMain.handle('project:deleteProjectFile', async (_event, { folderPath, relativePath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const targetPath = await resolveProjectPath(approvedRoot, relativePath, { fs });
    return deleteProjectFile({
      fs,
      targetPath,
      writeTransaction: (assets) => writeProjectTransaction(approvedRoot, assets),
    });
  });
});

ipcMain.handle('project:statPath', async (_event, { folderPath, relativePath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const targetPath = await resolveProjectPath(approvedRoot, relativePath, { fs });
    try {
      const stats = await fs.stat(targetPath);
      return { exists: true, isFile: stats.isFile(), mtimeMs: stats.mtimeMs, ctimeMs: stats.ctimeMs, size: stats.size };
    } catch (error) {
      if (error && error.code === 'ENOENT') {
        return { exists: false };
      }
      throw error;
    }
  });
});

ipcMain.handle('project:hashAsset', async (_event, { folderPath, relativePath, size, mtimeMs, ctimeMs }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const targetPath = await resolveProjectPath(approvedRoot, relativePath, { fs });
    const result = await hashProjectAssetFile({ fs, targetPath, expected: { size, mtimeMs, ctimeMs } });
    return { relativePath, ...result };
  });
});

ipcMain.handle('project:cloudUploadDropboxSessionLoad', async (_event, { folderPath, scope, lease, binding }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudUploadCheckpoint.loadDropboxSession(root, scope, lease, binding));
});
ipcMain.handle('project:cloudUploadDropboxSessionSave', async (_event, { folderPath, scope, lease, binding, value }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudUploadCheckpoint.saveDropboxSession(root, scope, lease, binding, value));
});
ipcMain.handle('project:cloudUploadDriveSessionLoad', async (_event, { folderPath, scope, lease, binding }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudUploadCheckpoint.loadDriveSession(root, scope, lease, binding));
});
ipcMain.handle('project:cloudUploadDriveSessionSave', async (_event, { folderPath, scope, lease, binding, uri }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudUploadCheckpoint.saveDriveSession(root, scope, lease, binding, uri));
});
ipcMain.handle('project:cloudUploadCheckpointBegin', async (_event, { folderPath, scope, fingerprint }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudUploadCheckpoint.begin(root, scope, fingerprint));
});
ipcMain.handle('project:cloudUploadCheckpointClear', async (_event, { folderPath, scope, generation, lease }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudUploadCheckpoint.clear(root, scope, generation, lease));
});
ipcMain.handle('project:cloudUploadCheckpointRelease', async (_event, { folderPath, scope, lease }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudUploadCheckpoint.release(root, scope, lease));
});
ipcMain.handle('project:cloudStageClaimPartial', async (_event, { folderPath, size, sha256 }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudRestoreStaging.claimPartial(root, size, sha256));
});
ipcMain.handle('project:cloudStageClaimReady', async (_event, { folderPath, size, sha256 }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudRestoreStaging.claimReady(root, size, sha256));
});
ipcMain.handle('project:cloudStageBegin', async (_event, { folderPath, size, sha256 }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudRestoreStaging.begin(root, size, sha256));
});
ipcMain.handle('project:cloudStageAppend', async (_event, { folderPath, id, offset, data }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudRestoreStaging.append(root, id, offset, data));
});
ipcMain.handle('project:cloudStageFinish', async (_event, { folderPath, id }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudRestoreStaging.finish(root, id));
});
ipcMain.handle('project:cloudStageDiscard', async (_event, { folderPath, id }) => {
  const root = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(root, () => cloudRestoreStaging.discard(root, id));
});

ipcMain.handle('project:readAssetRange', async (_event, { folderPath, relativePath, size, mtimeMs, ctimeMs, offset, length }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  return runProjectOperation(approvedRoot, async () => {
    await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
    const targetPath = await resolveProjectPath(approvedRoot, relativePath, { fs });
    return readProjectAssetRange({ fs, targetPath, expected: { size, mtimeMs, ctimeMs }, offset, length });
  });
});

ipcMain.handle('project:readFile', async (_event, { filePath }) => {
  const approvedFilePath = await projectRootRegistry.requireApprovedFile(filePath);
  const matchingRoots = projectRootRegistry.listApprovedRoots()
    .filter((rootPath) => isWithinRoot(rootPath, approvedFilePath) && rootPath !== approvedFilePath)
    .sort((left, right) => right.length - left.length);
  const approvedRoot = matchingRoots[0];
  if (!approvedRoot) {
    throw new Error('File is not inside an approved project folder.');
  }

  return runApprovedProjectOperation(approvedRoot, async () => {
    // Revalidate after acquiring the project lease so reads cannot follow a
    // path that changed while waiting for another operation to finish.
    const safeFilePath = await projectRootRegistry.requireApprovedFile(filePath);
    return fs.readFile(safeFilePath);
  });
});

ipcMain.handle('project:prepareVideoForEditing', async (_event, { filePath, fileName }) => {
  const cacheRoot = path.join(app.getPath('userData'), 'media-cache', 'video-proxies');
  const sourcePath = await requireApprovedMediaFile(filePath);
  const sourceInfo = await prepareVideoProxy({
    sourcePath,
    cacheRoot,
    fileName,
  });
  const proxyPath = sourceInfo.proxyPath;

  return {
    ok: true,
    sourcePath,
    sourceUrl: pathToFileURL(sourcePath).toString(),
    proxyPath,
    proxyUrl: pathToFileURL(proxyPath).toString(),
    durationSeconds: typeof sourceInfo.durationSeconds === 'number' ? sourceInfo.durationSeconds : null,
  };
});

ipcMain.handle('project:openFolder', async (_event, { folderPath }) => {
  const approvedRoot = await requireApprovedProjectRoot(folderPath);
  const result = await shell.openPath(approvedRoot);
  return { ok: !result, error: result || null };
});

ipcMain.handle('project:listSystemFonts', async () => {
  try {
    const fonts = await fontList.getFonts({ disableQuoting: true });
    return { fonts: Array.isArray(fonts) ? fonts : [] };
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    return { fonts: [], error: reason };
  }
});

const fxBake = registerFxBakeIpc(ipcMain, {
  getFfmpegPath: () => ffmpegBinaryPath,
  resolveSourcePath,
  resolveApprovedProjectPath,
  acquireApprovedProjectOperation,
  runApprovedProjectOperation,
  writeApprovedProjectFile,
});
app.on('will-quit', () => {
  fxBake.dispose().catch((error) => console.error('FX bake shutdown cleanup failed:', error));
});
// Native OpenFX host sidecar (native/ofx-host): scan, proxy renders and bakes.
const ofxIpc = registerOfxIpc(ipcMain, { getFfmpegPath: () => ffmpegBinaryPath });
app.on('will-quit', () => ofxIpc.dispose());
// Read-only folder browsing for the Media (import) page.
registerMediaBrowseIpc(ipcMain, {
  getPath: (name) => app.getPath(name),
  getAllowedRoots: () => [app.getPath('home'), ...projectRootRegistry.listApprovedRoots(), ...approvedMediaRootRegistry.listApprovedRoots()],
});
// Playback performance: render cache files and Optimized Media (src/playback/).
const playbackCache = registerPlaybackCacheIpc(ipcMain, {
  getFfmpegPath: () => ffmpegBinaryPath,
  getCacheRoot: () => path.join(app.getPath('userData'), 'media-cache'),
  prepareVideoProxy,
  resolveSourcePath: requireApprovedMediaFile,
});
app.on('will-quit', () => playbackCache.dispose());
// 3D libraries (Poly Haven, ambientCG, Sketchfab, Smithsonian): downloads with an app User-Agent, cache without a project.
registerLibrary3dIpc(ipcMain, { getPath: (name) => app.getPath(name), version: app.getVersion() });

ipcMain.handle('project:exportVideo', async (event, { folderPath, project, settings }) => {
  const releases = [];
  try {
    const approvedRoot = await requireApprovedProjectRoot(folderPath);
    const deliveryOptions = settings?.delivery && typeof settings.delivery === 'object'
      ? normalizeDeliveryOptions(settings.delivery)
      : null;
    const target = deliveryOptions
      ? resolveDeliveryOutputPath({
        folderPath: approvedRoot,
        outputDirectory: deliveryOptions.outputDirectory,
        filename: settings?.filename,
        outputKind: deliveryOptions.outputKind,
        imageFormat: deliveryOptions.imageFormat,
        container: settings?.container || 'mp4',
        audioCodec: deliveryOptions.audio.codec,
      })
      : null;
    const outputDirectory = target?.directory || path.join(approvedRoot, 'exports');
    const approvedRoots = projectRootRegistry.listApprovedRoots();
    const outputOwner = await findApprovedProjectOutputDirectory({
      outputDirectory,
      approvedRoots,
      fs,
    });
    const operationRoots = [...new Set([approvedRoot, outputOwner?.rootPath].filter(Boolean))].sort();

    // Acquire all involved project locks in a stable order to prevent cross-project
    // export deadlocks when two projects export into one another.
    for (const rootPath of operationRoots) {
      releases.push(await acquireProjectOperation(rootPath));
    }
    for (const rootPath of operationRoots) {
      await createProjectTransactionJournal({ fs, rootPath }).recover();
    }

    // Re-check after locking. If a directory was swapped or redirected while
    // the lock set was being acquired, fail closed rather than writing unlocked.
    const recheckedOutputOwner = await findApprovedProjectOutputDirectory({
      outputDirectory,
      approvedRoots: projectRootRegistry.listApprovedRoots(),
      fs,
    });
    if ((recheckedOutputOwner?.rootPath || null) !== (outputOwner?.rootPath || null)) {
      throw new Error('The export directory changed while preparing the operation. Please retry the export.');
    }
    if (recheckedOutputOwner) {
      await ensureApprovedProjectOutputDirectory({
        outputDirectory,
        rootPath: recheckedOutputOwner.rootPath,
        fs,
      });
    }

    const outputPath = await renderTimeline(approvedRoot, project, settings, (progress) => {
      const percent = typeof progress?.percent === 'number' ? progress.percent : 0;
      event.sender.send('export:progress', { ...progress, percent });
    });
    return { ok: true, outputPath };
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    return { ok: false, error: reason };
  } finally {
    for (const release of releases.reverse()) {
      await release();
    }
  }
});

ipcMain.handle('project:exportStoryboardPdf', async (_event, { folderPath, defaultFileName, html }) => {
  let tempHtml = null;
  let pdfWindow = null;

  try {
    if (!html || typeof html !== 'string') {
      throw new Error('Missing storyboard HTML payload.');
    }

    const requestedFileName = path.basename(String(defaultFileName || 'storyboard.pdf'));
    const safeStem = requestedFileName.replace(/[<>:"/\\|?*\\x00-\\x1F]/g, '_').replace(/\\.pdf$/i, '') || 'storyboard';
    const safeFileName = `${safeStem}.pdf`;
    let defaultDirectory = app.getPath('documents');
    if (folderPath) {
      const approvedRoot = await requireApprovedProjectRoot(folderPath);
      defaultDirectory = await runProjectOperation(approvedRoot, async () => {
        await createProjectTransactionJournal({ fs, rootPath: approvedRoot }).recover();
        const exportDirectory = await resolveProjectPath(approvedRoot, 'exports', {
          fs,
          createParents: true,
        });
        await fs.mkdir(exportDirectory, { recursive: true });
        return exportDirectory;
      });
    }

    const saveResult = await dialog.showSaveDialog({
      title: 'Export Storyboard PDF',
      defaultPath: path.join(defaultDirectory, safeFileName),
      filters: [{ name: 'PDF', extensions: ['pdf'] }],
      properties: ['createDirectory', 'showOverwriteConfirmation'],
    });

    if (saveResult.canceled || !saveResult.filePath) {
      return { ok: false, canceled: true };
    }

    tempHtml = await createStoryboardHtmlTempFile({ fs, tempRoot: app.getPath('temp'), html });

    pdfWindow = createStoryboardPdfWindow(BrowserWindow);

    await pdfWindow.loadFile(tempHtml.filePath);
    await pdfWindow.webContents.executeJavaScript(`
      Promise.resolve()
        .then(() => document.fonts && document.fonts.ready ? document.fonts.ready.catch(() => undefined) : undefined)
        .then(() => Promise.all(Array.from(document.images || []).map((img) => {
          if (img.complete) return Promise.resolve();
          return new Promise((resolve) => {
            const finish = () => resolve();
            img.addEventListener('load', finish, { once: true });
            img.addEventListener('error', finish, { once: true });
            setTimeout(finish, 5000);
          });
        })))
        .then(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    `);

    const pdfBuffer = await pdfWindow.webContents.printToPDF({
      landscape: true,
      printBackground: true,
      pageSize: 'A4',
      marginsType: 0,
      preferCSSPageSize: true,
    });

    const approvedOutput = findApprovedProjectOutput(
      saveResult.filePath,
      projectRootRegistry.listApprovedRoots(),
    );
    if (approvedOutput) {
      await runProjectOperation(approvedOutput.rootPath, async () => {
        await createProjectTransactionJournal({ fs, rootPath: approvedOutput.rootPath }).recover();
        const targetPath = await resolveProjectPath(approvedOutput.rootPath, approvedOutput.relativePath, {
          fs,
          createParents: true,
        });
        await writeProjectTransaction(approvedOutput.rootPath, [{ targetPath, data: pdfBuffer }]);
      });
    } else {
      await fs.writeFile(saveResult.filePath, pdfBuffer);
    }
    return { ok: true, outputPath: saveResult.filePath };
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    return { ok: false, error: reason };
  } finally {
    await finalizeStoryboardPdfResources({
      pdfWindow,
      tempHtml,
      onWindowCloseError: (closeError) => {
        console.error('Failed to close storyboard PDF renderer:', closeError);
      },
      onTempCleanupError: (cleanupError) => {
        console.error('Failed to clean up storyboard PDF temporary directory:', cleanupError);
      },
    });
  }
});

ipcMain.handle('audioRemaster:status', async () => {
  return probeMatcheringEnvironment({ verifyImport: true });
});

ipcMain.handle('audioRemaster:setup', async () => {
  return ensureMatcheringEnvironment();
});

ipcMain.handle('audioRemaster:process', async (_event, payload = {}) => {
  return runApprovedProjectProcessing(payload, runAudioRemasterProcess);
});

ipcMain.handle('audioMastering:status', async () => {
  return probeAudioMasteringEnvironment({ verifyImport: true });
});

ipcMain.handle('audioMastering:setup', async () => {
  return ensureAudioMasteringEnvironment();
});

ipcMain.handle('audioMastering:process', async (_event, payload = {}) => {
  return runApprovedProjectProcessing(payload, runAudioMasteringProcess);
});

ipcMain.handle('corridorKey:status', async (_event, payload) => {
  return probeCorridorKeyEnvironment(payload);
});

ipcMain.handle('corridorKey:setup', async (_event, payload) => {
  return setupCorridorKeyEnvironment(payload);
});

ipcMain.handle('corridorKey:process', async (_event, payload = {}) => {
  return runApprovedProjectProcessing(payload, runCorridorKeyProcess);
});

// Local coding agents over ACP (see local-agents.js); the editor's tools reach them through studio-mcp-server.js
localAi.register(ipcMain);
ipcMain.handle('localAgents:list', async () => localAgents.list());
ipcMain.handle('localAgents:prompt', async (_event, payload) => localAgents.prompt(payload));
ipcMain.handle('localAgents:cancel', async (_event, payload) => localAgents.cancel(payload));
ipcMain.handle('localAgents:stop', async (_event, payload) => localAgents.stop(payload));
ipcMain.handle('localAgents:answerPermission', async (_event, payload) => localAgents.answerPermission(payload));
ipcMain.handle('localAgents:openLogin', async (_event, payload) => localAgents.openLogin(payload));
// External agents (Claude Code, Codex, Claude Desktop, scripts) reach the same tools over MCP / REST.
agentConnect.register(ipcMain);

// Jeff: the Midjourney browser agent (see midjourney-agent.js)
ipcMain.handle('midjourney:status', async (_event, payload) => midjourneyAgent.status(payload || {}));
ipcMain.handle('midjourney:connect', async () => midjourneyAgent.connect());
ipcMain.handle('midjourney:disconnect', async () => midjourneyAgent.disconnect());
ipcMain.handle('midjourney:toggleWindow', async (_event, payload) => midjourneyAgent.toggleWindow(Boolean(payload && payload.show)));
ipcMain.handle('midjourney:generate', async (_event, payload) => midjourneyAgent.generate(payload));
ipcMain.handle('midjourney:cancel', async (_event, payload) => midjourneyAgent.cancel(payload || {}));
ipcMain.handle('midjourney:setOptions', async (_event, payload) => midjourneyAgent.setOptions(payload || {}));
ipcMain.handle('midjourney:listJobs', async () => midjourneyAgent.listJobs());
midjourneyAgent.onEvent((event) => {
  for (const window of BrowserWindow.getAllWindows()) {
    if (!window.isDestroyed()) window.webContents.send('midjourney:event', event);
  }
});

ipcMain.handle('surfaceMaps:status', async (_event, payload) => {
  return probeSurfaceMapEnvironment(payload);
});

ipcMain.handle('surfaceMaps:setup', async (_event, payload) => {
  return setupSurfaceMapEnvironment(payload);
});

ipcMain.handle('surfaceMaps:process', async (_event, payload = {}) => {
  return runApprovedProjectProcessing(payload, runSurfaceMapProcess);
});



// MCP Integration
const McpClient = require('./mcp-client');
let mcpClient = null;
let comfyProcess = null;
let comfyLastStart = null;
let comfyLogs = [];
const COMFY_LOG_LIMIT = 500;

const pushComfyLog = (line) => {
  if (!line) return;
  const trimmed = line.toString().trim();
  if (!trimmed) return;
  trimmed.split(/\r?\n/).forEach((entry) => {
    if (!entry) return;
    comfyLogs.push(`${new Date().toISOString()} ${entry}`);
  });
  if (comfyLogs.length > COMFY_LOG_LIMIT) {
    comfyLogs = comfyLogs.slice(comfyLogs.length - COMFY_LOG_LIMIT);
  }
};

ipcMain.handle('mcp:init', async () => {
  if (!mcpClient) {
    mcpClient = new McpClient();
    try {
      await mcpClient.start();
      return { ok: true };
    } catch (e) {
      console.error("Failed to start MCP client:", e);
      mcpClient = null;
      return { ok: false, error: e.message };
    }
  }
  return { ok: true };
});

ipcMain.handle('mcp:listTools', async () => {
  if (!mcpClient) return { tools: [] };
  try {
    const result = await mcpClient.listTools();
    return result;
  } catch (e) {
    return { error: e.message };
  }
});

ipcMain.handle('mcp:callTool', async (_event, { name, args }) => {
  if (!mcpClient) return { error: "MCP Client not initialized" };
  try {
    const result = await mcpClient.callTool(name, args);
    return result;
  } catch (e) {
    return { error: e.message };
  }
});

ipcMain.handle('mcp:listResources', async () => {
  if (!mcpClient) return { resources: [] };
  try {
    const result = await mcpClient.listResources();
    return result;
  } catch (e) {
    return { error: e.message };
  }
});

ipcMain.handle('mcp:readResource', async (_event, { uri }) => {
  if (!mcpClient) return { error: "MCP Client not initialized" };
  try {
    const result = await mcpClient.readResource(uri);
    return result;
  } catch (e) {
    return { error: e.message };
  }
});

ipcMain.handle('comfyui:start', async (_event, { command, args, cwd }) => {
  if (comfyProcess && !comfyProcess.killed) {
    return { ok: true, pid: comfyProcess.pid, running: true };
  }
  if (!command) {
    return { error: 'Missing ComfyUI command.' };
  }
  try {
    comfyProcess = spawn(command, args || [], {
      cwd: cwd || undefined,
      shell: true,
      windowsHide: true,
    });
    comfyLastStart = { command, args, cwd };
    if (comfyProcess.stdout) {
      comfyProcess.stdout.on('data', (data) => {
        const text = data.toString();
        console.log(`[ComfyUI] ${text}`);
        pushComfyLog(text);
      });
    }
    if (comfyProcess.stderr) {
      comfyProcess.stderr.on('data', (data) => {
        const text = data.toString();
        console.error(`[ComfyUI] ${text}`);
        pushComfyLog(text);
      });
    }
    comfyProcess.on('exit', () => {
      comfyProcess = null;
    });
    return { ok: true, pid: comfyProcess.pid, running: true };
  } catch (e) {
    return { error: e.message };
  }
});

ipcMain.handle('comfyui:stop', async () => {
  if (!comfyProcess || comfyProcess.killed) {
    return { ok: true, running: false };
  }
  try {
    comfyProcess.kill('SIGTERM');
    comfyProcess = null;
    return { ok: true, running: false };
  } catch (e) {
    return { error: e.message };
  }
});

ipcMain.handle('comfyui:status', async () => {
  if (comfyProcess && !comfyProcess.killed) {
    return { running: true, pid: comfyProcess.pid, lastStart: comfyLastStart };
  }
  return { running: false, lastStart: comfyLastStart };
});

ipcMain.handle('comfyui:getLogs', async () => {
  return { lines: comfyLogs };
});

ipcMain.handle('comfyui:clearLogs', async () => {
  comfyLogs = [];
  return { ok: true };
});

if (isPrimaryInstance) {
  app.whenReady().then(async () => {
    await projectRootRegistry.load();
    await approvedMediaRootRegistry.load();
    createWindow();
    studioMcp.start().catch((error) => console.warn('[studio-mcp] could not start', error));

    app.on('activate', () => {
      if (!BrowserWindow.getAllWindows().some((window) => window.isVisible())) {
        createWindow();
      }
    });
  });
}

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('before-quit', () => {
  app.isQuittingForReal = true;
  midjourneyAgent.dispose();
  localAgents.dispose();
  localAi.dispose();
});

app.on('will-quit', () => {
  if (mcpClient) {
    mcpClient.stop();
  }
  if (comfyProcess && !comfyProcess.killed) {
    comfyProcess.kill('SIGTERM');
    comfyProcess = null;
  }
});
