from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

from clip_prompt.stub_provider import build_payload
from clip_prompt.validators import run_all

ROOT = ROOT_DIR
def load(p): return json.loads(Path(p).read_text(encoding='utf-8'))
lines = ['# selected_quotes rework check (rework 1)', '']
for name in ['P01','P02','P03','P04','P05']:
    t = load(ROOT / 'samples' / 'transcripts' / f'{name}.json')
    base = build_payload(t)
    by_seq = {u['seq']: u for c in t['chapters'] for u in c['utterances']}
    cases = {
        'no_field': {k: v for k, v in t.items() if k != 'selected_quotes'},
        'empty': dict(t, selected_quotes=[]),
    }
    same_no = build_payload(cases['no_field']) == base
    same_empty = build_payload(cases['empty']) == base
    q = dict(t, selected_quotes=[{'seq': 3, 'text': by_seq[3]['text'], 'label': '结论'}, {'seq': 12, 'text': by_seq[12]['text'], 'label': '动作'}])
    p = build_payload(q)
    cov = p['quote_coverage']
    checks = run_all(p, q)
    fails = {k: v for k, v in checks.items() if v}
    sens = dict(t, selected_quotes=[{'seq': 16, 'text': by_seq[16]['text']}])
    ps = build_payload(sens)
    lines.append(json.dumps({
        'period': name,
        'quotes_covered': [c['covered'] for c in cov],
        'quote_clip_start': [c['clip_start_seq'] for c in cov],
        'checks_after_quotes': 'pass' if not fails else fails,
        'sensitive_quote_covered': ps['quote_coverage'][0]['covered'],
        'sensitive_quote_reason': ps['quote_coverage'][0].get('reason'),
        'unchanged_without_field': same_no,
        'unchanged_with_empty': same_empty,
        'chapters': sorted({c['chapter_id'] for c in p['clips']}),
    }, ensure_ascii=False))
Path('evidence/quote_coverage_check.jsonl').write_text(chr(10).join(lines) + chr(10), encoding='utf-8')
print(chr(10).join(lines))