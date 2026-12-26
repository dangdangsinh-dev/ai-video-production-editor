type ProjectRecord = {
  storyBible?: {
    posterUrl?: string;
    moodboard?: Array<{ url?: string }>;
    categorizedMoodboard?: { items?: Array<{ url?: string }> };
  };
  mediaItems?: Array<{ path?: string }>;
  references?: Array<{
    imagePath?: string | null;
    imageVersionPaths?: string[];
    characterSheetPath?: string | null;
    characterSheetVersionPaths?: string[];
    multiAnglePaths?: string[];
    swimsuitBasePath?: string | null;
    outfits?: Array<{
      imagePath?: string | null;
      clothingReferencePaths?: string[];
      multiAnglePaths?: string[];
      garmentPieces?: Array<{ imagePath?: string | null; referencePaths?: string[] }>;
    }>;
  }>;
  avatars?: Array<{ imagePath?: string | null }>;
  projectHub?: {
    shotPrompts?: Array<{
      imagePath?: string | null;
      imageVersionPaths?: string[];
      sketchPath?: string | null;
      startFramePath?: string | null;
      endFramePath?: string | null;
      videoPath?: string | null;
      videoVersionPaths?: string[];
      voiceoverPath?: string | null;
      motionReferencePath?: string | null;
      openPoseSourcePath?: string | null;
      openPoseReferencePath?: string | null;
      contextReferences?: Array<{ imagePath?: string | null }>;
    }>;
  };
  reviewData?: {
    shotAnnotations?: Array<{ imagePath?: string | null }>;
  };
  setDesign?: {
    assets?: Array<{ url?: string | null; material?: { maps?: Record<string, string | undefined> } }>;
    world?: { hdriUrl?: string | null };
  };
};

const normalizeRelativeAssetPath = (value?: string | null): string | null => {
  if (typeof value !== 'string' || value.length === 0 || value.includes('\0')) return null;

  // Match Electron's project-path policy: only normalized, non-empty relative
  // paths may be considered project assets. Never pass URLs or traversal paths
  // to downstream project cleanup / reconciliation code.
  const normalized = value.replace(/\\/g, '/');
  if (
    normalized.startsWith('/') ||
    /^[a-zA-Z]:/.test(normalized) ||
    /^[a-z][a-z0-9+.-]*:/i.test(normalized)
  ) return null;

  const segments = normalized.split('/');
  if (segments.some((segment) => {
    const reserved = segment.toLowerCase();
    return !segment ||
      segment === '.' ||
      segment === '..' ||
      reserved === '.creative-studio-operation.lock' ||
      reserved === '.creative-studio-transaction.json' ||
      reserved.startsWith('..creative-studio-transaction.json.') ||
      reserved.startsWith('.creative-studio-operation.lock.pending.') ||
      reserved.startsWith('.creative-studio-stale-lock') ||
      reserved.startsWith('.creative-studio-cloud-stage-');
  })) return null;
  return segments.join('/');
};

const asArray = <T>(value: unknown): T[] => Array.isArray(value) ? value as T[] : [];

const pushPath = (set: Set<string>, value?: string | null) => {
  const normalized = normalizeRelativeAssetPath(value);
  if (normalized) set.add(normalized);
};

