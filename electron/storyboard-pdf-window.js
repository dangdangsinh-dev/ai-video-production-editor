'use strict';

/**
 * Create a least-privilege, hidden renderer for printing storyboard HTML.
 * The renderer has no Node integration or preload bridge and cannot navigate
 * away from its one-time local document or open child windows.
 */
const createStoryboardPdfWindow = (BrowserWindow) => {
  if (typeof BrowserWindow !== 'function') {
    throw new TypeError('A BrowserWindow constructor is required.');
  }

  const window = new BrowserWindow({
    show: false,
    width: 1440,
    height: 1024,
    backgroundColor: '#ffffff',
    webPreferences: {
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
      webviewTag: false,
      plugins: false,
    },
  });

  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  const denyNavigation = (event) => event.preventDefault();
  window.webContents.on('will-navigate', denyNavigation);
  window.webContents.on('will-redirect', denyNavigation);

  return window;
};

module.exports = { createStoryboardPdfWindow };
