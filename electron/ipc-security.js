const path = require('path');
const { fileURLToPath } = require('url');

const DEFAULT_DEV_PORTS = ['5173', '5174'];
const DEFAULT_DEV_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]']);

const isTrustedStudioUrl = (rawUrl, {
  isPackaged = false,
  packagedEntryPath,
  devHosts = DEFAULT_DEV_HOSTS,
  devPorts = DEFAULT_DEV_PORTS,
} = {}) => {
  try {
    const url = new URL(rawUrl);

    if (isPackaged) {
      if (url.protocol !== 'file:' || !packagedEntryPath) return false;
      return path.resolve(fileURLToPath(url)) === path.resolve(packagedEntryPath);
    }

    return url.protocol === 'http:'
      && devHosts.has(url.hostname)
      && devPorts.includes(url.port)
      && url.pathname === '/studio.html';
  } catch (_error) {
    return false;
  }
};

const isTrustedIpcSender = (event, options) => {
  const frame = event && event.senderFrame;
  return Boolean(
    frame
    && event.sender
    && frame === event.sender.mainFrame
    && isTrustedStudioUrl(frame.url, options)
  );
};

module.exports = { isTrustedStudioUrl, isTrustedIpcSender };
