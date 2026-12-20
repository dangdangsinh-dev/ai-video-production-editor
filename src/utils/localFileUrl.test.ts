import test from 'node:test';
import assert from 'node:assert/strict';
import { fileUrlToPath, inferLocalImageMimeType } from './localFileUrl.ts';

test('decodes local file URLs and preserves Windows drive paths', () => {
  assert.equal(fileUrlToPath('file:///home/user/Character%20Sheet.png'), '/home/user/Character Sheet.png');
  assert.equal(fileUrlToPath('file:///C:/Projects/Character%20Sheet.png'), 'C:/Projects/Character Sheet.png');
});

test('rejects non-file and remote file URLs', () => {
  assert.throws(() => fileUrlToPath('https://example.com/image.png'), /local file URL/);
  assert.throws(() => fileUrlToPath('file://server/share/image.png'), /Network file URLs/);
});

test('infers supported image MIME types and safely falls back for unknown extensions', () => {
  assert.equal(inferLocalImageMimeType('/project/face.PNG'), 'image/png');
  assert.equal(inferLocalImageMimeType('/project/face.webp'), 'image/webp');
  assert.equal(inferLocalImageMimeType('/project/face.unknown'), 'application/octet-stream');
});
