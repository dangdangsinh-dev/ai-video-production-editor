import { test } from 'node:test';
import assert from 'node:assert/strict';
import { collectAssetPathsFromProjectJson } from './projectAssetService.ts';

test('project asset scan includes canonical character sheet and every saved sheet version', () => {
  const paths = collectAssetPathsFromProjectJson(JSON.stringify({
    references: [{
      imagePath: 'media/images/references/character_dinh.png',
      imageVersionPaths: ['media/images/references/character_dinh_v1.png'],
      characterSheetPath: 'media/images/references/sheets/character_dinh_sheet_v2.png',
      characterSheetVersionPaths: [
        'media/images/references/sheets/character_dinh_sheet_v1.png',
        'media/images/references/sheets/character_dinh_sheet_v2.png',
      ],
      multiAnglePaths: ['media/images/references/angles/character_dinh_angle_1.png'],
    }],
  }));

  assert.deepEqual(paths, [
    'media/images/references/character_dinh.png',
    'media/images/references/character_dinh_v1.png',
    'media/images/references/sheets/character_dinh_sheet_v2.png',
    'media/images/references/sheets/character_dinh_sheet_v1.png',
    'media/images/references/angles/character_dinh_angle_1.png',
  ]);
});

test('legacy character sheet URLs are not treated as project-relative asset paths', () => {
  const paths = collectAssetPathsFromProjectJson(JSON.stringify({
    references: [{
      characterSheetUrl: 'https://example.invalid/sheet.png',
      characterSheetVersions: ['data:image/png;base64,AA=='],
    }],
  }));
  assert.deepEqual(paths, []);
});
