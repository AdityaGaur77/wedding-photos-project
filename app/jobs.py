"""Background jobs that keep running when the browser tab closes.

One server thread per job. State lives in memory: a restart of the app ends running
jobs, and each job kind is written so that starting it again picks up where it stopped
(it only works on photos not yet done).
"""
import threading
import time
import uuid

_jobs = {}
_lock = threading.Lock()


def start(kind: str, project_id: int, work) -> dict:
    """Run work(job) in a thread. One running job per (project, kind): a second start
    returns the job already running. work sets job["total"] and bumps job["done"]."""
    with _lock:
        for j in _jobs.values():
            if j["project_id"] == project_id and j["kind"] == kind and j["status"] == "running":
                return dict(j)
        job = {"id": uuid.uuid4().hex[:10], "kind": kind, "project_id": project_id,
               "status": "running", "total": 0, "done": 0, "message": "",
               "error": "", "started": time.time(), "finished": None, "result": None}
        _jobs[job["id"]] = job

    def run():
        try:
            job["result"] = work(job)
            job["status"] = "done"
        except Exception as e:  # report, never crash the server thread silently
            job["status"] = "failed"
            job["error"] = str(e)[:300]
        job["finished"] = time.time()

    threading.Thread(target=run, daemon=True, name=f"job-{kind}-{job['id']}").start()
    return dict(job)


def get(job_id: str):
    j = _jobs.get(job_id)
    return dict(j) if j else None


def for_project(project_id: int) -> list:
    """Running jobs plus ones that ended in the last 10 minutes, newest first."""
    cutoff = time.time() - 600
    out = [dict(j) for j in _jobs.values()
           if j["project_id"] == project_id and (j["status"] == "running" or (j["finished"] or 0) > cutoff)]
    return sorted(out, key=lambda j: -j["started"])


def wait(job_id: str, timeout: float = 60) -> dict:
    """For tests and scripts: block until the job ends."""
    end = time.time() + timeout
    while time.time() < end:
        j = _jobs.get(job_id)
        if j and j["status"] != "running":
            return dict(j)
        time.sleep(0.05)
    raise TimeoutError(job_id)
