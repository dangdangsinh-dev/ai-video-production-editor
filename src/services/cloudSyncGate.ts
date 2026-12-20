/**
 * Renderer-local cloud transfer gate. A transfer supersedes an in-flight poll:
 * its late results must not replace transfer progress or sync metadata.
 * This is not a distributed lock or a server-side write precondition.
 */
export function createCloudSyncGate() {
  let transfer: symbol | null = null;
  let poll: symbol | null = null;

  return {
    hasActiveTransfer: () => transfer !== null,
    tryBeginTransfer(): (() => void) | null {
      if (transfer) return null;
      const token = Symbol('transfer');
      transfer = token;
      poll = null;
      return () => {
        if (transfer === token) transfer = null;
      };
    },
    tryBeginPoll(): { isCurrent: () => boolean; release: () => void } | null {
      if (transfer || poll) return null;
      const token = Symbol('poll');
      poll = token;
      return {
        isCurrent: () => poll === token && transfer === null,
        release: () => {
          if (poll === token) poll = null;
        },
      };
    },
  };
}
