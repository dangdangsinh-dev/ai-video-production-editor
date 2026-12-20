const test = require('node:test');
const assert = require('node:assert/strict');
const { parseProjectJson } = require('./project-json-validation');

test('parses a project object and accepts a UTF-8 BOM', () => {
  assert.deepEqual(parseProjectJson('\uFEFF{"version":2,"name":"Project"}'), {
    version: 2,
    name: 'Project',
  });
});

test('rejects JSON values that cannot represent a project object', () => {
  for (const raw of ['null', '[]', 'false', '42', '"project"']) {
    assert.throws(
      () => parseProjectJson(raw, 'project.json'),
      /expected a JSON object/,
      `Expected ${raw} to be rejected`,
    );
  }
});

test('reports malformed JSON with the source file name', () => {
  assert.throws(
    () => parseProjectJson('{"version":', 'project.backup.json'),
    /Invalid JSON in project.backup.json/,
  );
});
