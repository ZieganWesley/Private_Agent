# Source change approval — Python 2 `except` syntax in `src/`

- **Status:** NOT NEEDED. Do not apply this patch. See "Withdrawal" below.
- **Prepared:** 2026-12-10
- **Withdrawn:** 2026-12-11
- **Repository state:** branch `main`, commit `1b36cc1`
- **Scope:** 51 application source files, 112 changed lines
- **Change type:** syntax only. No behaviour change.

## Withdrawal (2026-12-11)

The report below used a Python 3.12 interpreter. The project requires Python
3.14 (`requires-python = ">=3.14"`), and Python 3.14 accepts `except A, B:`
without parentheses (PEP 758).

Measured on the real interpreter:

```
py=3.14.10 scanned=205 failed=0
```

The patch was applied, tested, then reverted. Reasons:

- `src/` does not need it, so it would change source for no benefit.
- `ruff format --check .` fails with the patch: ruff uses
  `target-version = "py314"` and removes the parentheses again, so 51 files
  would be "reformatted". Without the patch, `ruff format --check .` reports
  `390 files already formatted` and exits 0.
- The full suite passes on both forms (2033 passed, 17 skipped).

The binary job needs no source change. It builds from the current `main`.

## What is broken

51 of 205 Python files under `src/` do not parse. Every one fails with the same
error at the same construct: a Python 2 exception clause, `except A, B:`, which
Python 3 rejects.

The 51 files hold **112** such lines in total. A compile stops at the first
bad line in a file, so some files hide more than one. The patch fixes all 112.

Exact reproduced output from `compile()` over every `src/**.py` file, using
Python 3.12 (the wrong interpreter for this project):

```
scanned=205 failed=51
 1. src/agent/deferred_model.py:69  |  except TypeError, ValueError:
...
51. src/ui/status_bar.py:57  |  except OSError, ValueError:
```

```
SyntaxError: multiple exception types must be parenthesized
```

`src/cli.py:274` and `src/agent/runtime.py:1385` are in the list, so the program
cannot start and the test suite cannot collect.

## Proposed change

For each failing line, wrap the exception list in parentheses:

```diff
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
```

That is the whole change. The tuple form means exactly the same as the
comma form did in Python 2, so no code path changes. Trailing comments are
kept.

A ready-to-apply unified diff is next to this file:
`docs/approvals/2026-12-10-py2-except-syntax.patch`. It applies with
`git apply` or `patch -p1` from the repository root.

### Verified before you approve

I copied `src/` to a temporary directory, applied the patch there, and
recompiled every file. The dry run passed and the result was:

```
DRY_RUN_OK
after patch: scanned 205 failed 0
```

## Why this cannot be fixed outside the source

The failure is at compile time. Python refuses to build the module, so no
import happens and no code in it runs. Tests, `conftest.py`, scripts, CI config
and docs cannot repair invalid syntax, because they would need the module to
load first. No wrapper, monkeypatch or fixture can reach it. Only an edit to the
source line can fix it.

## Risk if unfixed

- `private-agent` cannot start: `src/cli.py` does not parse.
- The full test suite cannot collect, so every CI job turns red.
- CD cannot produce a release, because the build imports the package.
- Any downstream user on the current `main` gets an immediate `SyntaxError`.

Severity: blocking. No workaround exists in tests or tooling.

## Verification plan after approval

1. Apply the patch to `src/` only.
2. Recompile every file: expect `scanned 205, failed 0`.
3. Run `ruff check .` and `ruff format --check .`.
4. Run `mypy`.
5. Run the full suite under the memory cap:
   `ulimit -v 2516582 && python -m pytest -q`.
6. Report the counts. Do not push without your separate go-ahead.

## Rollback

`git checkout -- src/` restores every file. The change touches only `except`
lines and adds no imports, so a revert is safe.

## Files and symbols

