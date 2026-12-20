import { describe, expect, it } from 'vitest';
import { projectRelativePathFromFileUrl, serializeSetDesignAssetUrls } from './projectAssetUrl';

describe('projectRelativePathFromFileUrl', () => {
  it('converts an in-project POSIX file URL and decodes encoded names', () => {
    expect(projectRelativePathFromFileUrl('file:///work/My%20Project/assets/3d/model%20one.glb', '/work/My Project'))
      .toBe('assets/3d/model one.glb');
  });
  it('converts an in-project Windows file URL case-insensitively', () => {
    expect(projectRelativePathFromFileUrl('file:///C:/Projects/Studio/assets/3d/model.glb', 'c:\\projects\\studio'))
      .toBe('assets/3d/model.glb');
  });
  it('does not convert files outside the project or sibling-prefix paths', () => {
    expect(projectRelativePathFromFileUrl('file:///work/Other/model.glb', '/work/Project')).toBeNull();
    expect(projectRelativePathFromFileUrl('file:///work/Project-old/model.glb', '/work/Project')).toBeNull();
  });
  it('rejects traversal and unsupported network file URLs', () => {
    expect(projectRelativePathFromFileUrl('file:///work/Project/assets/%2E%2E/private.glb', '/work/Project')).toBeNull();
    expect(projectRelativePathFromFileUrl('file://server/share/model.glb', '/work/Project')).toBeNull();
  });
  it('does not convert non-file URLs', () => {
    expect(projectRelativePathFromFileUrl('https://cdn.example/model.glb', '/work/Project')).toBeNull();
    expect(projectRelativePathFromFileUrl('data:model/gltf+json;base64,abc', '/work/Project')).toBeNull();
  });
});

describe('serializeSetDesignAssetUrls', () => {
  it('serializes local model, texture maps and HDRI paths without changing remote assets', () => {
    const state = {
      assets: [{
        id: 'model', name: 'Model', kind: 'model' as const,
        url: 'file:///work/Project/assets/3d/model.glb',
        position: { x: 0, y: 0, z: 0 }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 },
        material: { maps: {
          baseColor: 'file:///work/Project/assets/3d/base%20color.png',
          normal: 'https://cdn.example/normal.png',
        } },
      }],
      lights: [], grid: {} as never, camera: {} as never,
      world: { color: '#ffffff', strength: 1, hdriUrl: 'file:///work/Project/assets/3d/studio.hdr' },
    };
    const saved = serializeSetDesignAssetUrls(state, '/work/Project');
    expect(saved.assets[0].url).toBe('assets/3d/model.glb');
    expect(saved.assets[0].material?.maps?.baseColor).toBe('assets/3d/base color.png');
    expect(saved.assets[0].material?.maps?.normal).toBe('https://cdn.example/normal.png');
    expect(saved.world?.hdriUrl).toBe('assets/3d/studio.hdr');
  });
  it('preserves external file URLs instead of treating them as project assets', () => {
    const state = {
      assets: [{
        id: 'external', name: 'External', kind: 'model' as const, url: 'file:///outside/model.glb',
        position: { x: 0, y: 0, z: 0 }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 },
      }],
      lights: [], grid: {} as never, camera: {} as never,
    };
    expect(serializeSetDesignAssetUrls(state, '/work/Project').assets[0].url).toBe('file:///outside/model.glb');
  });
});
