'use strict';

/**
 * Release the hidden print window and its isolated HTML directory independently.
 * A renderer-close failure must never prevent temporary-file cleanup.
 */
const finalizeStoryboardPdfResources = async ({
  pdfWindow,
  tempHtml,
  onWindowCloseError = () => {},
  onTempCleanupError = () => {},
} = {}) => {
  if (pdfWindow) {
    try {
      if (!pdfWindow.isDestroyed()) pdfWindow.close();
    } catch (error) {
      onWindowCloseError(error);
    }
  }

  if (tempHtml && typeof tempHtml.cleanup === 'function') {
    try {
      await tempHtml.cleanup();
    } catch (error) {
      onTempCleanupError(error);
    }
  }
};

module.exports = { finalizeStoryboardPdfResources };
