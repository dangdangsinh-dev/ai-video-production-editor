'use strict';

/**
 * Ask a child process to exit gracefully, then escalate to SIGKILL if it
 * remains alive. The timer is cleared as soon as the process exits.
 */
const requestChildShutdown = (child, exited, graceMs = 1500) => {
  if (!child || !exited || typeof exited.then !== 'function') return null;
  let settled = false;
  let timer = null;
  const clearEscalation = () => {
    settled = true;
    if (timer) clearTimeout(timer);
    timer = null;
  };
  Promise.resolve(exited).then(clearEscalation, clearEscalation);
  try {
    child.kill('SIGTERM');
  } catch (_error) {
    // The process may already have exited; the exit promise owns cleanup.
  }
  timer = setTimeout(() => {
    if (settled) return;
    try {
      child.kill('SIGKILL');
    } catch (_error) {
      // Best effort: process may have exited between the timer and kill.
    }
  }, Math.max(0, Number(graceMs) || 0));
  if (timer && typeof timer.unref === 'function') timer.unref();
  if (settled && timer) {
    clearTimeout(timer);
    timer = null;
  }
  return timer;
};

module.exports = { requestChildShutdown };
