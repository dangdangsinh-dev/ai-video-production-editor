'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { createStoryboardPdfWindow } = require('./storyboard-pdf-window');

test('creates a sandboxed PDF renderer without Node or web security bypasses', () => {
  let options;
  const handlers = new Map();
  const window = {
    webContents: {
      setWindowOpenHandler: (handler) => handlers.set('window-open', handler),
      on: (event, handler) => handlers.set(event, handler),
    },
  };
  function StubBrowserWindow(value) {
    options = value;
    return window;
  }
  const created = createStoryboardPdfWindow(StubBrowserWindow);

  assert.equal(created, window);
  assert.equal(options.show, false);
  assert.deepEqual(options.webPreferences, {
    sandbox: true,
    contextIsolation: true,
    nodeIntegration: false,
    webSecurity: true,
    allowRunningInsecureContent: false,
    webviewTag: false,
    plugins: false,
  });
  assert.deepEqual(handlers.get('window-open')(), { action: 'deny' });
});

test('blocks page navigation and redirects from the print document', () => {
  const handlers = new Map();
  const window = {
    webContents: {
      setWindowOpenHandler: () => {},
      on: (event, handler) => handlers.set(event, handler),
    },
  };
  function StubBrowserWindow() {
    return window;
  }
  createStoryboardPdfWindow(StubBrowserWindow);

  for (const eventName of ['will-navigate', 'will-redirect']) {
    let prevented = false;
    handlers.get(eventName)({ preventDefault: () => { prevented = true; } });
    assert.equal(prevented, true, eventName);
  }
});

test('requires a BrowserWindow constructor', () => {
  assert.throws(() => createStoryboardPdfWindow(null), /BrowserWindow constructor/);
});
