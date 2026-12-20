'use strict';

const path = require('path');
const { isWithinRoot, resolveProjectPath } = require('./project-path-security');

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

const OUTPUT_DIRECTORY_PROBE = '.creative-studio-output-probe';

const resolveThroughExistingAncestor = async (targetPath, fs) => {
  let current = path.resolve(targetPath);
  const suffix = [];
  while (true) {
    try {
      const existing = await fs.realpath(current);
      return path.resolve(existing, ...suffix.reverse());
    } catch (error) {
      if (!error || error.code !== 'ENOENT') throw error;
      const parent = path.dirname(current);
      if (parent === current) throw error;
      suffix.push(path.basename(current));
      current = parent;
    }
  }
};

/**
 * Find the approved project owning an output directory, including paths whose
 * existing parent components resolve through symlinks. Symlink aliases into
 * approved projects are rejected rather than silently bypassing their lock.
 */
const findApprovedProjectOutputDirectory = async ({ outputDirectory, approvedRoots, fs }) => {
  if (!fs || typeof fs.realpath !== 'function') {
    throw new TypeError('A filesystem adapter is required.');
  }
  if (typeof outputDirectory !== 'string' || !path.isAbsolute(outputDirectory)) {
    throw new TypeError('An absolute output directory is required.');
  }
  if (!Array.isArray(approvedRoots)) {
    throw new TypeError('Approved project roots must be an array.');
  }

  const directory = path.resolve(outputDirectory);
  const lexicalProbe = path.join(directory, OUTPUT_DIRECTORY_PROBE);
  const canonicalDirectory = await resolveThroughExistingAncestor(directory, fs);
  const canonicalProbe = path.join(canonicalDirectory, OUTPUT_DIRECTORY_PROBE);
  const lexicalMatch = findApprovedProjectOutput(lexicalProbe, approvedRoots);
  const canonicalMatch = findApprovedProjectOutput(canonicalProbe, approvedRoots);

  if (!lexicalMatch && canonicalMatch) {
    throw new Error('The selected output directory resolves through a symbolic link into an approved project. Select its canonical folder path instead.');
  }
  if (lexicalMatch) {
    // Validate all existing path components now; missing output directories are
    // permitted and will be created only after the owning project lock is held.
    await resolveProjectPath(lexicalMatch.rootPath, lexicalMatch.relativePath, { fs });
  }

  return lexicalMatch ? { ...lexicalMatch, directory } : null;
};

/** Validate the output path under its owning project while that project's lock is held. */
const ensureApprovedProjectOutputDirectory = async ({ outputDirectory, rootPath, fs }) => {
  if (typeof rootPath !== 'string' || !path.isAbsolute(rootPath)) {
    throw new TypeError('An absolute approved project root is required.');
  }
  const directory = path.resolve(outputDirectory);
  const probe = path.join(directory, OUTPUT_DIRECTORY_PROBE);
  const relativeProbe = path.relative(rootPath, probe);
  await resolveProjectPath(rootPath, relativeProbe, { fs, createParents: true });
  return directory;
};

module.exports = {
  findApprovedProjectOutput,
  findApprovedProjectOutputDirectory,
  ensureApprovedProjectOutputDirectory,
};