export const collectAssetPathsFromProjectJson = (raw: string) => {
  const set = new Set<string>();
  let project: ProjectRecord;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return [];
    project = parsed as ProjectRecord;
  } catch {
    return [];
  }
  pushPath(set, project.storyBible?.posterUrl);
  asArray<{ url?: string }>(project.storyBible?.moodboard).forEach((entry) => pushPath(set, entry?.url || null));
  // Categorized moodboard items are converted from URLs to project-relative
  // paths during save; retain them to prevent live assets being marked orphaned.
  asArray<{ url?: string }>(project.storyBible?.categorizedMoodboard?.items)
    .forEach((item) => pushPath(set, item?.url || null));

  asArray<{ path?: string }>(project.mediaItems).forEach((item) => pushPath(set, item?.path || null));
  asArray<NonNullable<ProjectRecord['references']>[number]>(project.references).forEach((ref) => {
    if (!ref || typeof ref !== 'object') return;
    pushPath(set, ref.imagePath || null);
    asArray<string>(ref.imageVersionPaths).forEach((path) => pushPath(set, path || null));
    pushPath(set, ref.characterSheetPath || null);
    asArray<string>(ref.characterSheetVersionPaths).forEach((path) => pushPath(set, path || null));
    asArray<string>(ref.multiAnglePaths).forEach((path) => pushPath(set, path || null));
    pushPath(set, ref.swimsuitBasePath || null);
    asArray<NonNullable<NonNullable<ProjectRecord['references']>[number]['outfits']>[number]>(ref.outfits).forEach((outfit) => {
      if (!outfit || typeof outfit !== 'object') return;
      pushPath(set, outfit.imagePath || null);
      asArray<string>(outfit.clothingReferencePaths).forEach((path) => pushPath(set, path || null));
      asArray<string>(outfit.multiAnglePaths).forEach((path) => pushPath(set, path || null));
      asArray<NonNullable<NonNullable<NonNullable<ProjectRecord['references']>[number]['outfits']>[number]['garmentPieces']>[number]>(outfit.garmentPieces).forEach((piece) => {
        if (!piece || typeof piece !== 'object') return;
        pushPath(set, piece.imagePath || null);
        asArray<string>(piece.referencePaths).forEach((path) => pushPath(set, path || null));
      });
    });
  });
  asArray<NonNullable<ProjectRecord['avatars']>[number]>(project.avatars).forEach((avatar) => {
    if (avatar && typeof avatar === 'object') pushPath(set, avatar.imagePath || null);
  });

  asArray<NonNullable<NonNullable<ProjectRecord['projectHub']>['shotPrompts']>[number]>(project.projectHub?.shotPrompts).forEach((shot) => {
    if (!shot || typeof shot !== 'object') return;
    pushPath(set, shot.imagePath || null);
    asArray<string>(shot.imageVersionPaths).forEach((path) => pushPath(set, path || null));
    pushPath(set, shot.sketchPath || null);
    pushPath(set, shot.startFramePath || null);
    pushPath(set, shot.endFramePath || null);
    pushPath(set, shot.videoPath || null);
    asArray<string>(shot.videoVersionPaths).forEach(path => pushPath(set, path || null));
    pushPath(set, shot.voiceoverPath || null);
    pushPath(set, shot.motionReferencePath || null);
    pushPath(set, shot.openPoseSourcePath || null);
    pushPath(set, shot.openPoseReferencePath || null);
    asArray<NonNullable<NonNullable<NonNullable<ProjectRecord['projectHub']>['shotPrompts']>[number]['contextReferences']>[number]>(shot.contextReferences).forEach((ctx) => {
      if (ctx && typeof ctx === 'object') pushPath(set, ctx.imagePath || null);
    });
  });

  asArray<NonNullable<NonNullable<ProjectRecord['reviewData']>['shotAnnotations']>[number]>(project.reviewData?.shotAnnotations).forEach((annotation) => {
    if (annotation && typeof annotation === 'object') pushPath(set, annotation.imagePath || null);
  });

  // Set Design may persist imported models and local texture/HDRI paths.
  // normalizeRelativeAssetPath excludes remote URLs, data URLs, and traversal.
  asArray<NonNullable<NonNullable<ProjectRecord['setDesign']>['assets']>[number]>(project.setDesign?.assets)
    .forEach((asset) => {
      if (!asset || typeof asset !== 'object') return;
      pushPath(set, asset.url || null);
      if (asset.material?.maps && typeof asset.material.maps === 'object') {
        Object.values(asset.material.maps).forEach((mapPath) => pushPath(set, mapPath || null));
      }
    });
  pushPath(set, project.setDesign?.world?.hdriUrl || null);

  return Array.from(set);
};
