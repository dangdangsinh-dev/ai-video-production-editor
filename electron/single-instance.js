function acquireSingleInstance({ app, BrowserWindow }) {
  const hasLock = app.requestSingleInstanceLock();
  if (!hasLock) {
    app.quit();
    return false;
  }

  app.on('second-instance', () => {
    const mainWindow = BrowserWindow.getAllWindows().find((window) => !window.isDestroyed());
    if (!mainWindow) return;

    if (mainWindow.isMinimized()) mainWindow.restore();
    if (!mainWindow.isVisible()) mainWindow.show();
    mainWindow.focus();
  });

  return true;
}

module.exports = { acquireSingleInstance };
