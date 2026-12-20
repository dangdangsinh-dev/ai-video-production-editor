export const fileUrlToPath = (url: string): string => {
  const parsed = new URL(url);
  if (parsed.protocol !== 'file:') throw new Error('Expected a local file URL.');
  if (parsed.hostname && parsed.hostname !== 'localhost') {
    throw new Error('Network file URLs are not supported.');
  }
  let filePath = decodeURIComponent(parsed.pathname);
  if (/^\/[A-Za-z]:/.test(filePath)) filePath = filePath.slice(1);
  if (!filePath) throw new Error('Local file URL has no path.');
  return filePath;
};

export const inferLocalImageMimeType = (filePath: string): string => {
  const extension = filePath.split('.').pop()?.toLowerCase();
  const mimeTypes: Record<string, string> = {
    avif: 'image/avif',
    bmp: 'image/bmp',
    gif: 'image/gif',
    jpeg: 'image/jpeg',
    jpg: 'image/jpeg',
    png: 'image/png',
    webp: 'image/webp',
  };
  return extension ? mimeTypes[extension] || 'application/octet-stream' : 'application/octet-stream';
};
