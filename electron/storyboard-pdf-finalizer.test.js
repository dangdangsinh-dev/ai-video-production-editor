'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { finalizeStoryboardPdfResources } = require('./storyboard-pdf-finalizer');

test('cleans the temporary HTML directory even when closing the PDF window fails', async () => {
  const closeError = new Error('renderer close failed');
  let cleanupCalls = 0;
  let reportedCloseError;
  await finalizeStoryboardPdfResources({
    pdfWindow: {
      isDestroyed: () => false,
      close: () => { throw closeError; },
    },
    tempHtml: { cleanup: async () => { cleanupCalls += 1; } },
    onWindowCloseError: (error) => { reportedCloseError = error; },
  });
  assert.equal(reportedCloseError, closeError);
  assert.equal(cleanupCalls, 1);
});

test('does not close an already destroyed window and still cleans temporary files', async () => {
  let closeCalls = 0;
  let cleanupCalls = 0;
  await finalizeStoryboardPdfResources({
    pdfWindow: {
      isDestroyed: () => true,
      close: () => { closeCalls += 1; },
    },
    tempHtml: { cleanup: async () => { cleanupCalls += 1; } },
  });
  assert.equal(closeCalls, 0);
  assert.equal(cleanupCalls, 1);
});

test('reports temporary cleanup errors without rejecting finalization', async () => {
  const cleanupError = new Error('temporary directory removal failed');
  let reportedCleanupError;
  await assert.doesNotReject(finalizeStoryboardPdfResources({
    tempHtml: { cleanup: async () => { throw cleanupError; } },
    onTempCleanupError: (error) => { reportedCleanupError = error; },
  }));
  assert.equal(reportedCleanupError, cleanupError);
});
