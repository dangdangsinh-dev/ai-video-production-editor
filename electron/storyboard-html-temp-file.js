'use strict';

const path = require('path');

/**
 * Allocate an isolated directory and exclusively create the HTML document used
 * by the hidden PDF renderer. Each export owns its directory, so concurrent
 * exports cannot collide even when they start in the same millisecond.
 */
const createStoryboardHtmlTempFile = async ({ fs, tempRoot, html }) => {
  if (!fs || typeof fs.mkdtemp !== 'function'
    || typeof fs.writeFile !== 'function' || typeof fs.rm !== 'function') {
    throw new TypeError('Filesystem temporary-file dependencies are required.');
  }
  if (typeof tempRoot !== 'string' || !path.isAbsolute(tempRoot)) {
    throw new TypeError('An absolute temporary directory is required.');
  }
  if (typeof html !== 'string' || html.length === 0) {
    throw new TypeError('A non-empty storyboard HTML document is required.');
  }

  const directory = await fs.mkdtemp(path.join(tempRoot, 'creative-studio-storyboard-'));
  const filePath = path.join(directory, 'storyboard.html');
  try {
    await fs.writeFile(filePath, html, { encoding: 'utf8', flag: 'wx', mode: 0o600 });
  } catch (error) {
    await fs.rm(directory, { recursive: true, force: true }).catch(() => undefined);
    throw error;
  }

  let cleaned = false;
  const cleanup = async () => {
    if (cleaned) return;
    cleaned = true;
    await fs.rm(directory, { recursive: true, force: true });
  };

  return { directory, filePath, cleanup };
};

module.exports = { createStoryboardHtmlTempFile };
