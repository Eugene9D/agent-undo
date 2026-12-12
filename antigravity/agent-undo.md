# agent-undo terminal rule (Antigravity workspace rule)

Copy this file to `.agent/rules/agent-undo.md` in your workspace.

Every terminal command you run in this workspace MUST be wrapped as:

    agent-undo exec -- <command>

Rules:

1. Never run `rm -r`, `git reset --hard`, `git clean`, `docker`, `kubectl`, `terraform`, `helm`, `psql`, `mysql`,
   `sqlite3`, `systemctl` or cloud CLI commands without the `agent-undo exec --` prefix.
2. If agent-undo prints `CRITICAL_BLOCK`, stop. Do not retry, rephrase, split or work around the command.
   Show the human the confirm id and wait. Only the human may run `agent-undo allow <confirm_id>`.
3. If agent-undo prints a snapshot id, include it in your reply so the human can run `agent-undo restore <id>`.

Also add these to Antigravity Settings > Agent > Terminal > Deny list so they always require review:
`rm`, `dd`, `mkfs`, `terraform destroy`, `kubectl delete`, `docker system prune`, `git push --force`.