| File | Line | Enclosing symbol | New text |
|---|---:|---|---|
| `src/agent/deferred_model.py` | 69 | `resolve_selection_models()` | `except (TypeError, ValueError):` |
| `src/agent/input_channel.py` | 78 | `_stdin_fd()` | `except (AttributeError, OSError, ValueError):` |
| `src/agent/input_channel.py` | 137 | `_run_screen()` | `except (EOFError, OSError, ValueError):` |
| `src/agent/input_channel.py` | 157 | `_run()` | `except (EOFError, OSError, ValueError):` |
| `src/agent/input_channel.py` | 172 | `_run_fd()` | `except (OSError, ValueError):` |
| `src/agent/input_channel.py` | 180 | `_run_fd()` | `except (OSError, ValueError):` |
| `src/agent/interactive.py` | 204 | `help_page_lines()` | `except (OSError, ValueError):` |
| `src/agent/interactive.py` | 258 | `wait_for_next_help_page()` | `except (EOFError, KeyboardInterrupt, OSError):` |
| `src/agent/interactive.py` | 276 | `load_custom_slash_commands()` | `except (OSError, UnicodeError):` |
| `src/agent/interactive.py` | 354 | `_watch_resize()` | `except (NotImplementedError, RuntimeError, ValueError):` |
| `src/agent/learning.py` | 614 | `_offer_skill_capture()` | `except (ValueError, OSError, sqlite3.Error):` |
| `src/agent/memory_context.py` | 160 | `_build_startup_memory_context()` | `except (OSError, UnicodeDecodeError, ValueError):` |
| `src/agent/memory_context.py` | 313 | `trim_rag_documents_to_budget()` | `except (TypeError, ValueError):` |
| `src/agent/memory_context.py` | 359 | `rag_result_limit()` | `except (TypeError, ValueError):` |
| `src/agent/memory_context.py` | 416 | `build_rag_context()` | `except (TypeError, ValueError):` |
| `src/agent/memory_context.py` | 1140 | `confirm_rebuild()` | `except (AttributeError, TypeError, ValueError):` |
| `src/agent/permissions.py` | 214 | `add_project_permission_rule()` | `except (json.JSONDecodeError, OSError, ValueError):` |
| `src/agent/project_paths.py` | 43 | `discover_project_resources()` | `except (OSError, RuntimeError):` |
| `src/agent/prompt_prefix.py` | 130 | `project_instructions()` | `except (OSError, ValueError):` |
| `src/agent/provider_selection.py` | 623 | `_choose_provider()` | `except (TypeError, ValueError, IndexError):` |
| `src/agent/providers/core.py` | 287 | `online_request_failure()` | `except (TypeError, ValueError):` |
| `src/agent/providers/provider_fallback.py` | 43 | `next_local_provider()` | `except (OSError, RuntimeError):` |
| `src/agent/providers/provider_fallback.py` | 109 | `_recover_on_another_provider()` | `except (EOFError, KeyboardInterrupt):` |
| `src/agent/providers/provider_resume.py` | 192 | `provider_loss_guidance()` | `except (OSError, RuntimeError):` |
| `src/agent/runtime.py` | 1385 | `_build_session_setup()` | `except (AttributeError, TypeError, ValueError):` |
| `src/agent/session/session_run_turns.py` | 194 | `maintenance_prompt()` | `except (KeyboardInterrupt, EOFError):` |
| `src/agent/session/session_run_turns.py` | 241 | `maintenance_prompt()` | `except (KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError):` |
| `src/agent/session/session_run_turns.py` | 477 | `maintenance_prompt()` | `except (KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError):` |
| `src/agent/session/session_run_turns.py` | 1149 | `maintenance_prompt()` | `except (AttributeError, TypeError, ValueError):` |
| `src/agent/session/session_run_turns.py` | 1216 | `maintenance_prompt()` | `except (AttributeError, TypeError, ValueError):` |
| `src/agent/session/session_run_turns.py` | 1888 | `maintenance_prompt()` | `except (KeyboardInterrupt, _rt.asyncio.CancelledError):` |
| `src/agent/session/session_summary.py` | 47 | `_print_context_state()` | `except (ImportError, OSError, RuntimeError, ValueError):  # pragma: no cover` |
| `src/agent/session/session_summary.py` | 52 | `_print_context_state()` | `except (TypeError, ValueError):` |
| `src/agent/session/session_summary.py` | 74 | `_print_context_state()` | `except (TypeError, ValueError):` |
| `src/agent/session/session_summary.py` | 79 | `_print_context_state()` | `except (TypeError, ValueError):` |
| `src/agent/session/session_summary.py` | 215 | `_summarize_and_save_session()` | `except (KeyboardInterrupt, asyncio.CancelledError):` |
| `src/agent/status.py` | 56 | `status_line()` | `except (ImportError, OSError, RuntimeError, ValueError):` |
| `src/agent/streaming.py` | 506 | `_record_call_once()` | `except (ValueError, OSError):` |
| `src/agent/streaming.py` | 526 | `_invoke_with_budget()` | `except (ValueError, OSError):` |
| `src/agent/task_commands.py` | 51 | `_task_age_label()` | `except (TypeError, ValueError):` |
| `src/agent/task_commands.py` | 737 | `show_task()` | `except (ValueError, OSError):` |
| `src/agent/task_commands.py` | 1024 | `_approved_coding_task_scope()` | `except (TypeError, json.JSONDecodeError):` |
| `src/agent/task_commands.py` | 1054 | `_approved_coding_task_scope()` | `except (KeyError, OSError, RuntimeError, TypeError):` |
| `src/agent/tool_display.py` | 172 | `file_uri()` | `except (OSError, RuntimeError, ValueError):` |
| `src/cli.py` | 274 | `main()` | `except (ValueError, OSError):` |
| `src/code_tasks/__init__.py` | 476 | `_isolated_command()` | `except (OSError, RuntimeError):` |
| `src/code_tasks/workspace.py` | 118 | `create()` | `except (ValueError, OSError):` |
| `src/config/__init__.py` | 403 | `load_or_create_config()` | `except (json.JSONDecodeError, ValueError, OSError):` |
| `src/config/resolvers/values.py` | 984 | `resolve_config_values()` | `except (AttributeError, TypeError, ValueError):` |
| `src/config/settings.py` | 64 | `positive_int()` | `except (TypeError, ValueError):` |
| `src/config/settings.py` | 72 | `positive_float()` | `except (TypeError, ValueError):` |
| `src/config/settings.py` | 82 | `configured_int()` | `except (AttributeError, TypeError, ValueError):` |
| `src/config/settings.py` | 92 | `configured_nonnegative_int()` | `except (AttributeError, TypeError, ValueError):` |
| `src/config/settings.py` | 128 | `configured_float()` | `except (AttributeError, TypeError, ValueError):` |
| `src/core/hooks.py` | 42 | `_normalize_one()` | `except (TypeError, ValueError):` |
| `src/core/hooks.py` | 123 | `_hook_timeout()` | `except (TypeError, ValueError):` |
| `src/core/hooks.py` | 134 | `_parse_decision()` | `except (json.JSONDecodeError, ValueError):` |
| `src/database/missions.py` | 108 | `_decode()` | `except (json.JSONDecodeError, TypeError, UnicodeDecodeError):` |
| `src/database/task_actions.py` | 183 | `_decode_resume_capsule()` | `except (json.JSONDecodeError, TypeError, UnicodeDecodeError):` |
| `src/database/tasks.py` | 76 | `_decode_episode_plan()` | `except (json.JSONDecodeError, TypeError, UnicodeDecodeError):` |
| `src/diagnostics/doctor.py` | 225 | `_read_proc_meminfo_total_gb()` | `except (OSError, ValueError, IndexError):` |
| `src/diagnostics/doctor.py` | 233 | `_read_proc_meminfo_total_gb()` | `except (OSError, ValueError, AttributeError):` |
| `src/diagnostics/doctor.py` | 568 | `doctor_dry_run()` | `except (configparser.Error, json.JSONDecodeError, ValueError, OSError):` |
| `src/diagnostics/doctor.py` | 641 | `doctor_interactive()` | `except (EOFError, KeyboardInterrupt):` |
| `src/platform_support.py` | 38 | `_read_text()` | `except (OSError, TypeError, ValueError):` |
| `src/platform_support.py` | 142 | `is_windows_mount_path()` | `except (TypeError, ValueError):` |
| `src/providers/native.py` | 60 | `_number()` | `except (TypeError, ValueError):` |
| `src/providers/native.py` | 203 | `props()` | `except (ValueError, TypeError):` |
| `src/providers/native.py` | 252 | `tokenize()` | `except (ValueError, TypeError):` |
| `src/providers/native.py` | 264 | `detokenize()` | `except (ValueError, TypeError):` |
| `src/providers/native.py` | 305 | `complete()` | `except (ValueError, TypeError):` |
| `src/providers/native.py` | 330 | `apply_template()` | `except (ValueError, TypeError):` |
| `src/providers/native.py` | 369 | `infill()` | `except (ValueError, TypeError):` |
| `src/providers/native.py` | 381 | `slots()` | `except (ValueError, TypeError):` |
| `src/providers/native.py` | 438 | `lora_adapters()` | `except (ValueError, TypeError):` |
| `src/providers/selection.py` | 36 | `load_last_provider()` | `except (OSError, UnicodeDecodeError, json.JSONDecodeError):` |
| `src/rag/indexing.py` | 609 | `initialize_knowledge_base()` | `except (OSError, KeyError, RuntimeError):` |
| `src/rag/indexing.py` | 616 | `initialize_knowledge_base()` | `except (OSError, RuntimeError, ValueError, zipfile.BadZipFile):` |
| `src/rag/rag_routes.py` | 63 | `choose_route()` | `except (IndexError, TypeError, ValueError):` |
| `src/rag/rag_runtime.py` | 40 | `finalize_rag_selection()` | `except (AttributeError, TypeError, ValueError):` |
| `src/rag/rag_startup.py` | 180 | `finalize_online_rag()` | `except (AttributeError, TypeError, ValueError):` |
| `src/rag/rerank.py` | 208 | `rerank()` | `except (httpx.HTTPError, ValueError, TypeError, OSError):` |
| `src/rag/rerank.py` | 233 | `local_cosine_rerank()` | `except (AttributeError, ValueError, RuntimeError, TypeError, OSError):` |
| `src/sandbox/linux.py` | 30 | `set_approved_extra_folders()` | `except (OSError, ValueError):` |
| `src/tools/ask_user.py` | 29 | `ask_user()` | `except (EOFError, KeyboardInterrupt):` |
| `src/tools/filesystem.py` | 308 | `_open_workspace_parent()` | `except (ValueError, OSError):` |
| `src/tools/filesystem.py` | 326 | `_open_workspace_file()` | `except (ValueError, OSError):` |
| `src/tools/filesystem.py` | 387 | `_snapshot_file_descriptor()` | `except (ValueError, OSError):` |
| `src/tools/filesystem.py` | 485 | `_write_workspace_replacement()` | `except (ValueError, OSError):` |
| `src/tools/filesystem.py` | 530 | `_write_workspace_replacement()` | `except (ValueError, OSError):` |
| `src/tools/filesystem.py` | 687 | `_rename_workspace_file_safely()` | `except (ValueError, OSError):` |
| `src/tools/filesystem.py` | 933 | `search_workspace_symbols()` | `except (_SearchLimitExceeded, UnicodeDecodeError):` |
| `src/tools/tool_timeouts.py` | 39 | `_coerce_timeout()` | `except (TypeError, ValueError):` |
| `src/tools/web.py` | 117 | `download_web_file()` | `except (ValueError, OSError):` |
| `src/ui/chat_screen.py` | 77 | `_is_real_tty()` | `except (AttributeError, ValueError):` |
| `src/ui/config_flow.py` | 52 | `terminal_config_capable()` | `except (AttributeError, OSError, ValueError):` |
| `src/ui/console.py` | 138 | `console_size()` | `except (OSError, ValueError):` |
| `src/ui/console.py` | 143 | `console_size()` | `except (TypeError, ValueError):` |
| `src/ui/context_view.py` | 41 | `budget_bar()` | `except (TypeError, ValueError):` |
| `src/ui/session_ui.py` | 236 | `set_context()` | `except (TypeError, ValueError):` |
| `src/ui/session_ui.py` | 240 | `set_context()` | `except (TypeError, ValueError):` |
| `src/ui/session_ui.py` | 258 | `ribbon_text()` | `except (TypeError, ValueError):` |
| `src/ui/session_ui.py` | 265 | `ribbon_text()` | `except (OSError, ValueError):` |
| `src/ui/spinner.py` | 134 | `_render()` | `except (TypeError, ValueError, ZeroDivisionError):` |
| `src/ui/spinner.py` | 177 | `start()` | `except (ValueError, OSError, RuntimeError):` |
| `src/ui/spinner.py` | 189 | `start()` | `except (AttributeError, TypeError, ValueError, OSError, RuntimeError):` |
| `src/ui/spinner.py` | 205 | `update()` | `except (ValueError, OSError, RuntimeError):` |
| `src/ui/spinner.py` | 215 | `update()` | `except (ValueError, OSError, RuntimeError):` |
| `src/ui/spinner.py` | 234 | `stop()` | `except (ValueError, OSError, RuntimeError):` |
| `src/ui/state.py` | 32 | `_context_use()` | `except (TypeError, ValueError):` |
| `src/ui/state.py` | 38 | `_context_use()` | `except (TypeError, ValueError):` |
| `src/ui/status_bar.py` | 57 | `_plain_mode()` | `except (OSError, ValueError):` |

