const test = require('node:test');
const assert = require('node:assert/strict');
const { parseProjectJson, classifyProjectJsonPath } = require('./project-json-validation');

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

test('classifies managed project JSON paths case-insensitively and portably', () => {
  assert.equal(classifyProjectJsonPath('project.json'), 'primary');
  assert.equal(classifyProjectJsonPath('PROJECT.JSON'), 'primary-alias');
  assert.equal(classifyProjectJsonPath('project.backup.json'), 'backup');
  assert.equal(classifyProjectJsonPath('PROJECT.BACKUP.JSON'), 'backup-alias');
  assert.equal(classifyProjectJsonPath('media/PROJECT.JSON'), null);
  assert.equal(classifyProjectJsonPath('media\\project.json'), null);
  assert.equal(classifyProjectJsonPath('../project.json'), null);
  assert.equal(classifyProjectJsonPath(null), null);
});
