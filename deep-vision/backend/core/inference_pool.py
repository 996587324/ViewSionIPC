"""One serial execution lane per session; bounded process-local inference capacity."""
import asyncio
import anyio
import os
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import wraps

executor = ThreadPoolExecutor(max_workers=int(os.getenv("INFERENCE_THREADS", "2")), thread_name_prefix="inference")
capacity = asyncio.Semaphore(int(os.getenv("MAX_PENDING_INFERENCE", "8")))
slots = threading.BoundedSemaphore(int(os.getenv("INFERENCE_THREADS", "2")))
latencies = deque(maxlen=500)
stats_lock = threading.Lock()
counts = {"completed": 0, "failed": 0, "rejected": 0}


def execute(function, *args, **kwargs):
    from fastapi import HTTPException
    if not slots.acquire(timeout=2):
        with stats_lock:
            counts['rejected'] += 1
        raise HTTPException(503, '推理资源繁忙')
    start = time.monotonic()
    try:
        result = function(*args, **kwargs)
        with stats_lock:
            counts['completed'] += 1
        return result
    except BaseException:
        with stats_lock:
            counts['failed'] += 1
        raise
    finally:
        with stats_lock:
            latencies.append((time.monotonic()-start)*1000)
        slots.release()


def limit_sync(function):
    @wraps(function)
    def bounded(*args, **kwargs):
        return execute(function, *args, **kwargs)
    return bounded


def metrics():
    with stats_lock:
        samples = sorted(latencies)
        return {**counts, 'samples': len(samples),
                'p95_ms': samples[min(len(samples)-1, int(len(samples)*.95))] if samples else None}


async def run(function, *args):
    # Bound admission as well as execution; no unbounded executor backlog.
    try:
        await asyncio.wait_for(capacity.acquire(), timeout=2)
    except TimeoutError:
        from fastapi import HTTPException
        raise HTTPException(503, "推理繁忙，请稍后重试")
    future = asyncio.get_running_loop().run_in_executor(executor, execute, function, *args)
    try:
        return await asyncio.shield(future)
    except asyncio.CancelledError:
        # Do not release a capture/tracker while its native call is still running.
        with anyio.CancelScope(shield=True):
            try:
                await asyncio.shield(future)
            except Exception:
                pass
        raise
    finally:
        # Cancellation of a request must not release capacity while its thread runs.
        if future.done():
            capacity.release()
        else:
            future.add_done_callback(lambda _: capacity.release())
