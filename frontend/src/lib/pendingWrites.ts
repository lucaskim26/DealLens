// Milestone 16.0 fix F2: debounced writes that can actually be flushed.
//
// The provider used to hold raw `setTimeout` handles and CLEAR them on
// unmount, while its own comment claimed it flushed them. Clearing is the
// one behaviour that loses the reader's last sentence: close the tab within
// 400 ms of typing and the note was gone, with nothing saying so.
//
// Keeping the pending work in a small object instead of loose timers is what
// makes a real flush possible -- `run` is kept alongside the timer, so the
// edit can be applied immediately on unmount or when the page is hidden.
//
// It is deliberately React-free: scheduling and flushing are testable
// without rendering anything.

interface Pending {
  timer: ReturnType<typeof setTimeout>;
  run: () => void;
}

export class PendingWrites {
  private pending = new Map<string, Pending>();
  private readonly delayMs: number;

  constructor(delayMs: number) {
    this.delayMs = delayMs;
  }

  /** Schedule `run` under `key`, replacing any edit still waiting for it.
   * The newest value for a field is the only one worth writing. */
  schedule(key: string, run: () => void): void {
    const existing = this.pending.get(key);
    if (existing) clearTimeout(existing.timer);
    const timer = setTimeout(() => {
      this.pending.delete(key);
      run();
    }, this.delayMs);
    this.pending.set(key, { timer, run });
  }

  /** Run every waiting edit NOW. Returns how many ran, so a caller can tell
   * whether anything was at risk. */
  flush(): number {
    const waiting = [...this.pending.values()];
    this.pending.clear();
    for (const { timer, run } of waiting) {
      clearTimeout(timer);
      run();
    }
    return waiting.length;
  }

  get size(): number {
    return this.pending.size;
  }
}
