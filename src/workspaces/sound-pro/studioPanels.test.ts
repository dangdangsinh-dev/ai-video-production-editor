import test from 'node:test';
import assert from 'node:assert/strict';
import { allStudioPanels, isStudioPanelVisible, loadStudioPanels, saveStudioPanels, studioPanelReducer, STUDIO_PANELS_KEY } from './studioPanels.ts';

test('safe defaults keep panels open and invalid storage cannot crash', () => {
  assert.deepEqual(loadStudioPanels(), { visible: allStudioPanels(), focus: false });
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
