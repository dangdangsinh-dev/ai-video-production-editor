import type { SetDesignState } from '../types';
import { fileUrlToPath } from '../utils/localFileUrl.ts';

export const projectRelativePathFromFileUrl = (value: string, folderPath: string): string | null => {
  if (!/^file:/i.test(value) || !folderPath.trim()) return null;
  let absolutePath: string;
  try { absolutePath = fileUrlToPath(value); } catch { return null; }

  const normalize = (input: string) => {
    const slashPath = input.replace(/\\/g, '/').replace(/\/{2,}/g, '/');
    const drivePath = /^[a-z]:\//i.test(slashPath);
    const trimmed = slashPath.replace(/\/+$/, '');
    return { path: trimmed || (drivePath ? slashPath.slice(0, 3) : '/'), caseInsensitive: drivePath };
  };

  const root = normalize(folderPath);
  const target = normalize(absolutePath);
  const comparableRoot = root.caseInsensitive ? root.path.toLowerCase() : root.path;
  const comparableTarget = root.caseInsensitive ? target.path.toLowerCase() : target.path;
  const prefix = comparableRoot === '/' ? '/' : comparableRoot + '/';
  if (!comparableTarget.startsWith(prefix)) return null;

  const relativePath = target.path.slice(root.path === '/' ? 1 : root.path.length + 1);
  const segments = relativePath.split('/');
  if (!relativePath || segments.some((segment) =>
    !segment || segment === '.' || segment === '..' || /^[a-z]:$/i.test(segment)
  ) || /[\u0000-\u001f\u007f]/.test(relativePath)) return null;
  return segments.join('/');
};

const serializeAssetUrl = (value: string | undefined, folderPath: string) => {
  if (!value || !/^file:/i.test(value)) return value;
  return projectRelativePathFromFileUrl(value, folderPath) || value;
};

export const serializeSetDesignAssetUrls = <T extends SetDesignState | null | undefined>(
  setDesign: T,
  folderPath: string,
): T => {
  if (!setDesign) return setDesign;
  return {
    ...setDesign,
    assets: setDesign.assets.map((asset) => ({
      ...asset,
      url: serializeAssetUrl(asset.url, folderPath),
      material: asset.material?.maps
        ? {
            ...asset.material,
            maps: Object.fromEntries(Object.entries(asset.material.maps).map(([role, url]) => [
              role, serializeAssetUrl(url, folderPath),
            ])),
          }
        : asset.material,
    })),
    world: setDesign.world
      ? { ...setDesign.world, hdriUrl: serializeAssetUrl(setDesign.world.hdriUrl, folderPath) }
      : setDesign.world,
  } as T;
};
