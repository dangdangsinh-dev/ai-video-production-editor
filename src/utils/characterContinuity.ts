import type { ReferenceItem } from '../types';

const clean = (value: unknown): string => typeof value === 'string' ? value.trim() : '';

/**
 * Builds project-scoped identity and continuity constraints for video prompts.
 * Only character records passed by the active project are considered.
 */
export const buildCharacterContinuityPrompt = (
  references: Pick<ReferenceItem,
    'type' | 'name' | 'description' | 'prompt' | 'consistencyLocks' |
    'consistencyNotes' | 'personalityNotes' | 'gestureNotes' | 'characterSheetUrl' |
    'imageUrl' | 'doDontRules' | 'baseAge'
  >[],
): string => {
  const characters = references.filter((entry) => entry.type === 'character');
  if (characters.length === 0) return '';

  const blocks = characters.map((character) => {
    const details = [
      clean(character.description),
      clean(character.prompt),
      clean(character.consistencyNotes),
      clean(character.personalityNotes),
      clean(character.gestureNotes),
      clean(character.doDontRules),
      ...(character.consistencyLocks || []).map(clean),
      typeof character.baseAge === 'number' && Number.isFinite(character.baseAge)
        ? `Maintain the established appearance age of ${character.baseAge}.`
        : '',
    ].filter(Boolean);
    return `Character “${clean(character.name) || 'Unnamed character'}”: ${details.join(' ')}`;
  });

  return [
    'CHARACTER CONTINUITY — treat the active project character references as identity constraints.',
    'Preserve each character’s established face, facial proportions, hair, age, defining features and approved wardrobe. Do not substitute a lookalike or blend identities. Keep character identity consistent across shots.',
    ...blocks,
  ].join('\n');
};
