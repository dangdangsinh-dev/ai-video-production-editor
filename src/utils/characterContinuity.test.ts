import { describe, expect, it } from 'vitest';
import { buildCharacterContinuityPrompt } from './characterContinuity';

describe('buildCharacterContinuityPrompt', () => {
  it('returns no identity instructions when the project has no character references', () => {
    expect(buildCharacterContinuityPrompt([
      { type: 'environment', name: 'Beach', description: 'Sunset', prompt: 'Coast', consistencyLocks: [], consistencyNotes: '', personalityNotes: '', gestureNotes: '', characterSheetUrl: '', imageUrl: '', doDontRules: '', baseAge: undefined },
    ])).toBe('');
  });

  it('includes character identity constraints and excludes non-character references', () => {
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
    expect(result).toContain('Character “Đinh”');
    expect(result).toContain('Preserve exact facial identity.');
    expect(result).toContain('Do not use sandals.');
    expect(result).toContain('established appearance age of 32');
    expect(result).not.toContain('Vintage camera');
  });

  it('supports multiple characters without merging their identity records', () => {
    const result = buildCharacterContinuityPrompt([
      { type: 'character', name: 'Đinh', description: 'Man identity.', prompt: '', consistencyLocks: [], consistencyNotes: '', personalityNotes: '', gestureNotes: '', characterSheetUrl: '', imageUrl: '', doDontRules: '', baseAge: undefined },
      { type: 'character', name: 'Ninh', description: 'Woman identity.', prompt: '', consistencyLocks: [], consistencyNotes: '', personalityNotes: '', gestureNotes: '', characterSheetUrl: '', imageUrl: '', doDontRules: '', baseAge: undefined },
    ]);
    expect(result).toContain('Character “Đinh”');
    expect(result).toContain('Character “Ninh”');
  });
});
