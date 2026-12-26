# Brok Assistant 1.3.0rc3 | Engineering audit

**Recommendation.** Use the candidate on a separate kit workspace for the six graded examples at concurrency one. Keep the existing submitted results untouched. The highest documented official result remains 85.5 for v1.1. There is no verified basis for claiming a new rank or replacing a validated competition build yet.

## RC3 workflow replay

[Six original office workflows](office-six.md) exercised file conversion, HTML grouping, GUI actions and interrupted refunds using the same scripted model responses for both builds. All six plain controls passed both builds. The twelve targeted variants failed on RC2 and passed on RC3. This repeated on three sets of Windows inputs, and on GitHub Codespaces with the first set. See [per-case results](measurements/office-six.csv). The complete local RC3 suite passed 230/230. No official rewards were collected.

## RC2 verification

Runtime commit `d76718f` passed 179/179 offline tests on a clean checkout. This includes 24 matched cases and 32 additional edge and integration cases. RC1 fixtures were updated to supply structured fields, enabled button metadata and an explicit OCR completion flag. The same decision tests ran three times against each version.

| Scripted input family | RC1 `caf4a3c` per run | RC2 per run |
|---|---:|---:|
| Button label, disabled state, stale frame, replay and subsequent GUI read | 4/10 | 10/10 |
| Matching named HTML and JSON columns, including a note with a literal pipe | 2/5 | 5/5 |
| Financial thresholds, dates and a failed GUI predicate | 3/9 | 9/9 |
| Total | 9/24 | 24/24 |

These are selected regression tests. The caller supplies the desired action and predicates. RC1 ignores unknown fields. The comparison measures tool handling of those inputs. It cannot estimate how often the live models will interpret an exception correctly, emit the fields or recognize a row. A verified status records an observed match, without proving the underlying policy decision. The 95+ target requires a fresh official evaluation.

- **Before acting** the harness evaluates supplied `checks` using decimal amounts and ISO dates. It validates a whole request batch before sending. The model still has to extract the applicable rule, amounts, currency and date from the right source. Missing predicates are possible on tasks without explicit constraints.
- **On screen** each declared write checks the label and enabled state from a fresh crop. A visible conflicting row ID stops the click. Some buttons sit outside tables and have no visible ID. A subsequent complete numbered transcript can verify a unique row. An omitted page gets at most one targeted retry per call when over 75 seconds remain, with a 20-second timeout. Overlapping rows, clipped transcripts, ambiguous headers and non-tabular forms can require more inspection.
- **On web tasks** read-back keeps named fields and shares a GET across records on the same URL. Known partial JSON responses stay unverified. The local HTTP integration test persisted one record in both the ordinary case and the dropped-response case. Only the loopback application was contacted.
- **Next experiment** run the six graded examples at concurrency one. Audit disagreements on identical button labels in adjacent rows, multi-step confirmations, missing page numbers and policy exceptions. Compare completion, wrong actions, time and token use with the same inputs on RC1. Repeat difficult variants three times before a fresh 100-task batch. Record absent scores separately from zeroes.

Reproduce the paired comparison in a fresh working directory with the development dependencies installed.

~~~bash
git worktree add --detach ../brok-rc1 caf4a3c
cp tests/test_decisions.py ../brok-rc1/tests/
for n in 1 2 3
do
  (cd ../brok-rc1 && python -m pytest -q tests/test_decisions.py)
  python -m pytest -q tests/test_decisions.py
done
python -m pytest -q
python scripts/probes.py
~~~

## Provenance and constraints

