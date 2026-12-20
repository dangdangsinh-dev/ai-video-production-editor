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


/**
 * Selects only characters explicitly named in the current prompt.
 * A single-character project is unambiguous and can use its sole character
 * without requiring the user to repeat the name in every prompt.
 */
export const selectCharacterReferencesForPrompt = <T extends Pick<ReferenceItem, 'type' | 'name'>>(
  references: T[],
  prompt: string,
): T[] => {
  const characters = references.filter((entry) => entry.type === 'character' && clean(entry.name));
  if (characters.length <= 1) return characters;

  const normalizedPrompt = clean(prompt).normalize('NFC').toLocaleLowerCase();
  if (!normalizedPrompt) return [];

  return characters.filter((character) => {
    const name = clean(character.name).normalize('NFC').toLocaleLowerCase();
    let searchFrom = 0;
    while (searchFrom < normalizedPrompt.length) {
      const index = normalizedPrompt.indexOf(name, searchFrom);
      if (index < 0) return false;
      const before = Array.from(normalizedPrompt.slice(0, index)).at(-1) || '';
      const after = Array.from(normalizedPrompt.slice(index + name.length))[0] || '';
      const isWordCharacter = (value: string) => Boolean(value && /[\p{L}\p{N}]/u.test(value));
      const isPrefixOfAnotherCharacterName = characters.some((other) => {
        const otherName = clean(other.name).normalize('NFC').toLocaleLowerCase();
        return otherName.length > name.length &&
          otherName.startsWith(name) &&
          normalizedPrompt.slice(index, index + otherName.length) === otherName;
      });
      if (!isPrefixOfAnotherCharacterName && !isWordCharacter(before) && !isWordCharacter(after)) return true;
      searchFrom = index + name.length;
    }
    return false;
  });
};

/** PixVerse C1 treats identity anchors as subjects, not scene backgrounds. */
export const getPixverseReferenceType = (
  url: string,
  index: number,
  primaryReferenceUrl: string,
  characterSheetUrls: string[],
): 'subject' | 'background' => (
  index === 0 || url === primaryReferenceUrl || characterSheetUrls.includes(url)
    ? 'subject'
    : 'background'
);


/**
 * Builds a bounded provider reference list without allowing optional storyboard
 * images to displace the start frame or explicitly selected character identities.
 */
export const prioritizeCharacterReferenceItems = <T extends { url: string }>(
  primary: T[],
  identities: T[],
  storyboards: T[],
  limit: number,
): T[] => {
  const max = Number.isFinite(limit) ? Math.max(0, Math.floor(limit)) : 0;
  const seen = new Set<string>();
  const ordered: T[] = [];
  for (const item of [...primary, ...identities, ...storyboards]) {
    const url = clean(item?.url);
    if (!url || seen.has(url) || ordered.length >= max) continue;
    seen.add(url);
    ordered.push(item);
  }
  return ordered;
};


/** Assigns stable, semantically correct PixVerse reference names. */
export const getPixverseReferenceName = (
  url: string,
  index: number,
  primaryReferenceUrl: string,
  characterSheetUrls: string[],
): string => {
  if (primaryReferenceUrl && url === primaryReferenceUrl) return 'subject';
  const characterIndex = characterSheetUrls.indexOf(url);
  if (characterIndex >= 0) return `character_${characterIndex + 1}`;
  return `background_${index + 1}`;
};
