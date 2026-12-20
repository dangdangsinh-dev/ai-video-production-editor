import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCharacterContinuityPrompt } from './characterContinuity.ts';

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
