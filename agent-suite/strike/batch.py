"""Run many reads at once, in order, under the transport's one rate limit.

A few reads in flight hide the network's round trip (each Dashboard read
takes 0.3–1 s); the transport's pacer still holds the process to its rate,
so more workers would only queue. Results come back in the order of the jobs,
whatever order they finished in. A job that raises becomes an error result;
one failure never stops the rest.
"""
from __future__ import annotations

import concurrent.futures as cf
import time

WORKERS = 3                # matches the transport's 3 requests per second


def run(jobs: list, fetch, progress=None, workers: int = WORKERS,
        errors: tuple = (Exception,), stop_on: tuple = ()) -> tuple[list[dict], float]:
    """fetch(job) → a transport result. Returns (results in job order, wall
    seconds). progress(done, total, job), if given, is called from the
    calling thread as each job finishes, so it may write to stdout. An
    exception in `stop_on` (a dead session) ends the batch: jobs not yet
    started are not sent, and say why."""
    out: list[dict | None] = [None] * len(jobs)
    t0 = time.monotonic()
    if not jobs:
        return [], 0.0
    stopped: list[str] = []

    def one(job):
        if stopped:
            return {"status": 0, "ms": 0, "liveness": "", "error": f"not sent: {stopped[0]}"}
        try:
            return fetch(job)
        except stop_on as e:
            stopped.append(str(e) or type(e).__name__)
            raise

    with cf.ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs))),
                               thread_name_prefix="strike-batch") as pool:
        futs = {pool.submit(one, job): i for i, job in enumerate(jobs)}
        done = 0
        for fut in cf.as_completed(futs):
            i = futs[fut]
            try:
                out[i] = fut.result()
            except errors as e:
                out[i] = {"status": 0, "ms": 0, "liveness": "", "error": str(e) or type(e).__name__}
            except BaseException:
                # a bug or Ctrl-C: send nothing more (leaving the pool would
                # otherwise wait for every queued read to run first)
                stopped.append("the batch was aborted")
                for f in futs:
                    f.cancel()
                raise
            done += 1
            if progress is not None:
                try:
                    progress(done, len(jobs), jobs[i])
                except Exception:  # noqa: BLE001 — a progress sink never fails the batch
                    pass
    return [r if r is not None else {"status": 0, "error": "not run"} for r in out], \
        time.monotonic() - t0


def liveness(results: list[dict]) -> str:
    """One marker for many answers: any sandbox answer marks the whole set
    TEST; otherwise one live answer vouches for the rest (one session made
    them all, and /ajax answers carry no marker of their own); none marked,
    no marker."""
    marks = [r.get("liveness", "") for r in results if 200 <= (r.get("status") or 0) < 300]
    if "test" in marks:
        return "test"
    return "live" if "live" in marks else ""


def statuses(results: list[dict]) -> str:
    """'28 × 200, 2 × 404, 1 error' — the line a batch reports."""
    counts: dict[str, int] = {}
    for r in results:
        k = "error" if r.get("error") and not r.get("status") else str(r.get("status"))
        counts[k] = counts.get(k, 0) + 1
    order = sorted(counts, key=lambda k: (k == "error", k))
    return ", ".join(f"{counts[k]} × {k}" if k != "error" else
                     f"{counts[k]} error{'s' if counts[k] != 1 else ''}" for k in order)
