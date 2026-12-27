/** Opt-in visual preference, independent of the existing dark/light theme. */
export type CreativeLook = 'classic' | 'modern';
export const CREATIVE_LOOK_KEY = 'creative_studio_look_v1';
type StorageRead = { getItem(key: string): string | null };
type StorageWrite = { setItem(key: string, value: string): void };

export const readCreativeLook = (storage?: StorageRead): CreativeLook => {
  try { return storage?.getItem(CREATIVE_LOOK_KEY) === 'modern' ? 'modern' : 'classic'; }
  catch { return 'classic'; }
};

export const persistCreativeLook = (storage: StorageWrite | undefined, look: CreativeLook): boolean => {
  if (!storage) return false;
  try { storage.setItem(CREATIVE_LOOK_KEY, look === 'modern' ? 'modern' : 'classic'); return true; }
  catch { return false; }
};

/** Classic deletes the opt-in flag; never changes the original theme attribute. */
export function applyCreativeLook(dataset: { [key: string]: string | undefined }, look: CreativeLook): void {
  if (look === 'modern') dataset.creativeLook = 'modern';
  else delete dataset.creativeLook;
}
