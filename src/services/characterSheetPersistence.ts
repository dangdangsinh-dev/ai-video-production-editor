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

/**
 * Restores Character Sheet URLs from current project paths and legacy records.
 * Path-based selection/history takes precedence. For older records, the legacy
 * URL is the selected sheet; legacy version history is only a fallback.
 */
export const restoreCharacterSheetPersistence = ({
  selectedPath,
  versionPaths = [],
  legacyUrl,
  legacyVersions = [],
  resolveAssetUrl,
}: {
  selectedPath?: string | null;
  versionPaths?: string[];
  legacyUrl?: string | null;
  legacyVersions?: string[];
  resolveAssetUrl: (value?: string | null) => string | null;
}): { characterSheetUrl: string | null; characterSheetVersions?: string[] } => {
  const characterSheetVersions = versionPaths
    .map((path) => resolveAssetUrl(path))
    .filter((value): value is string => Boolean(value));
  const resolvedLegacyUrl = legacyUrl && /^(https?:|data:|file:)/i.test(legacyUrl)
    ? resolveAssetUrl(legacyUrl)
    : null;
  const legacyCharacterSheetVersions = legacyVersions
    .filter((value) => /^(https?:|data:|file:)/i.test(value))
    .map((value) => resolveAssetUrl(value))
    .filter((value): value is string => Boolean(value));
  const hasPathBasedHistory = versionPaths.length > 0;
  const versionUrls = characterSheetVersions.length > 0
    ? characterSheetVersions
    : legacyCharacterSheetVersions;
  const selectedUrl = resolveAssetUrl(selectedPath || null) ||
    (!hasPathBasedHistory ? resolvedLegacyUrl : null);
  return {
    characterSheetUrl: resolveCharacterSheetUrl({
      selectedUrl,
      versionUrls,
      legacyUrl: resolvedLegacyUrl,
    }),
    characterSheetVersions: characterSheetVersions.length > 0
      ? characterSheetVersions
      : (legacyCharacterSheetVersions.length > 0 ? legacyCharacterSheetVersions : undefined),
  };
};
