"""L1 review queue stub.

The generated payload is a draft, never an outbound asset. This module is the
integration point where the platform review queue is called; the shipped
implementation appends one JSON line to a local queue file so the flow is
testable offline.
"""
from __future__ import annotations

import json
from pathlib import Path


def enqueue_for_review(payload: dict, queue_dir: str | Path) -> dict:
    directory = Path(queue_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "review_queue.jsonl"
    record = {
        "queue": "ip.clips.l1",
        "period_id": payload.get("period_id"),
        "prompt_version": payload.get("prompt_version"),
        "review_status": "draft_l1",
        "requires_human_confirm": True,
        "clip_count": len(payload.get("clips", [])),
        "payload": payload,
    }
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + chr(10))
    return {"queue_file": str(target), "record": {k: record[k] for k in ("period_id", "review_status", "clip_count")}}