The fresh clone was clean on main at cd23948e770d65d08da19358d6e7f38edd7cb3d1. Local branch baseline/v1.2-cd23948 preserves it. Branch optimization/verified-execution contains runtime and test changes at f9d0827, followed by documentation. The branch is now under review in [PR #2](https://github.com/hieugia090806/vnpt-ai-hackathon-office-agent/pull/2). No credentials, private task material, jobs or organizer packages accompany this branch.

The 23 December English and Vietnamese design PDFs describe a four-step proposal. The architecture PDF shows Swift as default. The 24 December handbook predates the team's second batch and recommends two workers in parts of its runbook. The 74-entry journal supersedes those recommendations, especially entries 37, 55, 62, 65, 68 and 71. The five-stage implementation and Pro-first routing remain. The supplied screenshot shows timeout, quota and optional-package warnings. It does not measure frequency, and the 4,096-token truncation message reflects an older limit than cd23948.

The [organizer's Track 2 rules](https://vnptai.io/sovereign-intelligence-now) specify 600 seconds, three organizer models via their gateway, 100 public tasks and reference-only Round 1 accuracy. Hidden scoring allocates 70 points to accuracy, 20 to completing the same task across three runs and 10 to token efficiency per completed task. The public wording does not give normalization, pricing or a quota contract. No composite was computed. Public wording calls the tool btc and lists the report among submission materials. The team's kit instructions call it track2. Follow the installed kit and portal Instruction for the exact mechanism. Never insert a report into an already packed ZIP.

## Historical baseline and RC1 measurements

| Evidence | Result | Interpretation |
|---|---|---|
| README v1.0 b0001 | 80.3 | Team-reported portal score |
| README v1.1 b0002 | 85.5, about 8 h 50 min, 36.6 M tokens | About 366k per public task by division. Wall time includes scheduling |
| README v1.2 | Four graded examples at 1.0 once each, 38–330 s | No full score. D4 and D5 not rerun there |
| Unmodified v1.2 runtime on this host | 75/75 original tests in 19.68 s | Same test inputs with Windows path, timer and executable fixes |
| Candidate on clean checkout | 123/123 tests in 34.76 s | Includes 48 added cases. Durations of different suites do not measure agent speed |
| Same targeted probes, three runs on each version | 0/15 then 15/15 every run | Selected failing invariants. No statistical estimate of task success |
| Live candidate rewards, timeouts, per-model tokens, reviewer regressions | Unknown | No raw jobs, official kit, Docker, or configured VNPT access on the host. Codespaces listing unavailable with current CLI scope |

The first Windows run had 67 passes and 8 failures. Git Bash path conversion, python3 resolution, ImageMagick versus Windows convert and a zero-time assertion accounted for the difference after fixture repair. The candidate also updates original expectations deliberately. A late warning now leaves the gate active. Unstructured criticism cannot initiate edits. A known missed button stays blocked. Missing or skipped verification has a distinct end state. The screen test performs initial source snapshotting before it asks to finish.

[Baseline probes](measurements/baseline.json) · [Candidate probes](measurements/candidate.json) · [Gateway replay](measurements/replay.json). The fixtures are deliberately small and include no organizer data.

## Priorities and experiments

Impact is a qualitative estimate of the damage a failure can cause. Confidence rates the failure mechanism, not a score gain. The handbook counts 39 web, 23 screen and 38 file tasks. These are exposure counts, not measured failures.

| Priority and mechanism | Impact / confidence | Effort / risk | Test and decision |
|---|---|---|---|
| 1. A late warning skipped precommit review. A second call in one reply could release the first | High / high | Medium / medium | Late-gate probe 0/1 → 1/1. Keep the gate, require a later reasoning Pro turn, refuse fallback writes. Three simulated bilingual web runs each issued one POST and one GET |
| 2. POST success conflated transport and persistence. Duplicate or missing replies allowed replay | High / high | Medium / medium | One-send checks at 0, 200 and 503 improved 0/3 → 3/3. Preserve unknown state, separate confirmations, invalidate table cache, use explicit read-back. Reject automatic resend |
| 3. Stale coordinates, scroll loops and cropping | High / high | Medium / high | Navigation and unchanged-scroll checks 0/2 → 2/2. Moving-frame control, changed viewport and cursor comparison pass. Split committing clicks from fill and navigation. Measure additional turns on real screens |
| 4. Unfounded review changed correct work | High / high | Medium / medium | Text-only and reversed-operator probes 0/2 → 2/2. Require exact source and observed text, requirement ID, check and fix. Keep reasoning review. Reject non-reasoning fallback, which journal 65 found unreliable |
| 5. Optional, hypothetical and prohibited paths flagged as missing | Medium / high | Low / medium | Bilingual scope checks 0/6 → 6/6. Keep clause filters and quoted paths. Unusual punctuation or conditions spanning clauses need semantic review |
| 6. Excess screen context and evidence loss | Medium / high | Medium / low | First-frame removal 0/1 → 1/1. Synthetic estimate fell from 3,035 to 1,567 tokens. Retain exact observed tool text separately and retrieve by literal query |
| 7. Rate limits and silent streams | High / medium | Medium / medium | Mock deadlines, usage accounting, retry and pacing tests pass. Keep bounded, budgeted hedging for small calls only. Token and latency impact in production unknown |
| 8. Missing packages and numeric ambiguity | High / high | Low / low | Offline wheel import with site packages disabled, UTF-16, locale, duplicate keys, formulas and validation tests pass. Disable network setup by default |
| 9. Fast-model web exploration | High / historical | Low / high | Reject. Journal 71 reports excessive requests and timeout. No new live routing comparison available |

These are isolated behavior probes and a controlled hedge comparison. They are not nine separately graded model runs. Unknown values include expected score delta, actual token changes, end-to-end variance, OCR accuracy and verified partial completion. Kit-dependent experiments remain open.

## Runtime audit and limits

- **Agent and configuration.** Run.go used to cancel without joining work. It now closes dispatch, cancels and waits up to three seconds. Container commands use an inner Linux timeout and an outer deadline. Transfers also consume remaining time. Clock limits work to at most 545 seconds. The finish warning uses latency, pending writes, output count and token headroom. Once work is sent, neither cancellation nor a transport timeout proves that an application did nothing. Detached child processes, a frozen host and storage stalls require real Docker tests.
- **State and review.** R identifiers track planner requirements. F identifiers track structural file checks. The original task stays in context. A literal evidence quote can mark a requirement inspected. Model testimony alone cannot mark it verified. Recall searches full text returned to the harness before compaction. Truncated tool output, unseen pages and original images still require reopening the source. Exact quotes protect signs and operators but cannot prove logical entailment. Checkpoints cover regular output files before a supported objection. A failed subsequent structural check triggers restoration. A plausible yet wrong correction, forced termination before recheck or a directory output does not have that guarantee.
- **Web.** GET overview keeps its time and page caps. Repeated API offsets stop and are reported. Only task origins are accepted by the container fetch helper, and cross-origin redirects are blocked. brok.site() is the initial snapshot. brok.rows() loses its cached tables before POST. A W identifier links read-back to the submitted URL or payload. One matching row and two literal cells are required. This does not prove the correct business rule, column semantics or full coverage of paginated results. Equivalent requests with different bodies may evade exact deduplication. Unknown writes can remain blocked even if the server never received them.
- **Screen and OCR.** State signatures exclude click rings. The GUI compares full frames before pointing and scales to observed resolution. A single changed frame can mean a dialog or a clock. Screen actions remain attempted unless independent evidence exists. The screen-only guard restricts known alternative interfaces. Shell filtering is a guardrail, not a sandbox. Keep official network isolation. Numbered images, bounded OCR retries and reinspection of ambiguous fields remain. Duplicate labels are retried and incomplete scroll transcripts are flagged. Rotation options and mock page assignments were tested. Live recognition, moving dialogs and font availability remain unmeasured.
- **Office tools.** The bundled pure Python openpyxl 3.1.5 and et_xmlfile 2.0.0 wheels are unchanged. Optional pandas, python-docx, pdfplumber, Pillow and lxml are unnecessary for setup. Python XML/ZIP readers cover DOCX and PPTX. PDF text and rasterization require Poppler. ImageMagick and fonts support crops and numbering. LibreOffice is needed for legacy formats and formula recalculation. X11 needs xdotool and import. Linux shell paths assume bash, timeout, cp and standard core utilities. Numeric, join and workbook helpers are available to generated scripts. Business-specific totals, correct backup chains and semantic policies still require appropriate calls.
- **Trajectory.** Atomic ATIF saves retain response IDs and distinguish discarded streams. Gateway metadata records issued attempts, exceptions, unknown usage and waits. Harbor schema checks pass on synthetic runs. Calls with no response ID cannot supply one. No official packer validation was possible.

## Routing, timing and token costs

V Pro handles planning, business decisions, reasoning recovery and review. Flash handles long transcripts and summaries. Swift checks click targets and can take fallback turns. No new model service is used. The supplied gateway and the three exact model IDs are checked at runtime. A changed organizer URL or alias requires reconciliation before running.

Replay used a fake stream, a scaled 80 ms hedge threshold, a 320 ms first-word limit and three sequential repetitions per cell. Each fake answer was fixed to the same text. Times are host medians in milliseconds. Issued counts are totals over three trials.

| First response delay | Short off / guarded | Short requests | Long off / guarded | Long requests |
|---|---|---|---|---|
| 10 ms | 62 / 63 | 3 / 3 | 63 / 62 | 3 / 3 |
| 150 ms | 188 / 156 | 3 / 6 | 187 / 188 | 3 / 3 |
| 700 ms | 438 / 156 | 6 / 6 | 437 / 438 | 6 / 6 |

The 150 ms short case doubles issue count. The 700 ms case replaces a later retry. Two responses in the guarded 150 ms case had unknown usage. Cancellation cannot be treated as free. The synthetic token estimator uses empty stand-in images, and the added schema and memory also cost tokens. A 20–35% batch reduction is unproven. Compare hedge_after=0 to the guarded default on the same examples before choosing a release.

## Configuration for evaluation

| Setting | Candidate default and meaning |
|---|---|
| concurrency | -n 1. Quota sharing is in-process only. Keep other workers on the same key idle |
| rpm / tpm / pro_weight | 18 / 180000 / 1.6. Estimated weighted calendar-minute budgets, reconciled on known usage. Observe Retry-After. No assumption of daily reset |
| hedge_after / hedge_max_tokens | 10 s / 16000 weighted estimated tokens. Zero seconds disables hedging |
| extras | 0 skips optional network installs. Set to 1 only where pip access is permitted |
| wrap_up / review_deadline / soft_deadline | 270 / 430 / 470 seconds. Earlier warning possible. Review also needs room for correction |
| hard_deadline / return_by / review_timeout | 545 / 580 / 60 seconds. Work capped at 545. Cleanup includes a bounded client close |
| first_word_timeout / stall_timeout / call_timeout | 18 / 25 / 100 seconds. Calls are capped by remaining work time |
| token_cap_files, web, screen | 1.5 M each as warning thresholds. 120 steps, at most two corrections |
| compact_at / keep_turns / keep_images | 42000 / 6 / 2. Screen keeps the newest image-bearing turn |
| max_tokens / max_tokens_reasoning | 7000 / 12000. Review uses 8192 |

See [Config](../brok_agent/config.py) for all trial overrides. Changes to the official time limit, grader or task configuration are outside this workflow.

## Reproduction and staged validation

Use Python 3.12 in a clean Linux workspace. The local run used 3.12.16, Harbor 0.27.0, openai 3.76.1, pytest 9.2.0, pytest-asyncio 1.5.0 and openpyxl 3.1.5. Windows testing used Git Bash and portable ImageMagick with convert and compare on PATH. Keep Docker, the kit and its credentials separate.

~~~bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest
python scripts/probes.py
python scripts/replay.py
git worktree add --detach ../brok-base cd23948
repo="$PWD"
(cd ../brok-base && python "$repo/scripts/probes.py")
~~~

Use the same probe script from the candidate on both checkouts. For existing authorized, finished jobs the analyzer prints JSON to stdout. Keep the destination outside the kit.

~~~bash
python scripts/analyze.py "$KIT/jobs/$JOB" > "$repo/../brok-analysis-$JOB.json"
~~~

Analyze only the selected job. Counts refer to trials. Group and modality denominators exclude absent rewards from success and partial rates. Duration percentiles use nearest rank. Check coverage before interpreting event counts. Legacy trial.log matches and repeated tool arguments are proxies. The analyzer cannot infer a reviewer-caused regression from an ungraded trajectory. Compare artifacts or paired rewards separately.

On a fresh kit workspace, confirm its CLI and README first. The following is the repository's track2 variant. Supply KIT, EXAMPLE, JOB and BATCH as real, unique values. Configure the private gateway and all three VNPTAI_MODELS IDs in the kit as directed by the organizers.

~~~bash
repo="$PWD"
cd "$KIT"
. .venv/bin/activate
export PYTHONPATH="$repo:$PYTHONPATH"
track2 doctor
track2 run -p "tasks/examples/$EXAMPLE" --agent-import-path brok_agent.agent:BrokAgent -o jobs --job-name "$JOB"
python "$repo/scripts/summary.py" "jobs/$JOB"
~~~

1. Run the six graded examples one at a time. Compare actual rewards, valid trajectories, artifact evidence and seconds. Check an offline original container image. Stop for failed integration or lower correctness.
2. Replay matched difficult public modalities as separate trials, outside any final batch. Include long scans, paginated records, confirmation and policy exceptions. Cross-check source rows and app state independently. No rewards may be inferred from the end label.
3. Vary locale, dates at policy cutoffs, order, record counts, duplicate IDs, disabled controls, names and layout. Repeat the same scenario three times. Keep model routing fixed when varying the hedge threshold. Compare only runs with comparable verified completion.
4. Reserve a full run for adequate authorized quota and a stable host. Use the kit's unique batch syntax. The documented commands are below. Resume interruptions using the same official workflow.

~~~bash
track2 batch run --batch-id "$BATCH" --agent-import-path brok_agent.agent:BrokAgent -n 1
track2 submit pack "$BATCH"
~~~

### Release checklist

- [x] Keep brok_agent.agent:BrokAgent, separate task state, no benchmark IDs or answer tables added to runtime, organizer gateway only.
- [x] Run offline regression tests and synthetic ATIF validation. Keep official jobs, tasks and submissions unchanged.
- [ ] Verify the installed kit's gateway naming, launch command, quota, schema, report template and submission size limit. The handbook quotes 200 MB.
- [ ] Verify all six examples and screen-only workflows against actual Docker images. Confirm the packaged run contains complete trajectories and no secrets.
- [ ] Record the release commit, image digest, complete unmodified batch and official result. Have the team authorize leaderboard submission. Never repack or edit the organizer ZIP.
