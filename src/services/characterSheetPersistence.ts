/**
 * Pure helpers shared by project save/load for Character Sheet assets.
 * Keep the selected sheet distinct from the ordered history of versions.
 */
export const buildCharacterSheetVersionList = (
  currentUrl?: string | null,
  versions: Array<string | null | undefined> = [],
): string[] => {
  const result = versions.filter((value): value is string => typeof value === 'string' && value.length > 0);
  if (currentUrl && !result.includes(currentUrl)) result.push(currentUrl);
  return result;
};

export const selectCharacterSheetVersionIndex = (
  currentUrl: string | null | undefined,
  versions: string[],
): number => {
  if (versions.length === 0) return -1;
  const selected = currentUrl ? versions.indexOf(currentUrl) : -1;
  return selected >= 0 ? selected : versions.length - 1;
};

export const resolveCharacterSheetUrl = ({
  selectedUrl,
  versionUrls,
  legacyUrl,
}: {
  selectedUrl?: string | null;
  versionUrls: string[];
  legacyUrl?: string | null;
}): string | null => selectedUrl || versionUrls[versionUrls.length - 1] || legacyUrl || null;
