'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { findApprovedProjectOutput } = require('./project-output-target');

test('routes output files beneath an approved project root', () => {
  const root = path.resolve('/workspace/project');
  const output = path.join(root, 'exports', 'storyboard.pdf');
  assert.deepEqual(findApprovedProjectOutput(output, [root]), {
    rootPath: root,
    relativePath: path.join('exports', 'storyboard.pdf'),
    outputPath: output,
  });
});

test('prefers the most specific approved root when project roots are nested', () => {
  const outer = path.resolve('/workspace');
  const inner = path.join(outer, 'project');
  const output = path.join(inner, 'exports', 'storyboard.pdf');
  assert.equal(findApprovedProjectOutput(output, [outer, inner]).rootPath, inner);
});

test('does not classify a project root itself or an outside file as a project output', () => {
  const root = path.resolve('/workspace/project');
  assert.equal(findApprovedProjectOutput(root, [root]), null);
  assert.equal(findApprovedProjectOutput(path.resolve('/workspace/other.pdf'), [root]), null);
});

test('requires an absolute output path and approved roots array', () => {
  assert.throws(() => findApprovedProjectOutput('relative.pdf', []), /absolute output/);
  assert.throws(() => findApprovedProjectOutput('/workspace/out.pdf', null), /must be an array/);
});
