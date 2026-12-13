# Approval: agent hardening (P1-P6)

Status: **APPROVED** by the project owner on 2026-12-12 ("proceed with the
planned changes"). The mission asks for the changes, the tests updates and the
commits. The work is delivered on the `p` branch series, one commit per change.

## Why this needs an approval

The mission says: do not edit `src/` without a separate approval artifact. This
file is that artifact. Each phase lists the `src/` files it touches.

## P1 — Record agent metrics

- Files: `src/agent/agent_metrics.py` (new),
  `src/agent/session/session_run_turns.py`.
- Change: record one event per tool call and one event per finished turn in the
  existing `metric_events` table. Failures are ignored, so metrics never break
  a turn. Close the sink when the session exits.
- Test: `tests/unit/test_agent_metrics_wiring.py`.
- Risk: low. The sink is optional and guarded.

## P2 — Bound tool rounds and tool calls for every provider

- Files: `src/agent/session/session_run_turns.py`,
  `tests/integration/test_agent_runtime.py`, `docs/configuration.md`.
- Change: local providers now use the configured `agent.max_tool_iterations`
  and `agent.max_tool_calls` caps. An online session keeps its consent choice,
  so online behaviour does not change.
- Test: updated `test_local_model_tool_calls_are_capped` plus the existing
  online limit tests.
- Risk: medium. A long local task can stop at the cap. The cap is configurable
  and the stop message tells the user.
- Behaviour change: `test_local_model_tool_call_count_is_not_capped` asserts
  the old uncapped behaviour. It is replaced, not weakened, because the default
  changed on purpose.

## P3 — Checkable mission and step evidence

- Files: `src/agent/task_orchestrator.py`, `src/agent/missions.py`,
  `tests/unit/test_task_orchestrator.py`, `tests/unit/test_missions.py`,
  `tests/unit/test_mission_controller.py`.
- Change: evidence becomes a typed record (`test`, `file`, `url`, `manual`).
  `verify_step` rejects an unknown type, an empty reference and a failing
  result. Mission steps store the typed record as JSON. A plain string is still
  accepted as `manual` evidence so old missions keep working.
- Test: the unit files above.
- Risk: medium. Storage format changes for new records only.

## P4 — Agent behaviour suite

- Files: `tests/agent_eval/` (new), `scripts/agent_eval.py` (new).
- Change: scripted, offline cases for the agent loop, mission guards,
  evidence checks and metrics. The runner prints one line per case.
- Test: `tests/agent_eval/test_agent_behaviour.py`.
- Risk: low. New files only.

## P5 — Extract the turn limit and stop rules

- Files: `src/agent/session/turn_limits.py` (new),
  `src/agent/session/session_run_turns.py`.
- Change: move the limit computation and the stop message out of the 1,900-line
  turn module into a small tested module. No behaviour change.
- Test: `tests/unit/test_turn_limits.py` plus the existing agent tests.
- Risk: low. Pure move plus a thin call.

## P6 — Remove the `F821` waivers

- Files: `src/agent/runtime.py`, `src/agent/turn_executor.py`,
  `src/agent/provider_selection.py`, `src/agent/task_commands.py`,
  `src/agent/model_selection.py`, `docs/audit.md`.
- Change: remove `F821` from the file-level `noqa` lines. `ruff` reports no
  undefined names without the waiver. `F401` stays, with a comment, because the
  modules are intentional re-export facades.
- Test: `ruff check .` plus the unit suite.
- Risk: low.

## P7 — Split the run-turns module (owner request, 2026-12-13)

- Request: split the remaining 1,900-line
  `src/agent/session/session_run_turns.py` into smaller modules, one move per
  commit, with no behaviour change.
- Files: `src/agent/session/session_run_turns.py` and the new
  `session_prompting.py`, `session_retrieval.py`, `session_turn_loop.py`,
  `session_code_task.py` and `session_turn_commands.py`.
- Change: move the maintenance prompt, the knowledge-base refresh and search,
  the agent tool loop, the code-task workspace setup and the slash-command
  chain into those modules.
  Each move keeps the same code, messages and fallbacks. The turn module
  passes its state in and applies the returned state.
- Test: the existing unit suite, `tests/integration/test_agent_runtime.py` and
  `tests/agent_eval`, run under `ulimit -v 2400000`.
- Risk: low. Moves only, no behaviour change.

## Checks

Every phase runs `ruff check .`, `ruff format --check .` and the focused tests
under `ulimit -v 2400000`.