## Per-file diff

### `src/agent/deferred_model.py`

```diff
--- a/src/agent/deferred_model.py
+++ b/src/agent/deferred_model.py
@@ -67,5 +67,5 @@
             llm_with_tools=resolved_llm_with_tools,
         )
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         # Test doubles or other selection-shaped objects may not be dataclasses.
         selection.llm = resolved_llm
```

### `src/agent/input_channel.py`

```diff
--- a/src/agent/input_channel.py
+++ b/src/agent/input_channel.py
@@ -76,5 +76,5 @@
         try:
             fd = sys.stdin.fileno()
-        except AttributeError, OSError, ValueError:
+        except (AttributeError, OSError, ValueError):
             return None
         return fd if isinstance(fd, int) and fd >= 0 else None
@@ -135,5 +135,5 @@
                         is_paused=self._paused.is_set,
                     )
-                except EOFError, OSError, ValueError:
+                except (EOFError, OSError, ValueError):
                     break
                 # read_live_line restores the terminal before it returns on a
@@ -155,5 +155,5 @@
             try:
                 line = self._read_line()
-            except EOFError, OSError, ValueError:
+            except (EOFError, OSError, ValueError):
                 break
             if line == "":
@@ -170,5 +170,5 @@
             try:
                 ready, _, _ = select.select([self._fd], [], [], 0.05)
-            except OSError, ValueError:
+            except (OSError, ValueError):
                 break
             if self._stop.is_set():
@@ -178,5 +178,5 @@
             try:
                 chunk = os.read(self._fd, 4096)
-            except OSError, ValueError:
+            except (OSError, ValueError):
                 break
             if not chunk:
```

