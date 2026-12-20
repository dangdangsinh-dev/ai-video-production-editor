type ProjectRecord = {
  storyBible?: {
    posterUrl?: string;
    moodboard?: Array<{ url?: string }>;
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
      reserved.startsWith('.creative-studio-stale-lock');
  })) return null;
  return segments.join('/');
};

const pushPath = (set: Set<string>, value?: string | null) => {
  const normalized = normalizeRelativeAssetPath(value);
  if (normalized) set.add(normalized);
};

export const collectAssetPathsFromProjectJson = (raw: string) => {
  const set = new Set<string>();
  let project: ProjectRecord;
  try {
    project = JSON.parse(raw) as ProjectRecord;
  } catch {
    return [];
  }
  pushPath(set, project.storyBible?.posterUrl);
  project.storyBible?.moodboard?.forEach((entry) => pushPath(set, entry.url || null));

  project.mediaItems?.forEach((item) => pushPath(set, item.path || null));
  project.references?.forEach((ref) => {
    pushPath(set, ref.imagePath || null);
    ref.imageVersionPaths?.forEach((path) => pushPath(set, path || null));
    pushPath(set, ref.characterSheetPath || null);
    ref.characterSheetVersionPaths?.forEach((path) => pushPath(set, path || null));
    ref.multiAnglePaths?.forEach((path) => pushPath(set, path || null));
    pushPath(set, ref.swimsuitBasePath || null);
    ref.outfits?.forEach((outfit) => {
      pushPath(set, outfit.imagePath || null);
      outfit.clothingReferencePaths?.forEach((path) => pushPath(set, path || null));
      outfit.multiAnglePaths?.forEach((path) => pushPath(set, path || null));
      outfit.garmentPieces?.forEach((piece) => {
        pushPath(set, piece.imagePath || null);
        piece.referencePaths?.forEach((path) => pushPath(set, path || null));
      });
    });
  });
  project.avatars?.forEach((avatar) => pushPath(set, avatar.imagePath || null));

  project.projectHub?.shotPrompts?.forEach((shot) => {
    pushPath(set, shot.imagePath || null);
    shot.imageVersionPaths?.forEach((path) => pushPath(set, path || null));
    pushPath(set, shot.sketchPath || null);
    pushPath(set, shot.startFramePath || null);
    pushPath(set, shot.endFramePath || null);
    pushPath(set, shot.videoPath || null);
    pushPath(set, shot.voiceoverPath || null);
    pushPath(set, shot.motionReferencePath || null);
    pushPath(set, shot.openPoseSourcePath || null);
    pushPath(set, shot.openPoseReferencePath || null);
    shot.contextReferences?.forEach((ctx) => pushPath(set, ctx.imagePath || null));
  });

  project.reviewData?.shotAnnotations?.forEach((annotation) => pushPath(set, annotation.imagePath || null));

  return Array.from(set);
};
