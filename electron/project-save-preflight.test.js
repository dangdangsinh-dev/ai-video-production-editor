const test = require('node:test');
const assert = require('node:assert/strict');
const { prepareProjectSave } = require('./project-save-preflight');

test('preflights project JSON before asset persistence', () => {
  const project = { id: 'p1', title: 'Test' };
  const result = prepareProjectSave({ project, assets: [], resolveTargetPath: async () => '/project/a' });
  assert.equal(result.serializedProject, JSON.stringify(project, null, 2));
});

test('rejects project values that are not JSON objects', () => {
  for (const project of [null, undefined, [], 'project', 42]) {
    assert.throws(
      () => prepareProjectSave({ project, assets: [] }),
      /must be a JSON object/,
    );
  }
});

test('rejects cyclic and BigInt project data before any asset writes', () => {
  const cyclic = {};
  cyclic.self = cyclic;
  assert.throws(
    () => prepareProjectSave({ project: cyclic, assets: [] }),
    /cannot be serialized as JSON/,
  );
  assert.throws(
    () => prepareProjectSave({ project: { count: 1n }, assets: [] }),
    /cannot be serialized as JSON/,
  );
});

test('rejects project objects whose JSON serialization returns undefined', () => {
  const project = { toJSON: () => undefined };
  assert.throws(
    () => prepareProjectSave({ project, assets: [] }),
    /cannot be serialized as JSON/,
  );
});
