"""Command line entry points for ip.clips.v1.

  python -m clip_prompt.cli generate --input samples/transcripts/P01.json --out out.json
  python -m clip_prompt.cli batch --input-dir samples/transcripts --out-dir samples/outputs
  python -m clip_prompt.cli validate --input samples/transcripts/P01.json --payload out.json

`generate` runs the configured provider (stub by default), validates the payload
and only then writes it. `batch` does the same for every transcript in a folder
and prints one JSON line per period with the per-check pass state.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .desensitize import StubDesensitizer
from .providers import ProviderError, get_provider
from .review_queue import enqueue_for_review
from .validators import run_all


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")


def _summary(checks: dict) -> dict:
    return {name: ("pass" if not errors else "fail:" + str(len(errors))) for name, errors in checks.items()}


def generate_one(transcript: dict, provider_name: str | None = None) -> tuple[dict, dict]:
    transcript = dict(transcript)
    transcript["chapters"] = [
        dict(chapter, utterances=[dict(u, text=StubDesensitizer().desensitize(u["text"], transcript["project"]["org_id"], transcript["project"]["site_id"])) for u in chapter["utterances"]])
        for chapter in transcript["chapters"]
    ]
    provider = get_provider(provider_name)
    payload = provider.generate({"input": transcript})
    checks = run_all(payload, transcript)
    return payload, checks


def cmd_generate(args: argparse.Namespace) -> int:
    transcript = _read(Path(args.input))
    payload, checks = generate_one(transcript)
    failed = {k: v for k, v in checks.items() if v}
    if failed:
        print(json.dumps({"status": "fail", "checks": failed}, ensure_ascii=False, indent=2))
        return 1
    _write(Path(args.out), payload)
    queued = None
    if args.queue_dir:
        queued = enqueue_for_review(payload, args.queue_dir)
    print(json.dumps({"status": "ok", "out": str(args.out), "clips": len(payload["clips"]), "checks": _summary(checks), "review": queued}, ensure_ascii=False))
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    src = Path(args.input_dir)
    out_dir = Path(args.out_dir)
    failures = 0
    for path in sorted(src.glob("*.json")):
        transcript = _read(path)
        try:
            payload, checks = generate_one(transcript)
        except (ProviderError, Exception) as exc:  # noqa: BLE001 - batch reports each file
            failures += 1
            print(json.dumps({"period_id": path.stem, "status": "error", "error": str(exc)}, ensure_ascii=False))
            continue
        failed = {k: v for k, v in checks.items() if v}
        record = {"period_id": payload["period_id"], "file": path.name, "clips": len(payload["clips"]), "checks": _summary(checks), "status": "pass" if not failed else "fail"}
        if failed:
            failures += 1
            record["failures"] = failed
        else:
            _write(out_dir / (path.stem + ".json"), payload)
        print(json.dumps(record, ensure_ascii=False))
    return 1 if failures else 0


def cmd_validate(args: argparse.Namespace) -> int:
    transcript = _read(Path(args.input))
    payload = _read(Path(args.payload))
    checks = run_all(payload, transcript)
    failed = {k: v for k, v in checks.items() if v}
    print(json.dumps({"checks": _summary(checks), "failures": failed}, ensure_ascii=False, indent=2))
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clip_prompt.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="generate and validate one period")
    gen.add_argument("--input", required=True, help="desensitized transcript JSON")
    gen.add_argument("--out", required=True, help="payload output path")
    gen.add_argument("--queue-dir", default=None, help="optional L1 review queue directory")
    gen.set_defaults(func=cmd_generate)

    batch = sub.add_parser("batch", help="generate and validate every transcript in a folder")
    batch.add_argument("--input-dir", required=True)
    batch.add_argument("--out-dir", required=True)
    batch.set_defaults(func=cmd_batch)

    val = sub.add_parser("validate", help="validate an existing payload against a transcript")
    val.add_argument("--input", required=True)
    val.add_argument("--payload", required=True)
    val.set_defaults(func=cmd_validate)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

