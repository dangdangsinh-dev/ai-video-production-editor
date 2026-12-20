'use strict';

const path = require('path');
const { isWithinRoot } = require('./project-path-security');

/**
 * Route an output selected by the user through the project transaction system
 * whenever it is located beneath any approved project root. Prefer the most
 * specific root when approved roots are nested.
 */
const findApprovedProjectOutput = (outputPath, approvedRoots) => {
  if (typeof outputPath !== 'string' || !path.isAbsolute(outputPath)) {
    throw new Error('An absolute output file path is required.');
  }
  if (!Array.isArray(approvedRoots)) {
    throw new TypeError('Approved project roots must be an array.');
  }

  const absoluteOutputPath = path.resolve(outputPath);
  const matchingRoots = approvedRoots
    .filter((root) => typeof root === 'string' && path.isAbsolute(root)
      && root !== absoluteOutputPath && isWithinRoot(root, absoluteOutputPath))
    .sort((left, right) => right.length - left.length);

  if (matchingRoots.length === 0) return null;
  const rootPath = matchingRoots[0];
  return {
    rootPath,
    relativePath: path.relative(rootPath, absoluteOutputPath),
    outputPath: absoluteOutputPath,
  };
};

module.exports = { findApprovedProjectOutput };
