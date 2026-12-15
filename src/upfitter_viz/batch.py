"""Run a catalog of prompts in parallel and log every job to a manifest.

The manifest (JSON Lines) records prompt, parameters, task id, cost, time and
any error per job. It is the input for evaluation later, and it makes reruns
cheap: jobs whose image already exists are skipped.
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .client import BFLClient, ModerationError

log = logging.getLogger(__name__)


def load_catalog(path: str | Path) -> list[dict[str, Any]]:
    """Read a YAML catalog: `defaults` (shared params) + a list of `jobs`."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    defaults = data.get("defaults") or {}
    jobs = []
    for job in data.get("jobs") or []:
        if "id" not in job or "prompt" not in job:
            raise ValueError(f"every job needs an id and a prompt: {job}")
        jobs.append({**job, "params": {**defaults, **(job.get("params") or {})}})
    ids = [j["id"] for j in jobs]
    if len(ids) != len(set(ids)):
        raise ValueError("job ids must be unique")
    return jobs


def _run_one(client: BFLClient, job: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    params = dict(job["params"])
    ext = params.get("output_format", "jpeg").replace("jpeg", "jpg")
    out_path = out_dir / f"{job['id']}.{ext}"
    record: dict[str, Any] = {
        "id": job["id"],
        "prompt": job["prompt"],
        "params": params,
        "images": job.get("images"),
        "model": client.model,
        "region": client.region,
        "file": str(out_path),
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        result = client.generate(job["prompt"], images=job.get("images"), out_path=out_path, **params)
        record.update(
            status="ok",
            task_id=result.task_id,
            cost=result.cost,
            settled_cost=result.settled_cost,
            seconds=result.seconds,
            polling_host=result.polling_host,
            delivery_host=result.delivery_host,
        )
    except ModerationError as exc:
        record.update(status="moderated", stage=exc.stage, reasons=exc.reasons)
        _add_task(record, exc)
    except Exception as exc:  # noqa: BLE001 - one failed job must never stop the batch
        record.update(status="error", error=f"{type(exc).__name__}: {exc}")
        _add_task(record, exc)
    return record


def _add_task(record: dict[str, Any], exc: Exception) -> None:
    """If the job was submitted before it failed, keep its task id and submit cost."""
    task = getattr(exc, "task", None)
    if task:
        record.update(task_id=task.get("id"), cost=task.get("cost"), submitted=True)


def run_batch(
    client: BFLClient,
    jobs: list[dict[str, Any]],
    out_dir: str | Path,
    *,
    concurrency: int = 3,
    force: bool = False,
) -> list[dict[str, Any]]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = out_dir / "manifest.jsonl"

    todo = []
    for job in jobs:
        if not force and any((out_dir / f"{job['id']}.{ext}").exists() for ext in ("jpg", "png")):
            log.info("skip %s (already generated)", job["id"])
            continue
        todo.append(job)

    records = []
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool, manifest.open("a", encoding="utf-8") as fh:
        futures = {pool.submit(_run_one, client, job, out_dir): job for job in todo}
        for fut in as_completed(futures):
            try:
                rec = fut.result()
            except Exception as exc:  # noqa: BLE001 - _run_one should not raise; be safe anyway
                job = futures[fut]
                rec = {"id": job["id"], "prompt": job["prompt"], "status": "error",
                       "error": f"{type(exc).__name__}: {exc}"}
            records.append(rec)
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            log.info("%-24s %s", rec["id"], rec["status"])
    return records


def summarize(records: list[dict[str, Any]]) -> str:
    ok = [r for r in records if r["status"] == "ok"]
    costs = [r["cost"] for r in ok if r.get("cost") is not None]
    secs = sorted(r["seconds"] for r in ok)
    lines = [
        f"jobs run:   {len(records)}",
        f"ok:         {len(ok)}",
        f"moderated:  {sum(r['status'] == 'moderated' for r in records)}",
        f"errors:     {sum(r['status'] == 'error' for r in records)}",
    ]
    if costs:
        lines.append(f"cost:       {sum(costs):.3f} credits total (as reported at submit)")
    failed_paid = [r["cost"] for r in records if r["status"] != "ok" and r.get("submitted") and r.get("cost") is not None]
    if failed_paid:
        lines.append(f"            plus up to {sum(failed_paid):.3f} for {len(failed_paid)} submitted job(s) that failed later")
    if secs:
        lines.append(f"latency:    median {secs[len(secs) // 2]:.1f}s, max {secs[-1]:.1f}s")
    hosts = sorted({h for r in ok for h in (r.get("polling_host"), r.get("delivery_host")) if h})
    if hosts:
        lines.append(f"processed:  {', '.join(hosts)}")
    return "\n".join(lines)