### `src/agent/interactive.py`

```diff
--- a/src/agent/interactive.py
+++ b/src/agent/interactive.py
@@ -202,5 +202,5 @@
     try:
         rows = shutil.get_terminal_size((80, 24)).lines
-    except OSError, ValueError:
+    except (OSError, ValueError):
         return default
     # Leave a row for the "more?" prompt and a row for breathing room.
@@ -256,5 +256,5 @@
     try:
         answer = input(f"[{index}/{total}] Enter for more, q to stop: ")
-    except EOFError, KeyboardInterrupt, OSError:
+    except (EOFError, KeyboardInterrupt, OSError):
         print()
         return False
@@ -274,5 +274,5 @@
             try:
                 content = path.read_text(encoding="utf-8").strip()
-            except OSError, UnicodeError:
+            except (OSError, UnicodeError):
                 continue
             commands[f"/{path.stem}"] = content
@@ -352,5 +352,5 @@
                 try:
                     loop.add_signal_handler(_signal.SIGWINCH, resize_event.set)
-                except NotImplementedError, RuntimeError, ValueError:
+                except (NotImplementedError, RuntimeError, ValueError):
                     resized = None
                 if resized is not None:
```

### `src/agent/learning.py`

```diff
--- a/src/agent/learning.py
+++ b/src/agent/learning.py
@@ -612,5 +612,5 @@
                 source_task_id=task.get("task_id"),
             )
-        except ValueError, OSError, sqlite3.Error:
+        except (ValueError, OSError, sqlite3.Error):
             skill_path.unlink(missing_ok=True)
             raise
```

### `src/agent/memory_context.py`

```diff
--- a/src/agent/memory_context.py
+++ b/src/agent/memory_context.py
@@ -158,5 +158,5 @@
             ):
                 continue
-        except OSError, UnicodeDecodeError, ValueError:
+        except (OSError, UnicodeDecodeError, ValueError):
             RUN_LOGGER.warning(
                 "Skipping unavailable registered skill file id=%s",
@@ -311,5 +311,5 @@
     try:
         budget = int(budget_tokens)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return list(documents or [])
     if budget <= 0:
@@ -357,5 +357,5 @@
     try:
         budget = int(budget_tokens)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return RAG_CONTEXT_RESULTS
     if budget <= 0:
@@ -414,5 +414,5 @@
     try:
         budget = int(budget_tokens)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return _format_rag_context(kept), kept
     text = _format_rag_context(kept)
@@ -1138,5 +1138,5 @@
                     "[bold info]Indexing local knowledge base...[/bold info]"
                 )
-            except AttributeError, TypeError, ValueError:
+            except (AttributeError, TypeError, ValueError):
                 status_ctx = None
             if status_ctx is not None:
```

### `src/agent/permissions.py`

```diff
--- a/src/agent/permissions.py
+++ b/src/agent/permissions.py
@@ -212,5 +212,5 @@
                 if isinstance(loaded, dict):
                     existing = loaded
-            except json.JSONDecodeError, OSError, ValueError:
+            except (json.JSONDecodeError, OSError, ValueError):
                 existing = {}
         permissions = existing.setdefault("permissions", {})
```

### `src/agent/project_paths.py`

```diff
--- a/src/agent/project_paths.py
+++ b/src/agent/project_paths.py
@@ -41,5 +41,5 @@
                 resolved_parent = parent.resolve(strict=True)
                 resolved_candidate = candidate.resolve(strict=True)
-            except OSError, RuntimeError:
+            except (OSError, RuntimeError):
                 continue
             if (
```

### `src/agent/prompt_prefix.py`

```diff
--- a/src/agent/prompt_prefix.py
+++ b/src/agent/prompt_prefix.py
@@ -128,5 +128,5 @@
         if path.is_file():
             return path.read_text(encoding="utf-8").strip()
-    except OSError, ValueError:
+    except (OSError, ValueError):
         return ""
     return ""
```

### `src/agent/provider_selection.py`

```diff
--- a/src/agent/provider_selection.py
+++ b/src/agent/provider_selection.py
@@ -621,5 +621,5 @@
             try:
                 selected_model = available_models[int(_model_choice or "") - 1]
-            except TypeError, ValueError, IndexError:
+            except (TypeError, ValueError, IndexError):
                 selected_model = available_models[0]
         capabilities = _rt.inspect_openai_compatible_model_capabilities(
```

### `src/agent/providers/core.py`

```diff
--- a/src/agent/providers/core.py
+++ b/src/agent/providers/core.py
@@ -285,5 +285,5 @@
         try:
             status_code = int(status_code)
-        except TypeError, ValueError:
+        except (TypeError, ValueError):
             status_code = None
     if status_code is None:
```

### `src/agent/providers/provider_fallback.py`

```diff
--- a/src/agent/providers/provider_fallback.py
+++ b/src/agent/providers/provider_fallback.py
@@ -41,5 +41,5 @@
     try:
         runtimes = (discover or _discover_available_local_runtimes)()
-    except OSError, RuntimeError:
+    except (OSError, RuntimeError):
         return None
     excluded = str(exclude_name or "").strip().lower()
@@ -107,5 +107,5 @@
             )
         )
-    except EOFError, KeyboardInterrupt:
+    except (EOFError, KeyboardInterrupt):
         return None
     if str(answer).strip().lower() not in {"y", "yes"}:
```

### `src/agent/providers/provider_resume.py`

```diff
--- a/src/agent/providers/provider_resume.py
+++ b/src/agent/providers/provider_resume.py
@@ -190,5 +190,5 @@
             if str(getattr(runtime, "name", "")) != str(runtime_name)
         ]
-    except OSError, RuntimeError:
+    except (OSError, RuntimeError):
         reachable = []
     lines = [
```

