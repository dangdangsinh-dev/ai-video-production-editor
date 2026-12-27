/** Local UI preference, not part of project soundMix or export settings. */
export type StudioPanel = 'library' | 'controls' | 'stems';
export type StudioPanels = Record<StudioPanel, boolean>;
export type StudioSide = 'library' | 'controls';
export type StudioWidths = Record<StudioSide, number>;
export const STUDIO_WIDTH_MIN = 160;
export const STUDIO_WIDTH_MAX = 480;
export const defaultStudioWidths = (): StudioWidths => ({ library: 260, controls: 280 });
export function clampStudioWidth(width: number, fallback: number): number {
  return Number.isFinite(width) ? Math.min(STUDIO_WIDTH_MAX, Math.max(STUDIO_WIDTH_MIN, Math.round(width))) : fallback;
}
export function studioWidthFromDrag(side: StudioSide, startWidth: number, deltaX: number): number {
  return clampStudioWidth(startWidth + (side === 'library' ? deltaX : -deltaX), startWidth);
}
export function studioWidthFromKey(side: StudioSide, width: number, key: string, step = 16): number | undefined {
  if (key === 'Home') return STUDIO_WIDTH_MIN;
  if (key === 'End') return STUDIO_WIDTH_MAX;
  if (key === 'ArrowLeft' || key === 'ArrowRight') return studioWidthFromDrag(side, width, key === 'ArrowLeft' ? -step : step);
  return undefined;
}
export type StudioPanelState = { visible: StudioPanels; widths: StudioWidths; focus: boolean };
export type StudioPanelAction =
  | { type: 'toggle'; panel: StudioPanel }
  | { type: 'resize'; panel: StudioSide; width: number }
  | { type: 'resetWidths' }
  | { type: 'focus' }
  | { type: 'showAll' };
export const STUDIO_WIDTHS_KEY = 'creative_sound_studio_widths_v1';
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
  const widths = defaultStudioWidths();
  try {
    const raw = JSON.parse(storage?.getItem(STUDIO_WIDTHS_KEY) ?? 'null');
    for (const key of Object.keys(widths) as StudioSide[]) {
      if (typeof raw?.[key] === 'number') widths[key] = clampStudioWidth(raw[key], widths[key]);
    }
  } catch { /* use safe defaults */ }
  return { visible, widths, focus: false };
}
export function saveStudioPanels(storage: { setItem(key: string, value: string): void } | undefined, state: StudioPanelState): void {
  try { storage?.setItem(STUDIO_PANELS_KEY, JSON.stringify(state.visible)); } catch { /* session-only */ }
  try { storage?.setItem(STUDIO_WIDTHS_KEY, JSON.stringify(state.widths)); } catch { /* session-only */ }
}
export function studioPanelReducer(state: StudioPanelState, action: StudioPanelAction): StudioPanelState {
  if (action.type === 'focus') return { ...state, focus: !state.focus };
  if (action.type === 'showAll') return { ...state, visible: allStudioPanels(), focus: false };
  if (action.type === 'resetWidths') return { ...state, widths: defaultStudioWidths() };
  if (action.type === 'resize') {
    const width = clampStudioWidth(action.width, state.widths[action.panel]);
    if (width === state.widths[action.panel]) return state;
    return { ...state, widths: { ...state.widths, [action.panel]: width } };
  }
  return { ...state, visible: { ...state.visible, [action.panel]: !state.visible[action.panel] }, focus: false };
}
export const isStudioPanelVisible = (state: StudioPanelState, panel: StudioPanel): boolean =>
  !state.focus && state.visible[panel];
