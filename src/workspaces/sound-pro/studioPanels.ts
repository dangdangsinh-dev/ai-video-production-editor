/** Local UI preference, not part of project soundMix or export settings. */
export type StudioPanel = 'library' | 'controls' | 'stems';
export type StudioPanels = Record<StudioPanel, boolean>;
export type StudioPanelState = { visible: StudioPanels; focus: boolean };
export type StudioPanelAction =
  | { type: 'toggle'; panel: StudioPanel }
  | { type: 'focus' }
  | { type: 'showAll' };
export const STUDIO_PANELS_KEY = 'creative_sound_studio_panels_v1';
export const allStudioPanels = (): StudioPanels => ({ library: true, controls: true, stems: true });
export function loadStudioPanels(storage?: { getItem(key: string): string | null }): StudioPanelState {
  const visible = allStudioPanels();
  try {
    const raw = JSON.parse(storage?.getItem(STUDIO_PANELS_KEY) ?? 'null');
    for (const key of Object.keys(visible) as StudioPanel[]) {
      if (typeof raw?.[key] === 'boolean') visible[key] = raw[key];
    }
  } catch { /* use safe defaults */ }
  return { visible, focus: false };
}
export function saveStudioPanels(storage: { setItem(key: string, value: string): void } | undefined, state: StudioPanelState): void {
  try { storage?.setItem(STUDIO_PANELS_KEY, JSON.stringify(state.visible)); } catch { /* session-only */ }
}
export function studioPanelReducer(state: StudioPanelState, action: StudioPanelAction): StudioPanelState {
  if (action.type === 'focus') return { ...state, focus: !state.focus };
  if (action.type === 'showAll') return { visible: allStudioPanels(), focus: false };
  return { visible: { ...state.visible, [action.panel]: !state.visible[action.panel] }, focus: false };
}
export const isStudioPanelVisible = (state: StudioPanelState, panel: StudioPanel): boolean =>
  !state.focus && state.visible[panel];
