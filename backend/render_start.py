"""Run from backend/ on Render. This is a single-instance demo configuration."""
import logging
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time


def direct_url(raw):
    from sqlalchemy.engine import make_url

    url = make_url(raw)
    host = url.host or ""
    endpoint, _, region = host.partition(".")
    if (not host.endswith(".neon.tech") or not endpoint.startswith("ep-")
            or url.get_backend_name() != "postgresql" or not url.database
            or not url.password or url.query.get("sslmode") not in
            ("require", "verify-ca", "verify-full")
            or {"host", "hostaddr", "service"}.intersection(url.query)):
        raise ValueError("Expected a Neon PostgreSQL URL with TLS and a database name.")
    host = endpoint.removesuffix("-pooler") + "." + region
    return url.set(host=host).render_as_string(hide_password=False)


def run_indexer():
    # Set DATABASE_URL before importing any application module.
    os.environ["DATABASE_URL"] = direct_url(os.environ["DATABASE_URL"])
    from arq.worker import run_worker
    from app.db.session import engine
    from app.services.queue.client import queue_codec, QUEUE_NAME
    from app.services.queue.worker import WorkerSettings
    from sqlalchemy.engine import make_url

    if engine.url.host != make_url(os.environ["DATABASE_URL"]).host:
        raise RuntimeError("Worker database host mismatch")
    if not WorkerSettings.redis_settings.ssl or not queue_codec():
        raise RuntimeError("Redis TLS and JSON queue required")
    logging.basicConfig(level=logging.INFO)
    print("Starting ENGINEOS indexer on", QUEUE_NAME, flush=True)
    run_worker(WorkerSettings, max_jobs=1, poll_delay=15, queue_read_limit=1,
               keep_result=0, log_results=False, **queue_codec())


def supervise():
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop)

    processes = {}
    try:
        processes["indexer"] = subprocess.Popen([sys.executable, __file__, "--worker"])
        processes["API"] = subprocess.Popen([
            sys.executable, "-m", "uvicorn", "app.main:app",
            "--host", "0.0.0.0", "--port", os.environ["PORT"],
        ])
        if os.getenv("ENGINEOS_VALIDATION_PROBE") not in (None, "", "off"):
            from threading import Thread
            from app.services.sandbox.validation_probe import run
            Thread(target=run, name="validation-probe", daemon=True).start()
        if os.getenv("ENGINEOS_RELEASE_PROBE", "").startswith("release-"):
            from threading import Thread

            def regression():
                # A disposable child has separate settings, accounts and storage.
                try:
                    subprocess.run([sys.executable, "verify_release.py", "--live"],
                                   check=True, timeout=420)
                except (OSError, subprocess.SubprocessError) as exc:
                    print("ENGINEOS release check stopped", type(exc).__name__, flush=True)

            Thread(target=regression, name="release-check", daemon=True).start()
        while not stopping:
            for name, proc in processes.items():
                if proc.poll() is not None:
                    print(name, "stopped unexpectedly", proc.returncode, flush=True)
                    return 1
            time.sleep(0.5)
        return 0
    finally:
        for proc in processes.values():
            if proc.poll() is None:
                proc.terminate()
        deadline = time.monotonic() + 20
        for proc in processes.values():
            try:
                proc.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    os.environ["ENGINEOS_RENDER_INDEXER"] = "1"
    if sys.argv[1:] == ["--check"]:
        from app.services.queue.client import QUEUE_NAME, queue_codec
        from app.services.queue.worker import WorkerSettings
        from arq.worker import create_worker

        sample = "postgresql://user:example@ep-demo-pooler.region.aws.neon.tech/db?sslmode=require"
        if direct_url(sample) != sample.replace("-pooler", ""):
            raise RuntimeError("Direct URL check failed.")
        worker = create_worker(WorkerSettings, poll_delay=15, handle_signals=False,
                               max_jobs=1, keep_result=0, **queue_codec())
        if worker.queue_name != QUEUE_NAME or not queue_codec():
            raise RuntimeError("Queue mismatch")
        print("Configuration OK (offline check only)")
    elif sys.argv[1:] == ["--worker"]:
        run_indexer()
    elif not sys.argv[1:]:
        if not shutil.which("git"):
            raise SystemExit("Git is required for repository indexing.")
        raise SystemExit(supervise())
    else:
        raise SystemExit("Usage: python render_start.py [--check]")
