import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { readCreativeLook, persistCreativeLook, applyCreativeLook, CREATIVE_LOOK_KEY } from './creativeLook.ts';

test('legacy, unknown and unavailable preferences default to classic', () => {
  assert.equal(readCreativeLook(), 'classic');
  for (const raw of [null, 'classic', 'future', 'dark']) assert.equal(readCreativeLook({ getItem: () => raw }), 'classic');
  assert.equal(readCreativeLook({ getItem: () => { throw Error('blocked'); } }), 'classic');
});
test('modern preference survives reload but does not touch other storage keys', () => {
  const values = new Map([['ui_theme_v1', 'light'], ['project', 'unchanged']]);
  const storage = { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value); } };
  assert.equal(persistCreativeLook(storage, 'modern'), true);
  assert.equal(readCreativeLook(storage), 'modern');
  assert.equal(values.get(CREATIVE_LOOK_KEY), 'modern');
  assert.equal(values.get('ui_theme_v1'), 'light');
  assert.equal(values.get('project'), 'unchanged');
  assert.equal(persistCreativeLook(storage, 'classic'), true);
  assert.equal(readCreativeLook(storage), 'classic');
});
test('storage failure does not crash the interface', () => {
  assert.equal(persistCreativeLook(undefined, 'modern'), false);
  assert.equal(persistCreativeLook({ setItem: () => { throw Error('quota'); } }, 'modern'), false);
});
test('applying and reverting the look preserves the dark/light theme', () => {
  const dataset: Record<string, string | undefined> = { theme: 'dark', other: 'x' };
  applyCreativeLook(dataset, 'modern');
  assert.deepEqual(dataset, { theme: 'dark', other: 'x', creativeLook: 'modern' });
  dataset.theme = 'light';
  applyCreativeLook(dataset, 'classic');
  assert.deepEqual(dataset, { theme: 'light', other: 'x' });
});

test('modern CSS is opt-in and its main text colors are readable', () => {
  const css = readFileSync(new URL('./creativeLook.css', import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  const selectors = Array.from(css.matchAll(/([^{}]+)\{/g), match => match[1].trim()).filter(s => !s.startsWith('@'));
  assert.ok(selectors.length >= 8);
  for (const selector of selectors) for (const part of selector.split(',')) {
    assert.ok(part.trim().startsWith('body[data-theme="dark"][data-creative-look="modern"]'), part);
  }
  const luminance = (hex: string) => {
    const rgb = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map(s => s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4));
    return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
  };
  const contrast = (a: string, b: string) => {
    const x = luminance(a), y = luminance(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  };
  for (const fg of ['#f1f5f9', '#b6c4d6', '#34d399']) assert.ok(contrast(fg, '#111827') >= 4.5);
  assert.ok(contrast('#05251c', '#10b981') >= 4.5);
});
