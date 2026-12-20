const stripBom = (value) => (value && value.charCodeAt(0) === 0xfeff ? value.slice(1) : value);

const parseProjectJson = (raw, sourceLabel = 'project.json') => {
  let project;
  try {
    project = JSON.parse(stripBom(raw));
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new Error(`Invalid JSON in ${sourceLabel}: ${reason}`);
  }

  if (!project || typeof project !== 'object' || Array.isArray(project)) {
    throw new Error(`Invalid project data in ${sourceLabel}: expected a JSON object.`);
  }

  return project;
};

const classifyProjectJsonPath = (relativePath) => {
  if (typeof relativePath !== 'string') return null;
  const normalized = relativePath.replace(/\\/g, '/').toLowerCase();
  if (normalized === 'project.json') return 'primary';
  if (normalized === 'project.backup.json') return 'backup';
  return null;
};

module.exports = { parseProjectJson, classifyProjectJsonPath };
