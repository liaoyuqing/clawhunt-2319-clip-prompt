"""Validate the sample transcripts against the input schema.

Guards the input side of the contract: the generator only ever sees
transcripts that already satisfy `schema/clips_input.schema.json`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    schema = json.loads((ROOT / "schema" / "clips_input.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    failed = 0
    for path in sorted((ROOT / "samples" / "transcripts").glob("*.json")):
        transcript = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(transcript), key=lambda e: list(e.path))
        record = {"file": path.name, "period_id": transcript.get("period_id"), "chapters": len(transcript.get("chapters", [])),
                  "utterances": sum(len(c["utterances"]) for c in transcript.get("chapters", [])),
                  "status": "pass" if not errors else "fail"}
        if errors:
            failed += 1
            record["errors"] = [{"path": "/".join(str(p) for p in e.path), "message": e.message} for e in errors]
        print(json.dumps(record, ensure_ascii=False))
    print(json.dumps({"failed": failed}, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

