"""Run one bounded compute task at a time, independently from the API."""
import multiprocessing as mp
import os
import signal
import socket
import time
from core import store


def execute(task):
    from training_worker import training_worker_process
    from core.jobs import export_job, frames_job
    try:
        payload = task["config"]
        if task["kind"] == "training":
            training_worker_process(task["task_id"], payload["training"], payload["dataset_path"],
                                    checkpoint=payload.get("checkpoint"))
        else:
            from core.vision_agents import annotation_job
            from core.training_reports import report_job
            result = {"export": export_job, "frames": frames_job,
                      "annotation_agent": annotation_job, "training_report": report_job}[task["kind"]](payload, task["task_id"])
            store.update_task(task["task_id"], "completed", 100, "处理完成", result)
    except Exception as exc:
        store.update_task(task["task_id"], "failed", 0, str(exc))


def main():
    worker = f"{socket.gethostname()}-{os.getpid()}"
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    context = mp.get_context("spawn")
    active = None
    try:
        while not stopping:
            store.heartbeat(worker)
            store.recover_stale()
            if active:
                task, process, started = active
                status = store.get_task(task["task_id"])["status"]
                if status == "cancelling" or time.monotonic()-started > int(os.getenv("TASK_TIMEOUT_SECONDS", "86400")):
                    process.terminate()
                    process.join(10)
                    if process.is_alive():
                        process.kill()
                        process.join()
                    store.update_task(task["task_id"], "cancelled" if status == "cancelling" else "failed", 0, "已取消" if status == "cancelling" else "任务超时")
                if not process.is_alive():
                    process.join()
                    current = store.get_task(task["task_id"])
                    if current["status"] not in ("completed", "failed", "cancelled", "paused", "pending"):
                        store.update_task(task["task_id"], "cancelled" if current["status"] == "cancelling" else "failed", 0, f"工作进程退出 ({process.exitcode})")
                    active = None
                    if os.getenv("WORKER_ONCE") == "true":
                        break
            if not active and (task := store.claim(worker)):
                process = context.Process(target=execute, args=(task,))
                process.start()
                active = (task, process, time.monotonic())
            time.sleep(1)
    finally:
        if active:
            task, process, _ = active
            process.terminate()
            process.join(10)
            if process.is_alive():
                process.kill()
                process.join()
            status = store.get_task(task["task_id"])["status"]
            store.update_task(task["task_id"], "cancelled" if status == "cancelling" else "failed", 0, "工作进程已关闭，请重新提交")


if __name__ == "__main__":
    main()
