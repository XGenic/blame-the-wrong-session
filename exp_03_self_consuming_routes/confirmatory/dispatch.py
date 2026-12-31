"""Rolling, ordered episode admission. Only HTTPS runs outside the SQLite owner."""

from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from itertools import groupby


WIDTH = 4


@dataclass(slots=True)
class Request:
    seq: int
    key: str
    body: dict
    wire: bytes
    allowance: int
    reserve: int
    client_id: str = ''
    started: int = 0


def _group(archive, pool, jobs):
    """Fill freed lanes immediately; only publish completed episodes in roster order."""
    ready = deque()
    pending = {}
    completed = {}
    order = deque()
    exhausted = False

    def advance(slot, episode, response=None):
        try:
            request = episode.send(response)
        except StopIteration as done:
            completed[slot] = done.value
        else:
            ready.append((slot, episode, request))

    try:
        while not exhausted or ready or pending:
            while not exhausted and len(ready) + len(pending) < WIDTH:
                item = next(jobs, None)
                if item is None:
                    exhausted = True
                    break
                slot, episode = item
                order.append(slot)
                advance(slot, episode)
                # A resume can encounter a long prefix of already completed jobs.
                while order and order[0] in completed:
                    yield completed.pop(order.popleft())

            while ready and not any(f.done() for f in pending):
                slot, episode, request = ready[0]
                if not archive.reserve(request):
                    break  # Wait for actual usage before deciding the remaining cap.
                ready.popleft()
                future = pool.submit(archive.post, request.wire, client_id=request.client_id)
                pending[future] = slot, episode, request

            if pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in sorted(done, key=lambda f: pending[f][0]):
                    slot, episode, request = pending.pop(future)
                    advance(slot, episode, archive.receive(request, future))
            while order and order[0] in completed:
                yield completed.pop(order.popleft())
    except BaseException as first:
        # No new admissions on failure (including a simulation or output error).
        # Settle every already-submitted peer even if another peer also failed.
        errors = [first]
        for future, (_, _, request) in pending.items():
            try:
                archive.receive(request, future)
            except BaseException as exc:
                errors.append(exc)
        if len(errors) > 1:
            raise BaseExceptionGroup('collection stopped; review all outstanding holds', errors) from None
        raise


def collect(archive, jobs):
    """One iterable of (chronological stratum, independent exchange) per phase."""
    with ThreadPoolExecutor(max_workers=WIDTH, thread_name_prefix='routes03') as pool:
        numbered = enumerate(jobs)
        for _, group in groupby(numbered, key=lambda item: item[1][0]):
            episodes = ((slot, archive.conversation(slot, job)) for slot, (_, job) in group)
            yield from _group(archive, pool, episodes)