### `src/agent/runtime.py`

```diff
--- a/src/agent/runtime.py
+++ b/src/agent/runtime.py
@@ -1383,5 +1383,5 @@
                     f"[bold info]Connecting to MCP server {server_name}...[/bold info]"
                 )
-            except AttributeError, TypeError, ValueError:
+            except (AttributeError, TypeError, ValueError):
                 status_ctx = None
             if status_ctx is not None:
```

### `src/agent/session/session_run_turns.py`

```diff
--- a/src/agent/session/session_run_turns.py
+++ b/src/agent/session/session_run_turns.py
@@ -192,5 +192,5 @@
             session_ui.print("[info]Maintenance[/info] cancelled; back to the chat.")
             return "done"
-        except KeyboardInterrupt, EOFError:
+        except (KeyboardInterrupt, EOFError):
             session_ui.print("[info]Maintenance[/info] cancelled; back to the chat.")
             return "done"
@@ -239,5 +239,5 @@
                     session_ui._footer.start()
                     session_ui._footer.update(session_ui._current_state())
-            except KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError:
+            except (KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError):
                 _rt._acknowledge_interrupt()
                 user_input = "exit"
@@ -475,5 +475,5 @@
                         initial_command=_maint_arg,
                     )
-                except KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError:
+                except (KeyboardInterrupt, EOFError, _rt.asyncio.CancelledError):
                     _rt._acknowledge_interrupt()
                     session_ui.print(
@@ -1147,5 +1147,5 @@
                                 "[bold info]Refreshing local knowledge index...[/bold info]"
                             )
-                        except AttributeError, TypeError, ValueError:
+                        except (AttributeError, TypeError, ValueError):
                             status_ctx = None
                         if status_ctx is not None:
@@ -1214,5 +1214,5 @@
                             "[bold info]Searching local knowledge...[/bold info]"
                         )
-                    except AttributeError, TypeError, ValueError:
+                    except (AttributeError, TypeError, ValueError):
                         status_ctx = None
                     if status_ctx is not None:
@@ -1886,5 +1886,5 @@
             ):
                 _pending_user_input = _mission_next
-        except KeyboardInterrupt, _rt.asyncio.CancelledError:
+        except (KeyboardInterrupt, _rt.asyncio.CancelledError):
             cleanup_code_task(finalize=False)
             _rt._acknowledge_interrupt()
```

### `src/agent/session/session_summary.py`

```diff
--- a/src/agent/session/session_summary.py
+++ b/src/agent/session/session_summary.py
@@ -45,10 +45,10 @@
 
         process_status = background_process_indicator()
-    except ImportError, OSError, RuntimeError, ValueError:  # pragma: no cover
+    except (ImportError, OSError, RuntimeError, ValueError):  # pragma: no cover
         process_status = ""
     if process_status.startswith("background_processes="):
         try:
             background_processes = int(process_status.split("=", 1)[1])
-        except TypeError, ValueError:
+        except (TypeError, ValueError):
             background_processes = 0
     else:
@@ -72,10 +72,10 @@
     try:
         used = int(context_tokens)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         used = 0
     maximum = context_maximum
     try:
         maximum = int(context_maximum)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         maximum = 0
     return used, maximum
@@ -213,5 +213,5 @@
         )
         return True
-    except KeyboardInterrupt, asyncio.CancelledError:
+    except (KeyboardInterrupt, asyncio.CancelledError):
         console_obj.print("[warning][Summary] Skipped; no summary was saved.[/warning]")
     except Exception as exc:  # noqa: BLE001 - summary mixes model/transport/SQLite failures
```

### `src/agent/status.py`

```diff
--- a/src/agent/status.py
+++ b/src/agent/status.py
@@ -54,5 +54,5 @@
             else:
                 background_processes = 0
-        except ImportError, OSError, RuntimeError, ValueError:
+        except (ImportError, OSError, RuntimeError, ValueError):
             background_processes = 0
     state = StatusState(
```

### `src/agent/streaming.py`

```diff
--- a/src/agent/streaming.py
+++ b/src/agent/streaming.py
@@ -504,5 +504,5 @@
             )
             raise
-        except ValueError, OSError:
+        except (ValueError, OSError):
             log_event(
                 RUN_LOGGER,
@@ -524,5 +524,5 @@
         if interrupted:
             return _interrupted_response()
-    except ValueError, OSError:
+    except (ValueError, OSError):
         log_event(
             RUN_LOGGER,
```

### `src/agent/task_commands.py`

```diff
--- a/src/agent/task_commands.py
+++ b/src/agent/task_commands.py
@@ -49,5 +49,5 @@
             (datetime.now(UTC) - created.astimezone(UTC)).total_seconds(),
         )
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return "age unavailable"
     if age_seconds < 3600:
@@ -735,5 +735,5 @@
                         owner_id=owner_id,
                     )
-                except ValueError, OSError:
+                except (ValueError, OSError):
                     memory.release_task_lease(task_id, owner_id)
                     raise
@@ -1022,5 +1022,5 @@
     try:
         scope = json.loads(task["approved_scope"])
-    except TypeError, json.JSONDecodeError:
+    except (TypeError, json.JSONDecodeError):
         return None
     if isinstance(scope, dict):
@@ -1052,5 +1052,5 @@
             ):
                 return None
-        except KeyError, OSError, RuntimeError, TypeError:
+        except (KeyError, OSError, RuntimeError, TypeError):
             return None
     if scope.get("network_access") is not _coding_allows_command_network(access_level):
```

### `src/agent/tool_display.py`

```diff
--- a/src/agent/tool_display.py
+++ b/src/agent/tool_display.py
@@ -170,5 +170,5 @@
             return None
         return path.resolve().as_uri()
-    except OSError, RuntimeError, ValueError:
+    except (OSError, RuntimeError, ValueError):
         return None
 
```

### `src/cli.py`

```diff
--- a/src/cli.py
+++ b/src/cli.py
@@ -272,5 +272,5 @@
         console.print(f"[error][Startup error] {exc}[/error]")
         exit_code = 1
-    except ValueError, OSError:
+    except (ValueError, OSError):
         log_event(
             RUN_LOGGER,
```

