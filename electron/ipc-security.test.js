const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { isTrustedStudioUrl, isTrustedIpcSender } = require('./ipc-security');

test('accepts only the known local development studio entry points', () => {
  assert.equal(isTrustedStudioUrl('http://localhost:5173/studio.html'), true);
  assert.equal(isTrustedStudioUrl('http://127.0.0.1:5174/studio.html'), true);
  assert.equal(isTrustedStudioUrl('http://localhost:5173/'), false);
  assert.equal(isTrustedStudioUrl('http://localhost:5173/other.html'), false);
  assert.equal(isTrustedStudioUrl('http://localhost:3000/studio.html'), false);
  assert.equal(isTrustedStudioUrl('https://localhost:5173/studio.html'), false);
  assert.equal(isTrustedStudioUrl('https://example.com/studio.html'), false);
  assert.equal(isTrustedStudioUrl('file:///tmp/studio.html'), false);
  assert.equal(isTrustedStudioUrl('not a url'), false);
});

test('accepts only the packaged studio entry file', () => {
  const entry = path.resolve('/opt/creative-studio/dist/studio.html');
  assert.equal(isTrustedStudioUrl(pathToFileURL(entry).toString(), {
    isPackaged: true,
    packagedEntryPath: entry,
  }), true);
  assert.equal(isTrustedStudioUrl(pathToFileURL(path.resolve('/tmp/other.html')).toString(), {
    isPackaged: true,
    packagedEntryPath: entry,
  }), false);
  assert.equal(isTrustedStudioUrl('http://localhost:5173/studio.html', {
    isPackaged: true,
    packagedEntryPath: entry,
  }), false);
});

test('IPC requires the trusted top-level frame, not an iframe or missing sender', () => {
  const options = { isPackaged: false };
  const mainFrame = { url: 'http://localhost:5173/studio.html' };
  const sender = { mainFrame };
  assert.equal(isTrustedIpcSender({ senderFrame: mainFrame, sender }, options), true);
  assert.equal(isTrustedIpcSender({
    senderFrame: { url: 'http://localhost:5173/studio.html' },
    sender,
  }, options), false);
  assert.equal(isTrustedIpcSender({
    senderFrame: { url: 'https://evil.example/' },
    sender: { mainFrame: { url: 'https://evil.example/' } },
  }, options), false);
  assert.equal(isTrustedIpcSender(null, options), false);
});
