# agent-undo

**A blast-radius guard for coding agents.** One zero-dependency `PreToolUse` hook for Claude Code, Cursor, OpenAI Codex CLI and Antigravity. Before your agent runs a command, it lands in one of three buckets:

| Verdict | What happens | Examples |
|---|---|---|
| `SAFE` | Runs normally, no output | `ls`, `git status`, `npm test`, `rm -rf node_modules` |
| `SNAPSHOT_FIRST` | A pre-execution snapshot is captured and a verified one-command `restore.sh` is emitted **before** the command runs. If the snapshot fails, the command is blocked (fail closed). Rollback is manual: `agent-undo restore ID --yes`. | `git reset --hard`, `git clean -fdx`, `rm -r src/old`, `sqlite3 app.db "DELETE FROM t"`, `sed -i`, `> config.yml`, `kubectl apply`, `terraform apply`, `crontab -r` |
| `CRITICAL_BLOCK` | Hard block. The agent is told not to retry. A human can allow exactly that command once. | `rm -rf /`, `rm -rf "$UNSET/"`, `rm -rf ~`, `systemctl stop`, `docker system prune`, `DROP TABLE`, `TRUNCATE`, `terraform destroy`, `kubectl delete`, `git push --force`, `mkfs`, `dd of=/dev/sda`, `chmod -R 777 /`, `curl ... \| sh` |

## Quick Install (30 seconds)

```sh
# Claude Code (official plugin loader)
/plugin marketplace add Eugene9D/agent-undo
/plugin install agent-undo

# Cursor / Codex CLI / any host (verified GitHub tarball or git tag)
curl -fsSLO https://shield.entitywitness.com/install.sh && less install.sh && sh install.sh --merge-hooks
npm install -g github:Eugene9D/agent-undo
```

Built after the server-wipe reports in `openai/codex#59060`: an agent ran a destructive command it believed was routine. agent-undo makes that class of mistake either reversible or impossible without a human.

## Install

```sh
# Claude Code (plugin)
/plugin marketplace add Eugene9D/agent-undo
/plugin install agent-undo

# Any host: npm (Node shim around the Python engine)
npm install -g github:Eugene9D/agent-undo

# Any host: from source, read it first
curl -fsSLO https://shield.entitywitness.com/install.sh && less install.sh && sh install.sh
```

Requirements: Python 3.8+ (standard library only). Nothing else.

### Host wiring

| Host | Mechanism | File |
|---|---|---|
| Claude Code | `hooks.PreToolUse`, matcher `Bash\|mcp__.*`, JSON `permissionDecision` | `hooks/hooks.json` (auto-loaded by the plugin) |
| Cursor | `beforeShellExecution` / `beforeMCPExecution` hooks, `{"permission": ...}` | `cursor/hooks.json` -> `.cursor/hooks.json` |
| OpenAI Codex CLI | `PreToolUse` hook (Claude-compatible JSON plus exit code 2 on deny) | `codex/hooks.json` -> `~/.codex/hooks.json` |
| Antigravity | Workspace rule + `agent-undo exec --` wrapper + terminal deny list | `antigravity/agent-undo.md` -> `.agent/rules/` |
| Anything else / CI | `agent-undo exec -- <command>` | |

Wire a host without losing your existing hooks: `agent-undo merge-hooks --host cursor` (or `codex`, `claude`; `--target PATH`
for a project file, `--dry-run` to preview). It appends the agent-undo entry, keeps every existing hook, writes a timestamped
backup first, and is a no-op when agent-undo is already wired. `sh install.sh --merge-hooks` does this for each host whose
config directory exists.

Database MCP tools (any tool whose input has `sql`, `query` or `statement`) are classified too: `DROP`, `TRUNCATE`, `DELETE` / `UPDATE` without `WHERE` are blocked.

## What a snapshot contains

Stored in `~/.agent-undo/snapshots/<id>/` (override with `AGENT_UNDO_HOME`), with SHA-256 of every artifact in `manifest.json`:

* **git worktree patch**: `git diff --binary HEAD`, HEAD pinned at `refs/agent-undo/<id>` so a reset can never orphan commits; untracked files tarred for `git clean`.
* **touched-file tar**: exact files and directories a command deletes or overwrites (`rm`, `mv`/`cp` onto an existing file, `>` truncation, `sed -i`, `dd of=`, `find -delete` after a read-only `-print0` dry run of the same expression).
* **local SQLite backup**: online backup API copy of the database before `DELETE` / `UPDATE` / `DROP`.
* **read-only state exports**: `kubectl get -o yaml` of the objects being changed, `terraform state pull`, `helm history`, `docker inspect`, `crontab -l`, `git ls-remote` before a lease push.
* **`restore.sh`**: a plain POSIX script that puts it all back. Run `agent-undo restore <id>` (dry run) then `agent-undo restore <id> --yes`. Artifacts are hash-verified before restore.

Snapshots above 256 MB (`AGENT_UNDO_MAX_BYTES`) fail closed. The newest 50 are kept (`AGENT_UNDO_KEEP`).

## The human override

When a command is blocked the agent sees a 12-character confirm id. If you agree with the command, run in **your own** terminal:

```sh
agent-undo allow 432643bf3e4e        # allows that exact command in that exact directory, once, for 10 minutes
```

The agent cannot do this for itself: `agent-undo allow`, edits to `~/.agent-undo`, and `AGENT_UNDO_*=` assignments are themselves `CRITICAL_BLOCK`, and `allow` refuses to run without an interactive TTY. Set `AGENT_UNDO_CRITICAL_MODE=ask` on Claude Code to get a native permission prompt instead of a deny.

## Audit timeline

Every snapshot, block, override and restore is appended to `~/.agent-undo/audit.jsonl` as a SHA-256 hash chain. `agent-undo audit --verify` detects any edited or deleted line. AgentUndo Pro signs the timeline with Ed25519 for incident reports.

## CLI

```
agent-undo classify [--json] -- "terraform destroy"      exit 0 SAFE, 10 SNAPSHOT_FIRST, 20 CRITICAL_BLOCK
agent-undo exec -- git clean -fdx                         guard, snapshot, run
agent-undo snapshot -- "rm -r data/"                      snapshot only
agent-undo list | show ID | restore ID [--yes]
agent-undo allow CONFIRM_ID [--ttl 600]
agent-undo audit [--verify] [--json]
agent-undo selftest | version
```

Environment: `AGENT_UNDO_HOME`, `AGENT_UNDO_MAX_BYTES`, `AGENT_UNDO_KEEP`, `AGENT_UNDO_CRITICAL_MODE=deny|ask`, `AGENT_UNDO_FAIL_OPEN=1` (default is fail closed), `AGENT_UNDO_LOG_SAFE=1`.

## Threat model, honestly

agent-undo stops the common accident: a well-meaning agent running a command whose blast radius it misjudged. It is deterministic pattern and path analysis, not a sandbox. A deliberately adversarial process can obfuscate commands (for example by writing a script and running it). Pair it with OS-level sandboxing and least-privilege credentials for untrusted code. Remote state (SSH hosts, remote Postgres, cloud APIs) cannot be snapshotted from your laptop, so destructive remote commands are blocked rather than snapshotted; AgentUndo Pro generates pre-flight snapshot packs for SSH, Docker and Postgres.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

## License

MIT, Play Rockets LLC. Companion scanner for skills and MCP servers: [SkillScan](https://shield.entitywitness.com/).
