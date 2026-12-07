"""Build the evidence PNG for the 5 sample periods.

Writes `evidence/clips_evidence.png` (a real PNG with a real pixel size) plus a
JSON sidecar with the numbers drawn in it, so the image can be regenerated
from source rather than hand-made.
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from clip_prompt.validators import run_all  # noqa: E402

ROOT = ROOT_DIR
TRANSCRIPTS = ROOT / "samples" / "transcripts"
OUTPUTS = ROOT / "samples" / "outputs"
EVIDENCE = ROOT / "evidence"


def png_size(path: Path) -> tuple[int, int, str]:
    data = path.read_bytes()
    magic = data[:8].hex()
    width, height = struct.unpack(">II", data[16:24])
    return width, height, magic


def main() -> int:
    periods, durations, chapter_counts, longest = [], [], [], []
    for path in sorted(TRANSCRIPTS.glob("P*.json")):
        transcript = json.loads(path.read_text(encoding="utf-8"))
        payload = json.loads((OUTPUTS / (path.stem + ".json")).read_text(encoding="utf-8"))
        checks = run_all(payload, transcript)
        assert not any(checks.values()), checks
        periods.append(path.stem)
        durations.append([clip["target_duration_s"] for clip in payload["clips"]])
        chapter_counts.append(len({clip["chapter_id"] for clip in payload["clips"]}))
        longest.append(max(len(line) for clip in payload["clips"] for line in clip["subtitle_lines"]))

    figure, axes = plt.subplots(1, 2, figsize=(11.0, 4.2), dpi=160)
    positions = range(len(periods))
    axes[0].bar(positions, [min(items) for items in durations], color="#2f6f8f", label="min")
    axes[0].bar(positions, [max(items) - min(items) for items in durations],
                bottom=[min(items) for items in durations], color="#8fb8c9", label="range")
    axes[0].axhline(30, color="#c0392b", linestyle="--", linewidth=1)
    axes[0].axhline(60, color="#c0392b", linestyle="--", linewidth=1)
    axes[0].set_xticks(list(positions))
    axes[0].set_xticklabels(periods)
    axes[0].set_ylim(0, 70)
    axes[0].set_title("target_duration_s per period (3 clips)")
    axes[0].set_ylabel("seconds")
    axes[0].legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, fontsize=8, frameon=False)

    axes[1].bar([p - 0.2 for p in positions], chapter_counts, width=0.4, color="#3a7d44", label="chapters used")
    axes[1].bar([p + 0.2 for p in positions], longest, width=0.4, color="#a67c00", label="longest subtitle")
    axes[1].axhline(2, color="#3a7d44", linestyle=":", linewidth=1)
    axes[1].axhline(16, color="#a67c00", linestyle=":", linewidth=1)
    axes[1].set_xticks(list(positions))
    axes[1].set_xticklabels(periods)
    axes[1].set_ylim(0, 20)
    axes[1].set_title("chapter diversity and subtitle length")
    axes[1].legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, fontsize=8, frameon=False)

    figure.suptitle("ip.clips.v1 - 5 fabricated periods, all checks pass", fontsize=11)
    figure.tight_layout()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    image = EVIDENCE / "clips_evidence.png"
    figure.savefig(image)

    width, height, magic = png_size(image)
    sidecar = {
        "periods": periods,
        "durations": durations,
        "chapter_counts": chapter_counts,
        "longest_subtitle": longest,
        "png": str(image.relative_to(ROOT)).replace("\\", "/"),
        "magic": magic,
        "width": width,
        "height": height,
        "bytes": image.stat().st_size,
    }
    (EVIDENCE / "clips_evidence.json").write_text(json.dumps(sidecar, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    print(json.dumps(sidecar, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
