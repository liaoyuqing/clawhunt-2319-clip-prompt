"""Acceptance runner: validate the 5 sample payloads and print a machine summary.

Used verbatim for the evidence logs in `evidence/`. Exit code 0 means every
period passed every check; 1 means at least one check failed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

from clip_prompt.validators import run_all

ROOT = ROOT_DIR
TRANSCRIPTS = ROOT / "samples" / "transcripts"
OUTPUTS = ROOT / "samples" / "outputs"


def main() -> int:
    periods = sorted(p.stem for p in TRANSCRIPTS.glob("P*.json"))
    failures = 0
    rows = []
    for period in periods:
        transcript = json.loads((TRANSCRIPTS / (period + ".json")).read_text(encoding="utf-8"))
        payload = json.loads((OUTPUTS / (period + ".json")).read_text(encoding="utf-8"))
        checks = run_all(payload, transcript)
        chapters = sorted({clip["chapter_id"] for clip in payload["clips"]})
        longest_line = max(len(line) for clip in payload["clips"] for line in clip["subtitle_lines"])
        row = {
            "period_id": period,
            "clips": len(payload["clips"]),
            "chapters": chapters,
            "longest_subtitle": longest_line,
            "durations": [clip["target_duration_s"] for clip in payload["clips"]],
            "checks": {name: ("pass" if not errors else "FAIL") for name, errors in checks.items()},
        }
        row["status"] = "pass" if not any(checks.values()) else "fail"
        if row["status"] != "pass":
            failures += 1
            row["errors"] = {name: errors for name, errors in checks.items() if errors}
        rows.append(row)
    print(json.dumps({"periods": rows, "failed": failures}, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())