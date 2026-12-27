import test from 'node:test';
import assert from 'node:assert/strict';
import { allStudioPanels, defaultStudioWidths, studioWidthFromDrag, studioWidthFromKey, STUDIO_WIDTHS_KEY, isStudioPanelVisible, loadStudioPanels, saveStudioPanels, studioPanelReducer, STUDIO_PANELS_KEY } from './studioPanels.ts';

test('safe defaults keep panels open and invalid storage cannot crash', () => {
  assert.deepEqual(loadStudioPanels(), { visible: allStudioPanels(), widths: defaultStudioWidths(), focus: false });
  assert.deepEqual(loadStudioPanels({ getItem: () => 'bad JSON' }).visible, allStudioPanels());
  assert.deepEqual(loadStudioPanels({ getItem: () => '{"library":false,"controls":"bad"}' }).visible, { library: false, controls: true, stems: true });
});

test('each panel can be hidden and restored independently', () => {
  let s = loadStudioPanels();
  s = studioPanelReducer(s, { type: 'toggle', panel: 'library' });
  assert.equal(isStudioPanelVisible(s, 'library'), false);
  assert.equal(isStudioPanelVisible(s, 'controls'), true);
  s = studioPanelReducer(s, { type: 'toggle', panel: 'controls' });
  assert.equal(isStudioPanelVisible(s, 'controls'), false);
  assert.equal(isStudioPanelVisible(s, 'stems'), true);
  s = studioPanelReducer(s, { type: 'toggle', panel: 'library' });
  assert.equal(isStudioPanelVisible(s, 'library'), true);
});

test('timeline focus hides panels without discarding previous visibility', () => {
  const before = studioPanelReducer(loadStudioPanels(), { type: 'toggle', panel: 'stems' });
  const focused = studioPanelReducer(before, { type: 'focus' });
  for (const key of ['library', 'controls', 'stems'] as const) assert.equal(isStudioPanelVisible(focused, key), false);
  assert.deepEqual(studioPanelReducer(focused, { type: 'focus' }), before);
  assert.deepEqual(studioPanelReducer(focused, { type: 'showAll' }), loadStudioPanels());
});

test('visibility persists but focus is temporary and other keys stay untouched', () => {
  const store = new Map([['soundMix', 'unchanged']]);
  const storage = { getItem: (key: string) => store.get(key) ?? null, setItem: (key: string, value: string) => { store.set(key, value); } };
  const initial = studioPanelReducer(loadStudioPanels(), { type: 'toggle', panel: 'controls' });
  saveStudioPanels(storage, studioPanelReducer(initial, { type: 'focus' }));
  assert.deepEqual(loadStudioPanels(storage), initial);
  assert.ok(store.has(STUDIO_PANELS_KEY));
  assert.equal(store.get('soundMix'), 'unchanged');
  assert.doesNotThrow(() => saveStudioPanels({ setItem: () => { throw Error('quota'); } }, initial));
});

test('panel size preferences are independent and clamped', () => {
  const initial = loadStudioPanels();
  const wide = studioPanelReducer(initial, { type: 'resize', panel: 'library', width: 900 });
  assert.deepEqual(wide.widths, { library: 480, controls: 280 });
  const narrow = studioPanelReducer(wide, { type: 'resize', panel: 'controls', width: 20 });
  assert.deepEqual(narrow.widths, { library: 480, controls: 160 });
  assert.equal(studioPanelReducer(narrow, { type: 'resize', panel: 'controls', width: NaN }), narrow);
  assert.deepEqual(studioPanelReducer(studioPanelReducer(narrow, { type: 'focus' }), { type: 'showAll' }).widths, narrow.widths);
  assert.deepEqual(studioPanelReducer(narrow, { type: 'resetWidths' }).widths, defaultStudioWidths());
});

test('splitter moves inward/outward correctly on both edges', () => {
  assert.equal(studioWidthFromDrag('library', 260, 50), 310);
  assert.equal(studioWidthFromDrag('controls', 280, 50), 230);
  assert.equal(studioWidthFromDrag('library', 260, -500), 160);
  assert.equal(studioWidthFromKey('library', 260, 'ArrowRight'), 276);
  assert.equal(studioWidthFromKey('controls', 280, 'ArrowRight'), 264);
  assert.equal(studioWidthFromKey('controls', 280, 'ArrowLeft', 48), 328);
  assert.equal(studioWidthFromKey('library', 260, 'Home'), 160);
  assert.equal(studioWidthFromKey('controls', 280, 'End'), 480);
  assert.equal(studioWidthFromKey('controls', 280, 'Enter'), undefined);
});

test('new widths survive reload; corrupt sizing does not break old visibility preferences', () => {
  const store = new Map([[STUDIO_PANELS_KEY, '{"library":false}'], [STUDIO_WIDTHS_KEY, '{"library":"bad","controls":999}']]);
  const storage = { getItem: (key: string) => store.get(key) ?? null, setItem: (key: string, value: string) => { store.set(key, value); } };
  const initial = loadStudioPanels(storage);
  assert.deepEqual(initial.widths, { library: 260, controls: 480 });
  assert.equal(initial.visible.library, false);
  const resized = studioPanelReducer(initial, { type: 'resize', panel: 'library', width: 345 });
  saveStudioPanels(storage, resized);
  assert.deepEqual(loadStudioPanels(storage), resized);
  store.set(STUDIO_WIDTHS_KEY, 'invalid');
  assert.deepEqual(loadStudioPanels(storage).widths, defaultStudioWidths());
  assert.equal(loadStudioPanels(storage).visible.library, false);
});
