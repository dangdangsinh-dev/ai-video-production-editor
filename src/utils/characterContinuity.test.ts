import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCharacterContinuityPrompt, getPixverseReferenceName, getPixverseReferenceType, prioritizeCharacterReferenceItems, selectCharacterReferencesForPrompt } from './characterContinuity.ts';

test('returns no identity instructions when the project has no character references', () => {
  assert.equal(buildCharacterContinuityPrompt([
    { type: 'environment', name: 'Beach', description: 'Sunset', prompt: 'Coast', consistencyLocks: [], consistencyNotes: '', personalityNotes: '', gestureNotes: '', characterSheetUrl: '', imageUrl: '', doDontRules: '', baseAge: undefined },
  ]), '');
});

test('includes character identity constraints and excludes non-character references', () => {
  const result = buildCharacterContinuityPrompt([
    {
      type: 'character', name: 'Đinh', description: 'Short black hair and balanced oval face.',
      prompt: 'Blue short-sleeve shirt, long dress trousers and formal shoes.',
      consistencyLocks: ['Preserve exact facial identity.'], consistencyNotes: 'Do not change hairstyle.',
      personalityNotes: 'Calm and thoughtful.', gestureNotes: 'Restrained gestures.',
      characterSheetUrl: 'file:///project/character-sheet.png', imageUrl: 'file:///project/base.png',
      doDontRules: 'Do not use sandals.', baseAge: 32,
    },
    { type: 'prop', name: 'Camera', description: 'Vintage camera', prompt: '', consistencyLocks: [], consistencyNotes: '', personalityNotes: '', gestureNotes: '', characterSheetUrl: '', imageUrl: '', doDontRules: '', baseAge: undefined },
  ]);
  assert.match(result, /Character “Đinh”/);
  assert.match(result, /Preserve exact facial identity\./);
  assert.match(result, /Do not use sandals\./);
  assert.match(result, /established appearance age of 32/);
  assert.doesNotMatch(result, /Vintage camera/);
});

test('supports multiple characters without merging their identity records', () => {
  const result = buildCharacterContinuityPrompt([
    { type: 'character', name: 'Đinh', description: 'Man identity.', prompt: '', consistencyLocks: [], consistencyNotes: '', personalityNotes: '', gestureNotes: '', characterSheetUrl: '', imageUrl: '', doDontRules: '', baseAge: undefined },
    { type: 'character', name: 'Ninh', description: 'Woman identity.', prompt: '', consistencyLocks: [], consistencyNotes: '', personalityNotes: '', gestureNotes: '', characterSheetUrl: '', imageUrl: '', doDontRules: '', baseAge: undefined },
  ]);
  assert.match(result, /Character “Đinh”/);
  assert.match(result, /Character “Ninh”/);
});


test('selects only explicitly named characters in a multi-character prompt', () => {
  const characters = [
    { type: 'character' as const, name: 'Đinh' },
    { type: 'character' as const, name: 'Ninh' },
    { type: 'environment' as const, name: 'Resort' },
  ];
  assert.deepEqual(selectCharacterReferencesForPrompt(characters, 'Đinh gặp Ninh ở resort.'), characters.slice(0, 2));
  assert.deepEqual(selectCharacterReferencesForPrompt(characters, 'Cảnh hoàng hôn bên biển.'), []);
});

test('automatically selects the sole character in a single-character project', () => {
  const characters = [{ type: 'character' as const, name: 'Đinh' }];
  assert.deepEqual(selectCharacterReferencesForPrompt(characters, 'A quiet walk at sunset.'), characters);
});

test('matches character names as whole names rather than substrings', () => {
  const characters = [
    { type: 'character' as const, name: 'An' },
    { type: 'character' as const, name: 'An Bình' },
  ];
  assert.deepEqual(selectCharacterReferencesForPrompt(characters, 'An Bình bước vào phòng.'), [characters[1]]);
});


test('PixVerse marks character identity sheets as subjects, not backgrounds', () => {
  assert.equal(getPixverseReferenceType('file:///sheet-dinh.png', 2, 'file:///start.png', ['file:///sheet-dinh.png']), 'subject');
  assert.equal(getPixverseReferenceType('file:///storyboard.png', 1, 'file:///start.png', ['file:///sheet-dinh.png']), 'background');
  assert.equal(getPixverseReferenceType('file:///start.png', 0, 'file:///start.png', []), 'subject');
});


test('provider reference limits preserve start frame and selected character identities before optional storyboards', () => {
  const primary = [{ url: 'start-frame' }];
  const identities = [{ url: 'dinh-sheet' }, { url: 'ninh-sheet' }];
  const storyboards = [{ url: 'board-1' }, { url: 'board-2' }, { url: 'board-3' }];
  assert.deepEqual(
    prioritizeCharacterReferenceItems(primary, identities, storyboards, 4).map((item) => item.url),
    ['start-frame', 'dinh-sheet', 'ninh-sheet', 'board-1'],
  );
});

test('provider reference prioritization deduplicates URLs and handles invalid limits', () => {
  const primary = [{ url: 'start-frame' }];
  const identities = [{ url: 'dinh-sheet' }, { url: 'start-frame' }];
  const storyboards = [{ url: 'board-1' }];
  assert.deepEqual(
    prioritizeCharacterReferenceItems(primary, identities, storyboards, 9).map((item) => item.url),
    ['start-frame', 'dinh-sheet', 'board-1'],
  );
  assert.deepEqual(prioritizeCharacterReferenceItems(primary, identities, storyboards, -1), []);
});


test('PixVerse reference names preserve character identity labels when no start frame is supplied', () => {
  const identities = ['file:///sheet-dinh.png', 'file:///sheet-ninh.png'];
  assert.equal(getPixverseReferenceName(identities[0], 0, '', identities), 'character_1');
  assert.equal(getPixverseReferenceName(identities[1], 1, '', identities), 'character_2');
  assert.equal(getPixverseReferenceName('file:///start.png', 0, 'file:///start.png', identities), 'subject');
  assert.equal(getPixverseReferenceName('file:///board.png', 2, '', identities), 'background_3');
});

test('PixVerse start frame takes the subject label even if also present in identity list', () => {
  assert.equal(
    getPixverseReferenceName('file:///shared.png', 0, 'file:///shared.png', ['file:///shared.png']),
    'subject',
  );
});
