import { test } from 'node:test';
import assert from 'node:assert/strict';
import { projectRelativePathFromFileUrl, serializeSetDesignAssetUrls } from './projectAssetUrl.ts';

test('projectRelativePathFromFileUrl handles POSIX, Windows, encoded names and rejects unsafe URLs', () => {
  assert.equal(projectRelativePathFromFileUrl('file:///work/My%20Project/assets/3d/model%20one.glb', '/work/My Project'), 'assets/3d/model one.glb');
  assert.equal(projectRelativePathFromFileUrl('file:///C:/Projects/Studio/assets/3d/model.glb', 'c:\\projects\\studio'), 'assets/3d/model.glb');
  assert.equal(projectRelativePathFromFileUrl('file:///work/Other/model.glb', '/work/Project'), null);
  assert.equal(projectRelativePathFromFileUrl('file:///work/Project-old/model.glb', '/work/Project'), null);
  assert.equal(projectRelativePathFromFileUrl('file:///work/Project/assets/%2E%2E/%2E%2E/private.glb', '/work/Project'), null);
  assert.equal(projectRelativePathFromFileUrl('file://server/share/model.glb', '/work/Project'), null);
  assert.equal(projectRelativePathFromFileUrl('https://cdn.example/model.glb', '/work/Project'), null);
  assert.equal(projectRelativePathFromFileUrl('data:model/gltf+json;base64,abc', '/work/Project'), null);
});

test('serializeSetDesignAssetUrls serializes local model, texture maps and HDRI paths without changing remote assets', () => {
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
  assert.equal(saved.assets[0].url, 'assets/3d/model.glb');
  assert.equal(saved.assets[0].material?.maps?.baseColor, 'assets/3d/base color.png');
  assert.equal(saved.assets[0].material?.maps?.normal, 'https://cdn.example/normal.png');
  assert.equal(saved.world?.hdriUrl, 'assets/3d/studio.hdr');
});

test('serializeSetDesignAssetUrls preserves external file URLs instead of treating them as project assets', () => {
  const state = {
    assets: [{
      id: 'external', name: 'External', kind: 'model' as const, url: 'file:///outside/model.glb',
      position: { x: 0, y: 0, z: 0 }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 },
    }],
    lights: [], grid: {} as never, camera: {} as never,
  };
  assert.equal(serializeSetDesignAssetUrls(state, '/work/Project').assets[0].url, 'file:///outside/model.glb');
});
