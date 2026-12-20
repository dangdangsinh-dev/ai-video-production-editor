const prepareProjectSave = ({ project, assets, resolveTargetPath }) => {
  if (!project || typeof project !== 'object' || Array.isArray(project)) {
    throw new Error('Project data must be a JSON object.');
  }

  let serializedProject;
  try {
    serializedProject = JSON.stringify(project, null, 2);
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new Error(`Project data cannot be serialized as JSON: ${reason}`);
  }
  if (typeof serializedProject !== 'string') {
    throw new Error('Project data cannot be serialized as JSON.');
  }

  return { serializedProject, assets, resolveTargetPath };
};

module.exports = { prepareProjectSave };
