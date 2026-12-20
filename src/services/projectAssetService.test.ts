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

test('project asset scan rejects absolute, URL, and traversal paths', () => {
  const paths = collectAssetPathsFromProjectJson(JSON.stringify({
    mediaItems: [
      { path: '../outside.mp4' },
      { path: '/etc/passwd' },
      { path: 'C:\\\\private\\\\secret.mp4' },
      { path: 'file:///private/secret.mp4' },
      { path: 'blob:https://example.invalid/id' },
      { path: 'https://example.invalid/asset.mp4' },
      { path: 'data:video/mp4;base64,AA==' },
      { path: 'media//broken.mp4' },
      { path: 'media/./broken.mp4' },
      { path: 'media/../outside.mp4' },
      { path: '.creative-studio-operation.lock/owner.json' },
      { path: 'media/.creative-studio-transaction.json' },
      { path: '..creative-studio-transaction.json.123.token.tmp' },
      { path: '.creative-studio-operation.lock.pending.123.token/owner.json' },
      { path: '.creative-studio-stale-lock.123.token/owner.json' },
      { path: '.CREATIVE-STUDIO-OPERATION.LOCK/owner.json' },
      { path: 'media/.CREATIVE-STUDIO-TRANSACTION.JSON' },
      { path: 'media\\videos\\clip.mp4' },
    ],
  }));

  assert.deepEqual(paths, ['media/videos/clip.mp4']);
});

test('project asset scan retains reference outfit and garment-piece assets', () => {
  const paths = collectAssetPathsFromProjectJson(JSON.stringify({
    references: [{
      imagePath: 'media/references/character.png',
      swimsuitBasePath: 'media/references/swimsuit-base.png',
      outfits: [{
        imagePath: 'media/outfits/casual.png',
        clothingReferencePaths: ['media/outfits/casual-ref-1.png', 'media/outfits/casual-ref-2.png'],
        multiAnglePaths: ['media/outfits/casual-angle.png'],
        garmentPieces: [{
          imagePath: 'media/outfits/jacket.png',
          referencePaths: ['media/outfits/jacket-front.png', 'media/outfits/jacket-back.png'],
        }],
      }],
    }],
  }));

  assert.deepEqual(paths, [
    'media/references/character.png',
    'media/references/swimsuit-base.png',
    'media/outfits/casual.png',
    'media/outfits/casual-ref-1.png',
    'media/outfits/casual-ref-2.png',
    'media/outfits/casual-angle.png',
    'media/outfits/jacket.png',
    'media/outfits/jacket-front.png',
    'media/outfits/jacket-back.png',
  ]);
});

test('project asset scan excludes unsafe paths inside nested outfit assets', () => {
  const paths = collectAssetPathsFromProjectJson(JSON.stringify({
    references: [{
      outfits: [{
        imagePath: '../outside.png',
        clothingReferencePaths: ['https://example.invalid/ref.png'],
        garmentPieces: [{
          imagePath: '.creative-studio-transaction.json',
          referencePaths: ['media/../outside.png', 'media/jacket-ref.png'],
        }],
      }],
    }],
  }));

  assert.deepEqual(paths, ['media/jacket-ref.png']);
});

test('project asset scan safely ignores valid JSON with an invalid root or collection shapes', () => {
  assert.deepEqual(collectAssetPathsFromProjectJson('null'), []);
  assert.deepEqual(collectAssetPathsFromProjectJson('[]'), []);
  assert.deepEqual(collectAssetPathsFromProjectJson(JSON.stringify({
    references: { imagePath: 'media/should-not-be-read.png' },
    mediaItems: 'not-an-array',
    avatars: [null, { imagePath: 'media/avatar.png' }],
    projectHub: { shotPrompts: [null, { imagePath: 'media/shot.png', contextReferences: [null, { imagePath: 'media/context.png' }] }] },
    reviewData: { shotAnnotations: [null, { imagePath: 'media/annotation.png' }] },
  })), [
    'media/avatar.png',
    'media/shot.png',
    'media/context.png',
    'media/annotation.png',
  ]);
});

test('project asset scan retains categorized moodboard image paths and ignores non-asset entries', () => {
  const paths = collectAssetPathsFromProjectJson(JSON.stringify({
    storyBible: {
      categorizedMoodboard: {
        items: [
          { id: 'image-1', kind: 'image', url: 'media/images/moodboard/lighting/key-light.png' },
          { id: 'note-1', kind: 'note', text: 'Soft key light' },
          { id: 'remote-1', kind: 'image', url: 'https://example.invalid/reference.png' },
          { id: 'unsafe-1', kind: 'image', url: '../outside.png' },
          null,
          { id: 'image-2', kind: 'image', url: 'media/images/moodboard/costume/wardrobe.png' },
        ],
      },
    },
  }));

  assert.deepEqual(paths, [
    'media/images/moodboard/lighting/key-light.png',
    'media/images/moodboard/costume/wardrobe.png',
  ]);
});

test('project asset scan retains local Set Design models, texture maps, and HDRI files', () => {
  const paths = collectAssetPathsFromProjectJson(JSON.stringify({
    setDesign: {
      assets: [
        {
          id: 'model-1',
          url: 'media/set-design/models/living-room.glb',
          material: {
            maps: {
              baseColor: 'media/set-design/textures/wall-basecolor.png',
              normal: 'media/set-design/textures/wall-normal.png',
              roughness: 'https://cdn.example.invalid/roughness.png',
            },
          },
        },
        { id: 'remote-model', url: 'https://cdn.example.invalid/model.glb' },
        { id: 'unsafe-model', url: '../outside.glb' },
      ],
      world: { hdriUrl: 'media/set-design/hdri/studio.exr' },
    },
  }));

  assert.deepEqual(paths, [
    'media/set-design/models/living-room.glb',
    'media/set-design/textures/wall-basecolor.png',
    'media/set-design/textures/wall-normal.png',
    'media/set-design/hdri/studio.exr',
  ]);
});

test('cloud staging artifacts are never collected as project assets', () => {
  assert.deepEqual(collectAssetPathsFromProjectJson(JSON.stringify({
    mediaItems: [{ path: '.creative-studio-cloud-stage-id' }, { path: 'media/real.mp4' }],
  })), ['media/real.mp4']);
});
