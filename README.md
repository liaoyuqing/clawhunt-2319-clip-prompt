# ip.clips.v1 · 30–60 秒切片脚本生成提示词与调用代码

会员空间平台「个人 IP 内容助手」的切片脚本生成能力：提示词文件 + 可运行调用代码 + JSON Schema +
5 期虚构样例运行结果 + 单元测试。输出为 L1 草稿，进入人工复核队列，员工确认后才交剪辑，**不直接对外发送**。

## 目录

| 路径 | 内容 |
| --- | --- |
| `prompts/ip.clips.v1.md` | 提示词文件（版本号 `ip.clips.v1`，含 2 条虚构 few-shot） |
| `schema/clips_input.schema.json` | 输入结构（脱敏转写稿 + 章节 + 敏感标记 + 占位符 + scopes） |
| `schema/clips_output.schema.json` | 输出结构（`clips[]` 及全部长度/取值约束） |
| `src/clip_prompt/` | 调用代码：provider 切换、确定性 stub 生成器、校验器、脱敏入口、复核队列 |
| `samples/transcripts/P01..P05.json` | 5 期虚构脱敏转写稿（含敏感标记与占位符段落） |
| `samples/outputs/P01..P05.json` | 5 期**真实运行**生成的 `clips[]` 结果 |
| `tests/` | 40 条单元测试 |
| `scripts/validate_run.py` | 验收校验：Schema、字幕长度与原文子串、章节多样性等 7 项 |
| `scripts/negative_control.py` | 反证：故意破坏每条规则，确认校验器会报错 |
| `scripts/make_report_assets.py` | 生成 `evidence/clips_evidence.png`（真实 PNG） |
| `evidence/` | 真跑日志与 PNG 证据 |

## 运行

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e . pytest

# 批量生成 5 期样例（输出 samples/outputs/）
python -m clip_prompt.cli batch --input-dir samples/transcripts --out-dir samples/outputs

# 单期生成并写入本地复核队列
python -m clip_prompt.cli generate --input samples/transcripts/P01.json --out /tmp/p01.json --queue-dir /tmp/review

# 校验已有输出
python -m clip_prompt.cli validate --input samples/transcripts/P01.json --payload samples/outputs/P01.json
```

> 未安装为包时，先设置 `PYTHONPATH=src`（Windows：`$env:PYTHONPATH="src"`）。

## 模型接入点

默认使用**确定性 stub**（`CLIP_PROMPT_PROVIDER=stub`）：纯规则选段 + 抽取式文案，无网络、无随机数，
同一输入必得同一输出，供 CI 与离线验收使用。真实模型走 OpenAI 兼容的 chat 接口，只需设环境变量：

| 变量 | 说明 |
| --- | --- |
| `CLIP_PROMPT_PROVIDER` | `stub`（默认）/ `openai_compat` |
| `CLIP_LLM_BASE_URL` | 兼容端点根地址，代码拼接 `/chat/completions` |
| `CLIP_LLM_MODEL` | 模型名 |
| `CLIP_LLM_API_KEY` | 凭据，仅在调用时从环境变量读取，不落盘、不写日志 |
| `CLIP_PROMPT_TIMEOUT` | 超时秒数，默认 60 |

接入点实现见 `src/clip_prompt/providers.py::OpenAICompatProvider`；它把 `prompts/ip.clips.v1.md` 作为 system prompt，
把输入 JSON 作为 user 消息，要求返回 JSON 对象。生成的 payload 仍会走同一套 `validators.run_all()`，
不通过则整份作废（不吞错、不降级重试）。

## 统一脱敏入口

所有转写稿在生成前必须经 `src/clip_prompt/desensitize.py`。仓库内是严格桩 `StubDesensitizer`：
空稿、含邮箱/证件/手机号字样、含 ≥11 位连续数字的文本一律拒绝，其余原样返回。生产环境替换为平台统一脱敏服务，
`desensitize(transcript, org_id, site_id) -> str` 调用契约不变。

## 业务约定

- 业务字段：`org_id`、`site_id` 随输入传入，落库时由调用方补齐 `id/created_at/...`（本单不建表，无数据库依赖）。
- AI 不计算金额：本模块不产出任何价格、佣金或分润字段。
- 授权：`project.scopes` 不含 `clips` 时 `build_payload` 直接抛 `GenerationError`，不产出草稿。
- 结果写 `review_queue.jsonl`，`review_status=draft_l1`、`requires_human_confirm=true`。

## 验收自检

```bash
python scripts/validate_inputs.py     # 5 期转写稿符合输入 schema，exit 0
python scripts/validate_run.py        # 5 期 × 7 项输出检查，全部 pass 时 exit 0
python scripts/negative_control.py    # 13 个破坏用例全部被捕获时 exit 0
python -m pytest -q                   # 55 passed（含 tests/test_inputs.py 的输入侧自洽用例）
python scripts/make_report_assets.py  # 生成 evidence/clips_evidence.png
```

真跑输出见 `evidence/`（含 exit code 与时间戳）。

## 输入样例与输入 Schema 的互证

`scripts/validate_run.py` 只校验输出。为了不让「输入侧」成为盲区，另加一条检查：5 期转写稿本身也必须是
`schema/clips_input.schema.json` 的合法实例（四个必填键、`scopes` 数组、`utterances[].seq` 为正整数等）。
同一个脚本还查**诱饵自洽性**：`sensitive_marks` 的每个 seq 必须真有对应 utterance（否则该区间什么也没保护，
而输出侧检查依然全绿），`forbidden_placeholders` 的每个占位符必须在正文里真的出现过。

```bash
python scripts/validate_inputs.py   # 5 期输入全部合法时 exit 0
```

结果写入 `evidence/input_schema.log`。

## 已知缺口

1. 自动验收使用确定性 stub，未调用真实大模型；真实模型的语义质量（钩子吸引力、标题可读性）未做人工评审。
2. 脱敏为桩实现，仅做几类明显特征的拒绝，未接入平台统一脱敏服务。
3. 字幕断行是规则式（标点优先 + 16 字上限），长句会在非标点处硬切，未做语义断句。
4. 时长按 4.2 字/秒折算，未使用真实语速或音频时长校准。
5. 复核队列为本地 JSONL 桩，未对接平台队列接口。
6. 仅支持中文为主的口播稿；中英混排按字符计长，未做分词。
