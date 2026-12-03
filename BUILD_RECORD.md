# Build record (short version)

Two Claude Code sessions built cited-agent. Session 1 built the project. Session 2 ran in parallel near the end. The two sessions coordinated through cross-session messages.

This file replaces a 15,645-line export of both session logs. Turn labels point into the full log. S1 u22 means Session 1, user turn 22. Quotes are exact. All other text is summary. The full log is available on request.

Cut from the full log: private reasoning, system reminders, trimmed tool output, and repeated PR text. Emails and home paths stay redacted.

## Roles

| Who | Work |
|---|---|
| User | Set the plan and scope. Decided every disputed label. Chose which review findings to fix and which to only report. Wrote the live-case notes. Corrected two AI-drafted notes. |
| Claude Code, session 1 | Wrote code, tests, synthetic cases, doc drafts and fixes. Made the commits. |
| Claude Code, session 2 | Reviewed the PR as a skeptical reviewer. Added six live cases. Cleaned the code. Rewrote the docs. |
| Blind labeller agent | Labelled each case without seeing Claude's label. Same model family as the author, so the agreement is weak evidence. |

## Timeline

1. Plan and tests first (S1 u3 to u6). The user supplied EVAL_PLAN.md, chose to build from scratch, and set a 6-hour budget. Claude read the installed LangChain middleware and fake-model APIs before writing code. Claude computed the test fixture numbers by hand, so the tests do not check the code against itself. Result: 46 offline tests, six commits.
2. Label review (S1 u7). The user read the 19 open cases in one summary table and decided the borderline case, `velo-ok`. The user signed off all 20 labels. The docs later state the sign-off came from reading a table.
3. First live run (S1 u8). Four defects appeared. See "Caught by running the agent" below.
4. Docs and CI (S1 u9). Claude checked each doc claim against the code and the run history. Claude corrected three overstatements and replaced a paraphrased example with real output.
5. Adversarial review (S1 u21 to u23). The user wrote a reviewer prompt from the hiring criteria. A fresh agent attacked the PR. Claude reproduced every finding before acting. The user chose the fixes. Claude built a second loop, `agent-eval`, to measure the agent and not only the verifier.
6. Greptile review (S1 u31 to u37). Eleven threads over two rounds. Claude reproduced each finding, fixed the code with a test, and replied on the PR.
7. Parallel work (S1 u33 to u43, S2). The second session added six live cases, cleaned the code in five small commits, and rewrote the docs in plain style. The user stopped both sessions once when they collided (S1 u42).
8. Second review and PR #2 (S2 u1 to u18). The reviewer re-checked all claims. The user supplied note corrections. Claude opened PR #2 for the cleanup and docs commits.

## Where the user overrode or corrected the AI

| Turn | AI position | User decision | Result |
|---|---|---|---|
| S1 u19 to u20 | The work email sat in all 17 commits. Claude offered three fixes and recommended a fresh history. | Chose to rewrite only the `cited-agent` branch. | Email removed from the branch. `starter_agent.py` stays in the history of `main`. This is open. |
| S1 u22 | Claude recommended skipping an agent-level eval. | Chose "A + agent-level eval". | `agent-eval` command, three live runs. |
| S1 u22 | Claude refused to write the sign-off wording for the user. | Chose "State it as it happened". | README and DECISIONS describe the real sign-off process. |
| After agent-eval run 1 | The verifier rejected `【S1†L2】` citations. | Reversed the rule and accepted `【S#】`. | Reversal logged in DECISIONS with the evidence. |
| After agent-eval run 1 | Two of six questions got answers with no search. | Chose to report the problem and not fix the problem in this PR. | Listed as the next change to measure. |
| S1 u32 | Greptile flagged sentence splitting. A sentence like "The U.S. GDP grew [S1]." now fails. | Chose "when unsure, split". A visible false reject beats a hidden false accept. | Rule logged in DECISIONS. |
| S2 u3 to u4 | Claude found the README claimed the user rewrote every case note. The git history showed an AI draft. | Supplied two corrections: `arctic-bad` cited S1 where S2 was right, and `velo-ok` called a test "independent" without support. | README now says AI drafted the notes and the user checked them. |
| S2 u5 | Claude declined to add "human: signed off" to six new cases. Claude called this invented evidence. | Confirmed the review. | Six live cases entered the eval set. |

## Caught by running the agent

- An empty answer passed the verifier, because no sentences meant nothing failed. Empty answers are now rejected.
- Nemotron hidden reasoning used 8,343 output tokens and returned no answer. With reasoning off, the same question used 644.
- The model answered "this year" with 2024 data. The prompt now carries today's date, and search takes a `time_range`.
- The model cited as `【S1†L2】`. The repair prompt now names the `[S1]` format, and the verifier reads both forms.
- Output crashed a Windows console and lost the captured run. Output is UTF-8 and the run saves before printing.
- On agent-eval run 1, the agent answered two of six questions without searching and invented its citations. The verifier caught both.
- A second agent-eval run with the same prompt and model overwrote the first file. Run files now carry the start time.

## Caught by checking AI output

- The verifier docstring claimed "zero false accepts". The results contradicted the claim. Claude removed the claim.
- Claude replaced a paraphrased README example with real output and corrected the repair-pass figure from "2 of 3" to 4 of 12.
- Seven verifier holes reproduced. Three sentence-splitting holes are fixed. Four number holes stay open and each has a `test_known_gap_*` test.
- Agent-eval runs 2 and 3 used one prompt and one model. They passed 1 of 6 and 5 of 6 on the first try. One run of six questions cannot separate a prompt change from noise. `--compare` informs and does not gate.
- Greptile found signed numbers, quoted sentences after a citation, URL markup injection, a gate reading an empty pool as 0%, and lost work after a failed request. Claude reproduced the terminal escape bug before the fix. Web text with ESC characters would rewrite the screen and fake a "Passed" line.
- Claude commit `68b62c0` swept up the other session uncommitted edits. Claude reported the mix and re-ran the tests. Claude also stated the cleanup commits were unpushed. The other session corrected this.

## Observability

- Each run emits OpenTelemetry spans named after the GenAI semantic conventions: `invoke_agent`, model call, `execute_tool`, and `verify_citations`.
- Attributes include `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model` and `gen_ai.usage.*`. The reviewer found `gen_ai.provider.name` missing. Claude added the attribute.
- Spans hold counts and verdicts. They never hold prompts, answers or keys. This keeps a trace safe to share. The cost: a trace shows a check failed, not the failing text.
- A custom `TracingMiddleware` wraps model and tool calls. Tests read spans through an in-memory exporter.
- Spans go to a JSON lines file through the SDK console exporter. No OTLP exporter is configured. This is listed as a known gap. The sample trace is `docs/sample_trace.jsonl`. The reviewer noted the file predates the provider attribute.

## Final state

| Item | Value |
|---|---|
| Offline tests | 93, 99% coverage |
| Eval cases | 28 (20 synthetic, 8 live) |
| Wrong-meaning false accepts | 7 of 10 (95% interval 40% to 89%) |
| False rejects on correct answers | 1 of 10 |
| Agent-eval first-try passes | 2/6, 1/6, 5/6 |
| CI | ruff, tests with coverage, verifier gate |


## Open items

- The agent skips search on some questions. The fix is not yet measured.
- Each agent-eval question needs several runs before `--compare` gates anything.
