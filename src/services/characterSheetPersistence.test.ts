import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  buildCharacterSheetVersionList,
  resolveCharacterSheetUrl,
  restoreCharacterSheetPersistence,
  selectCharacterSheetVersionIndex,
} from './characterSheetPersistence.ts';

test('save includes current Character Sheet when it is not already in version history', () => {
  assert.deepEqual(buildCharacterSheetVersionList('file:///sheet-v3.png', [
    'file:///sheet-v1.png',
    'file:///sheet-v2.png',
  ]), [
    'file:///sheet-v1.png',
    'file:///sheet-v2.png',
    'file:///sheet-v3.png',
  ]);
});

test('save preserves existing version order and avoids duplicate current sheet', () => {
  assert.deepEqual(buildCharacterSheetVersionList('file:///sheet-v2.png', [
    'file:///sheet-v1.png',
    'file:///sheet-v2.png',
  ]), ['file:///sheet-v1.png', 'file:///sheet-v2.png']);
});

test('save selects the exact current sheet version, not simply the newest one', () => {
  const versions = ['sheet-v1', 'sheet-v2', 'sheet-v3'];
  assert.equal(selectCharacterSheetVersionIndex('sheet-v2', versions), 1);
  assert.equal(selectCharacterSheetVersionIndex('missing', versions), 2);
  assert.equal(selectCharacterSheetVersionIndex(null, []), -1);
});

test('load prefers the selected sheet, then newest saved version, then legacy URL', () => {
  assert.equal(resolveCharacterSheetUrl({
    selectedUrl: 'file:///selected.png',
    versionUrls: ['file:///v1.png', 'file:///v2.png'],
    legacyUrl: 'file:///legacy.png',
  }), 'file:///selected.png');
  assert.equal(resolveCharacterSheetUrl({
    selectedUrl: null,
    versionUrls: ['file:///v1.png', 'file:///v2.png'],
    legacyUrl: 'file:///legacy.png',
  }), 'file:///v2.png');
  assert.equal(resolveCharacterSheetUrl({
    selectedUrl: null,
    versionUrls: [],
    legacyUrl: 'file:///legacy.png',
  }), 'file:///legacy.png');
});


test('save and reopen restores the selected Character Sheet and ordered version history', () => {
  const savedPaths = ['references/dinh/sheet-v1.png', 'references/dinh/sheet-v2.png'];
  const selectedPath = savedPaths[0];
  const restored = restoreCharacterSheetPersistence({
    selectedPath,
    versionPaths: savedPaths,
    resolveAssetUrl: (path) => path ? `file:///project/${path}` : null,
  });
  assert.equal(restored.characterSheetUrl, 'file:///project/references/dinh/sheet-v1.png');
  assert.deepEqual(restored.characterSheetVersions, [
    'file:///project/references/dinh/sheet-v1.png',
    'file:///project/references/dinh/sheet-v2.png',
  ]);
});

test('reopen falls back to newest saved sheet when selected path is missing', () => {
  const restored = restoreCharacterSheetPersistence({
    selectedPath: 'references/missing.png',
    versionPaths: ['references/v1.png', 'references/v2.png'],
    resolveAssetUrl: (path) => path?.includes('missing') ? null : (path ? `file:///project/${path}` : null),
  });
  assert.equal(restored.characterSheetUrl, 'file:///project/references/v2.png');
});

test('reopen preserves the selected legacy Character Sheet when multiple legacy versions exist', () => {
  const restored = restoreCharacterSheetPersistence({
    legacyUrl: 'https://cdn.example.test/v2-selected.png',
    legacyVersions: [
      'https://cdn.example.test/v1.png',
      'https://cdn.example.test/v2-selected.png',
      'https://cdn.example.test/v3-newer.png',
      'invalid-relative-path',
    ],
    resolveAssetUrl: (path) => path || null,
  });
  assert.equal(restored.characterSheetUrl, 'https://cdn.example.test/v2-selected.png');
  assert.deepEqual(restored.characterSheetVersions, [
    'https://cdn.example.test/v1.png',
    'https://cdn.example.test/v2-selected.png',
    'https://cdn.example.test/v3-newer.png',
  ]);
});
