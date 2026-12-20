import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  buildCharacterSheetVersionList,
  resolveCharacterSheetUrl,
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