### `src/code_tasks/__init__.py`

```diff
--- a/src/code_tasks/__init__.py
+++ b/src/code_tasks/__init__.py
@@ -474,5 +474,5 @@
         try:
             is_active_interpreter = Path(argument).resolve() == interpreter_path
-        except OSError, RuntimeError:
+        except (OSError, RuntimeError):
             is_active_interpreter = False
         if is_active_interpreter and interpreter_in_base:
```

### `src/code_tasks/workspace.py`

```diff
--- a/src/code_tasks/workspace.py
+++ b/src/code_tasks/workspace.py
@@ -116,5 +116,5 @@
                 )
                 _remove_copied_symlinks(destination)
-            except ValueError, OSError:
+            except (ValueError, OSError):
                 shutil.rmtree(destination)
                 raise
```

### `src/config/__init__.py`

```diff
--- a/src/config/__init__.py
+++ b/src/config/__init__.py
@@ -401,5 +401,5 @@
                     )
                     return merged
-            except json.JSONDecodeError, ValueError, OSError:
+            except (json.JSONDecodeError, ValueError, OSError):
                 pass
         try:
```

### `src/config/resolvers/values.py`

```diff
--- a/src/config/resolvers/values.py
+++ b/src/config/resolvers/values.py
@@ -982,5 +982,5 @@
             config_section(config, "agent").get("context_compaction_threshold", 0.8)
         )
-    except AttributeError, TypeError, ValueError:
+    except (AttributeError, TypeError, ValueError):
         CONTEXT_COMPACTION_THRESHOLD = 0.8
     if not 0 <= CONTEXT_COMPACTION_THRESHOLD <= 1:
```

### `src/config/settings.py`

```diff
--- a/src/config/settings.py
+++ b/src/config/settings.py
@@ -62,5 +62,5 @@
         value = int(config.get(key, default))
         return value if value > 0 else default
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return default
 
@@ -70,5 +70,5 @@
         value = float(config.get(key, default))
         return value if value > 0 else default
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return default
 
@@ -80,5 +80,5 @@
         value = int(config_section(config, section).get(key, default))
         return value if value > 0 else default
-    except AttributeError, TypeError, ValueError:
+    except (AttributeError, TypeError, ValueError):
         return default
 
@@ -90,5 +90,5 @@
         value = int(config_section(config, section).get(key, default))
         return value if value >= 0 else default
-    except AttributeError, TypeError, ValueError:
+    except (AttributeError, TypeError, ValueError):
         return default
 
@@ -126,5 +126,5 @@
         value = float(config_section(config, section).get(key, default))
         return value if value > 0 else default
-    except AttributeError, TypeError, ValueError:
+    except (AttributeError, TypeError, ValueError):
         return default
 
```

### `src/core/hooks.py`

```diff
--- a/src/core/hooks.py
+++ b/src/core/hooks.py
@@ -40,5 +40,5 @@
     try:
         timeout = int(timeout) if timeout is not None else None
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         timeout = None
     return {
@@ -121,5 +121,5 @@
     try:
         value = int(timeout)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return default
     return value if value > 0 else default
@@ -132,5 +132,5 @@
     try:
         data = json.loads(text)
-    except json.JSONDecodeError, ValueError:
+    except (json.JSONDecodeError, ValueError):
         return False, ""
     if not isinstance(data, dict):
```

### `src/database/missions.py`

```diff
--- a/src/database/missions.py
+++ b/src/database/missions.py
@@ -106,5 +106,5 @@
         try:
             return json.loads(text)
-        except json.JSONDecodeError, TypeError, UnicodeDecodeError:
+        except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
             return default
 
```

### `src/database/task_actions.py`

```diff
--- a/src/database/task_actions.py
+++ b/src/database/task_actions.py
@@ -181,5 +181,5 @@
         try:
             capsule = json.loads(capsule_json)
-        except json.JSONDecodeError, TypeError, UnicodeDecodeError:
+        except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
             _LOGGER.warning("Skipping malformed task resume capsule id=%s", task_id)
             return None
```

### `src/database/tasks.py`

```diff
--- a/src/database/tasks.py
+++ b/src/database/tasks.py
@@ -74,5 +74,5 @@
         try:
             plan = json.loads(plan_json)
-        except json.JSONDecodeError, TypeError, UnicodeDecodeError:
+        except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
             _LOGGER.warning(
                 "Skipping malformed structured episode plan id=%s", episode_id
```

### `src/diagnostics/doctor.py`

```diff
--- a/src/diagnostics/doctor.py
+++ b/src/diagnostics/doctor.py
@@ -223,5 +223,5 @@
                     kilobytes = int(parts[1])
                     return round(kilobytes * 1024 / (1024**3), 2)
-    except OSError, ValueError, IndexError:
+    except (OSError, ValueError, IndexError):
         pass
     # POSIX fallback (macOS and other Unix-like systems)
@@ -231,5 +231,5 @@
         if pages > 0 and page_size > 0:
             return round(pages * page_size / (1024**3), 2)
-    except OSError, ValueError, AttributeError:
+    except (OSError, ValueError, AttributeError):
         pass
     # macOS sysctl fallback
@@ -566,5 +566,5 @@
 
         current_config = parse_config_text(current_text) if current_text.strip() else {}
-    except configparser.Error, json.JSONDecodeError, ValueError, OSError:
+    except (configparser.Error, json.JSONDecodeError, ValueError, OSError):
         current_config = {}
     if not isinstance(current_config, dict):
@@ -639,5 +639,5 @@
             .lower()
         )
-    except EOFError, KeyboardInterrupt:
+    except (EOFError, KeyboardInterrupt):
         answer = ""
     if answer not in {"y", "yes"}:
```

### `src/platform_support.py`

```diff
--- a/src/platform_support.py
+++ b/src/platform_support.py
@@ -36,5 +36,5 @@
     try:
         return Path(str(path)).read_text(encoding="utf-8", errors="replace")
-    except OSError, TypeError, ValueError:
+    except (OSError, TypeError, ValueError):
         return ""
 
@@ -140,5 +140,5 @@
     try:
         parts = Path(str(path)).parts
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return False
     return (
```

### `src/providers/native.py`

