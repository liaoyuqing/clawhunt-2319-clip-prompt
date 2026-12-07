"""Validate the sample transcripts against the input schema.

Guards the input side of the contract: the generator only ever sees
transcripts that already satisfy `schema/clips_input.schema.json`, and the
`sensitive_marks` ranges must point at utterances that actually exist
(an orphan range would silently protect nothing).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

from jsonschema import Draft202012Validator

ROOT = ROOT_DIR


def mark_errors(transcript: dict) -> list[str]:
    seqs = {u["seq"] for chapter in transcript.get("chapters", []) for u in chapter["utterances"]}
    problems: list[str] = []
    for mark in transcript.get("sensitive_marks", []):
        for seq in range(mark["seq_from"], mark["seq_to"] + 1):
            if seq not in seqs:
                problems.append(f"sensitive_mark seq {seq} not in utterances")
    placeholders = set(transcript.get("forbidden_placeholders", []))
    text = "\n".join(u["text"] for chapter in transcript.get("chapters", []) for u in chapter["utterances"])
    for token in sorted(placeholders):
        if token not in text:
            problems.append(f"placeholder {token} never appears in transcript")
    return problems


def main() -> int:
    schema = json.loads((ROOT / "schema" / "clips_input.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    failed = 0
    for path in sorted((ROOT / "samples" / "transcripts").glob("*.json")):
        transcript = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(transcript), key=lambda e: list(e.path))
        record = {"file": path.name, "period_id": transcript.get("period_id"), "chapters": len(transcript.get("chapters", [])),
                  "utterances": sum(len(c["utterances"]) for c in transcript.get("chapters", [])),
                  "sensitive_marks": len(transcript.get("sensitive_marks", [])),
                  "status": "pass" if not errors else "fail"}
        problems = mark_errors(transcript)
        if errors:
            failed += 1
            record["errors"] = [{"path": "/".join(str(p) for p in e.path), "message": e.message} for e in errors]
        if problems:
            failed += 1
            record["status"] = "fail"
            record["mark_errors"] = problems
        print(json.dumps(record, ensure_ascii=False))
    print(json.dumps({"failed": failed}, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())