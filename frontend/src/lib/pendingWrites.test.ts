import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PendingWrites } from "./pendingWrites";

// Milestone 16.0, fix F2. The defect: notes were debounced by 400 ms and the
// provider CLEARED the pending timers when the page went away, while its own
// comment claimed it flushed them. Anything typed in that window vanished.

describe("PendingWrites", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("writes after the delay", () => {
    const writes = new PendingWrites(400);
    const run = vi.fn();
    writes.schedule("note", run);
    expect(run).not.toHaveBeenCalled();
    vi.advanceTimersByTime(400);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("keeps only the newest value for a field", () => {
    const writes = new PendingWrites(400);
    const first = vi.fn();
    const second = vi.fn();
    writes.schedule("note", first);
    vi.advanceTimersByTime(200);
    writes.schedule("note", second);
    vi.advanceTimersByTime(400);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("FLUSHES a pending write instead of discarding it", () => {
    const writes = new PendingWrites(400);
    const run = vi.fn();
    writes.schedule("note", run);
    vi.advanceTimersByTime(50); // well inside the debounce window
    expect(writes.flush()).toBe(1);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("does not run a flushed write a second time when its timer would have fired", () => {
    const writes = new PendingWrites(400);
    const run = vi.fn();
    writes.schedule("note", run);
    writes.flush();
    vi.advanceTimersByTime(1000);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("flushes every field that is waiting", () => {
    const writes = new PendingWrites(400);
    const a = vi.fn();
    const b = vi.fn();
    writes.schedule("AAPL:riesgo", a);
    writes.schedule("AAPL:thesis:doubts", b);
    expect(writes.size).toBe(2);
    expect(writes.flush()).toBe(2);
    expect(a).toHaveBeenCalledTimes(1);
    expect(b).toHaveBeenCalledTimes(1);
    expect(writes.size).toBe(0);
  });

  it("is a no-op when nothing is pending", () => {
    expect(new PendingWrites(400).flush()).toBe(0);
  });
});