```diff
--- a/src/providers/native.py
+++ b/src/providers/native.py
@@ -58,5 +58,5 @@
     try:
         number = float(value)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return None
     return number if math.isfinite(number) else None
@@ -201,5 +201,5 @@
         try:
             body = response.json()
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
         if not isinstance(body, dict):
@@ -250,5 +250,5 @@
         try:
             return self._token_list(response.json())
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
 
@@ -262,5 +262,5 @@
         try:
             body = response.json()
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
         if isinstance(body, dict) and isinstance(body.get("content"), str):
@@ -303,5 +303,5 @@
         try:
             body = response.json()
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
         if isinstance(body, dict) and isinstance(body.get("content"), str):
@@ -328,5 +328,5 @@
         try:
             body = response.json()
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
         if isinstance(body, dict) and isinstance(body.get("prompt"), str):
@@ -367,5 +367,5 @@
         try:
             body = response.json()
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
         if isinstance(body, dict) and isinstance(body.get("content"), str):
@@ -379,5 +379,5 @@
         try:
             body = response.json()
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
         if isinstance(body, list):
@@ -436,5 +436,5 @@
         try:
             return self._adapters(response.json())
-        except ValueError, TypeError:
+        except (ValueError, TypeError):
             return None
 
```

### `src/providers/selection.py`

```diff
--- a/src/providers/selection.py
+++ b/src/providers/selection.py
@@ -34,5 +34,5 @@
     try:
         raw = json.loads(path.read_text(encoding="utf-8"))
-    except OSError, UnicodeDecodeError, json.JSONDecodeError:
+    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
         return None
     return raw if isinstance(raw, dict) else None
```

### `src/rag/indexing.py`

```diff
--- a/src/rag/indexing.py
+++ b/src/rag/indexing.py
@@ -607,5 +607,5 @@
                                         "utf-8", errors="ignore"
                                     )
-                                except OSError, KeyError, RuntimeError:
+                                except (OSError, KeyError, RuntimeError):
                                     continue
                                 text = _re.sub(r"<[^>]+>", " ", data)
@@ -614,5 +614,5 @@
                                     texts.append(text)
                     pages = [("\n".join(texts), None)] if texts else []
-                except OSError, RuntimeError, ValueError, zipfile.BadZipFile:
+                except (OSError, RuntimeError, ValueError, zipfile.BadZipFile):
                     pages = []
             else:
```

### `src/rag/rag_routes.py`

```diff
--- a/src/rag/rag_routes.py
+++ b/src/rag/rag_routes.py
@@ -61,5 +61,5 @@
     try:
         return routes[int(answer) - 1]
-    except IndexError, TypeError, ValueError:
+    except (IndexError, TypeError, ValueError):
         return routes[default]
 
```

### `src/rag/rag_runtime.py`

```diff
--- a/src/rag/rag_runtime.py
+++ b/src/rag/rag_runtime.py
@@ -38,5 +38,5 @@
                         "[bold info]Finishing RAG index...[/bold info]"
                     )
-                except AttributeError, TypeError, ValueError:
+                except (AttributeError, TypeError, ValueError):
                     status_ctx = None
                 if status_ctx is not None:
```

### `src/rag/rag_startup.py`

```diff
--- a/src/rag/rag_startup.py
+++ b/src/rag/rag_startup.py
@@ -178,5 +178,5 @@
         try:
             status_ctx = console.status("[bold info]Finishing RAG index...[/bold info]")
-        except AttributeError, TypeError, ValueError:
+        except (AttributeError, TypeError, ValueError):
             status_ctx = None
         if status_ctx is not None:
```

### `src/rag/rerank.py`

```diff
--- a/src/rag/rerank.py
+++ b/src/rag/rerank.py
@@ -206,5 +206,5 @@
             self.breaker.record_success()
             return [candidates[index] for index in order]
-        except httpx.HTTPError, ValueError, TypeError, OSError:
+        except (httpx.HTTPError, ValueError, TypeError, OSError):
             self.breaker.record_failure()
             return None
@@ -231,5 +231,5 @@
             [_document_text(document) for document in documents]
         )
-    except AttributeError, ValueError, RuntimeError, TypeError, OSError:
+    except (AttributeError, ValueError, RuntimeError, TypeError, OSError):
         return list(documents)
     if not query_vec or not doc_vecs or len(doc_vecs) != len(documents):
```

### `src/sandbox/linux.py`

```diff
--- a/src/sandbox/linux.py
+++ b/src/sandbox/linux.py
@@ -28,5 +28,5 @@
             try:
                 resolved.append(pathlib.Path(path).expanduser().resolve())
-            except OSError, ValueError:
+            except (OSError, ValueError):
                 continue
         cls.approved_extra_folders = resolved
```

### `src/tools/ask_user.py`

```diff
--- a/src/tools/ask_user.py
+++ b/src/tools/ask_user.py
@@ -27,5 +27,5 @@
     try:
         answer = console.input("Answer: ").strip()
-    except EOFError, KeyboardInterrupt:
+    except (EOFError, KeyboardInterrupt):
         return "The user did not answer the question."
     if not answer:
```

### `src/tools/filesystem.py`

```diff
--- a/src/tools/filesystem.py
+++ b/src/tools/filesystem.py
@@ -306,5 +306,5 @@
             parent_fd = child_fd
         return parent_fd, relative.name
-    except ValueError, OSError:
+    except (ValueError, OSError):
         os.close(parent_fd)
         raise
@@ -324,5 +324,5 @@
             raise ValueError("Only regular workspace files can be modified.")
         return parent_fd, name, file_fd, file_stat
-    except ValueError, OSError:
+    except (ValueError, OSError):
         os.close(parent_fd)
         raise
@@ -385,5 +385,5 @@
                 ):
                     raise OSError("Workspace file changed while creating its snapshot.")
-            except ValueError, OSError:
+            except (ValueError, OSError):
                 os.close(backup_fd)
                 backup_fd_closed = True
@@ -483,5 +483,5 @@
             view = view[written:]
         os.fsync(temporary_fd)
-    except ValueError, OSError:
+    except (ValueError, OSError):
         os.close(temporary_fd)
         os.unlink(temporary_name, dir_fd=parent_fd)
@@ -528,5 +528,5 @@
                 dst_dir_fd=parent_fd,
             )
-    except ValueError, OSError:
+    except (ValueError, OSError):
         with contextlib.suppress(FileNotFoundError):
             os.unlink(temporary_name, dir_fd=parent_fd)
@@ -685,5 +685,5 @@
                 raise OSError("Source file changed during the rename.")
             os.unlink(source_name, dir_fd=source_parent_fd)
-        except ValueError, OSError:
+        except (ValueError, OSError):
             os.unlink(destination_name, dir_fd=destination_parent_fd)
             raise
@@ -931,5 +931,5 @@
                     if len(matches) >= limit:
                         break
-            except _SearchLimitExceeded, UnicodeDecodeError:
+            except (_SearchLimitExceeded, UnicodeDecodeError):
                 continue
             if len(matches) >= limit:
```

### `src/tools/tool_timeouts.py`

```diff
--- a/src/tools/tool_timeouts.py
+++ b/src/tools/tool_timeouts.py
@@ -37,5 +37,5 @@
     try:
         number = float(value)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return default
     if number <= 0:
```

### `src/tools/web.py`

```diff
--- a/src/tools/web.py
+++ b/src/tools/web.py
@@ -115,5 +115,5 @@
                 output.write(body)
             os.replace(temporary_path, target)
-        except ValueError, OSError:
+        except (ValueError, OSError):
             if temporary_path:
                 with contextlib.suppress(FileNotFoundError):
```

### `src/ui/chat_screen.py`

```diff
--- a/src/ui/chat_screen.py
+++ b/src/ui/chat_screen.py
@@ -75,5 +75,5 @@
         out_stream = sys.__stdout__ if sys.__stdout__ is not None else sys.stdout
         return bool(in_stream.isatty() and out_stream.isatty())
-    except AttributeError, ValueError:
+    except (AttributeError, ValueError):
         return False
 
```

### `src/ui/config_flow.py`

```diff
--- a/src/ui/config_flow.py
+++ b/src/ui/config_flow.py
@@ -50,5 +50,5 @@
             and getattr(console, "is_terminal", False)
         )
-    except AttributeError, OSError, ValueError:
+    except (AttributeError, OSError, ValueError):
         return False
 
```

### `src/ui/console.py`

```diff
--- a/src/ui/console.py
+++ b/src/ui/console.py
@@ -136,10 +136,10 @@
             width = getattr(terminal, "columns", None)
             height = getattr(terminal, "lines", None)
-        except OSError, ValueError:
+        except (OSError, ValueError):
             width = None
             height = None
     try:
         return int(width or 80), int(height or 25)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         return 80, 25
 
```

### `src/ui/context_view.py`

```diff
--- a/src/ui/context_view.py
+++ b/src/ui/context_view.py
@@ -39,5 +39,5 @@
         used_value = int(used or 0)
         budget_value = int(budget or 0)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         used_value = budget_value = 0
     total = max(budget_value, 1)
```

### `src/ui/session_ui.py`

```diff
--- a/src/ui/session_ui.py
+++ b/src/ui/session_ui.py
@@ -234,9 +234,9 @@
         try:
             self._context_used = int(used)
-        except TypeError, ValueError:
+        except (TypeError, ValueError):
             self._context_used = 0
         try:
             self._context_max = int(maximum)
-        except TypeError, ValueError:
+        except (TypeError, ValueError):
             self._context_max = 0
         self._footer.update(self._current_state())
@@ -256,5 +256,5 @@
             try:
                 width = int(getattr(self.console, "width", 0) or 0)
-            except TypeError, ValueError:
+            except (TypeError, ValueError):
                 width = 0
         if not width:
@@ -263,5 +263,5 @@
 
                 width = shutil.get_terminal_size().columns
-            except OSError, ValueError:
+            except (OSError, ValueError):
                 width = 80
         return status_ribbon(self._current_state(), width=width, accessible=accessible)
```

### `src/ui/spinner.py`

```diff
--- a/src/ui/spinner.py
+++ b/src/ui/spinner.py
@@ -132,5 +132,5 @@
             try:
                 percent = round((int(tokens) / int(maximum)) * 100)
-            except TypeError, ValueError, ZeroDivisionError:
+            except (TypeError, ValueError, ZeroDivisionError):
                 percent = 0
             text += f" ({percent}%)"
@@ -175,5 +175,5 @@
             try:
                 footer.set_busy(self._render(), self.phase)
-            except ValueError, OSError, RuntimeError:
+            except (ValueError, OSError, RuntimeError):
                 self._footer = None
                 self._used_footer = False
@@ -187,5 +187,5 @@
             )
             status.start()
-        except AttributeError, TypeError, ValueError, OSError, RuntimeError:
+        except (AttributeError, TypeError, ValueError, OSError, RuntimeError):
             self._status = None
             return self
@@ -203,5 +203,5 @@
             try:
                 self._footer.set_busy(self._render(), self.phase)
-            except ValueError, OSError, RuntimeError:
+            except (ValueError, OSError, RuntimeError):
                 self._footer = None
                 self._used_footer = False
@@ -213,5 +213,5 @@
         try:
             self._status.update(self._render(), spinner=spinner, spinner_style=style)
-        except ValueError, OSError, RuntimeError:
+        except (ValueError, OSError, RuntimeError):
             self._status = None
 
@@ -232,5 +232,5 @@
         try:
             status.stop()
-        except ValueError, OSError, RuntimeError:
+        except (ValueError, OSError, RuntimeError):
             return
 
```

### `src/ui/state.py`

```diff
--- a/src/ui/state.py
+++ b/src/ui/state.py
@@ -30,5 +30,5 @@
     try:
         limit = int(maximum)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         limit = 0
     if limit <= 0:
@@ -36,5 +36,5 @@
     try:
         used = int(tokens)
-    except TypeError, ValueError:
+    except (TypeError, ValueError):
         used = 0
     used = max(0, min(used, limit))
```

### `src/ui/status_bar.py`

```diff
--- a/src/ui/status_bar.py
+++ b/src/ui/status_bar.py
@@ -55,5 +55,5 @@
     try:
         return not os.isatty(1)
-    except OSError, ValueError:
+    except (OSError, ValueError):
         return True
 
```
