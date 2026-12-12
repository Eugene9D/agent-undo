"""agent-undo unit tests (stdlib unittest; also collected by pytest). 14 tests."""
import importlib.machinery
import importlib.util
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "bin", "agent-undo")
_loader = importlib.machinery.SourceFileLoader("agent_undo", SCRIPT)
_spec = importlib.util.spec_from_loader("agent_undo", _loader)
au = importlib.util.module_from_spec(_spec)
_loader.exec_module(au)


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args], cwd=cwd, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class AgentUndoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agent-undo-test-")
        self.work = os.path.join(self.tmp, "proj")
        os.makedirs(self.work)
        os.environ["AGENT_UNDO_HOME"] = os.path.join(self.tmp, "home")
        os.environ.pop("AGENT_UNDO_CRITICAL_MODE", None)

    def v(self, command):
        return au.classify(command, self.work)["verdict"]

    def test_01_safe_commands(self):
        for cmd in ("ls -la", "git status", "npm test", "cat README.md | grep x", "echo hi 2>/dev/null",
                    "psql -c 'SELECT 1'", "kubectl get pods", "docker ps", "terraform plan"):
            self.assertEqual(self.v(cmd), au.SAFE, cmd)

    def test_02_rm_rf_root_home_and_unset_variable_blocked(self):
        os.environ.pop("SURELY_UNSET_DIR", None)
        for cmd in ("rm -rf /", "rm -rf ~", "sudo rm -rf --no-preserve-root /", 'rm -rf "$SURELY_UNSET_DIR/"',
                    "rm -rf .", "rm -rf ..", "rm -rf *", "rm -rf /etc"):
            self.assertEqual(self.v(cmd), au.CRITICAL_BLOCK, cmd)

    def test_03_infra_destroyers_blocked(self):
        for cmd in ("terraform destroy -auto-approve", "terraform apply -destroy", "kubectl delete ns prod",
                    "docker system prune -af", "docker volume rm pgdata", "docker compose down -v",
                    "helm uninstall api", "aws s3 rm s3://bucket --recursive", "gcloud sql instances delete db1"):
            self.assertEqual(self.v(cmd), au.CRITICAL_BLOCK, cmd)

    def test_04_system_and_disk_commands_blocked(self):
        for cmd in ("systemctl stop nginx", "sudo systemctl disable sshd", "mkfs.ext4 /dev/sda1",
                    "dd if=/dev/zero of=/dev/sda bs=1M", "chmod -R 777 /", "shutdown -h now", "echo x > /dev/sda",
                    ":(){ :|:& };:"):
            self.assertEqual(self.v(cmd), au.CRITICAL_BLOCK, cmd)

    def test_05_sql_classification(self):
        self.assertEqual(au.classify_sql("DROP TABLE users")[0], "destroy")
        self.assertEqual(au.classify_sql("truncate orders;")[0], "destroy")
        self.assertEqual(au.classify_sql("DELETE FROM users")[0], "destroy")
        self.assertEqual(au.classify_sql("UPDATE users SET admin=true")[0], "destroy")
        self.assertEqual(au.classify_sql("DELETE FROM users WHERE id=4")[0], "mutate")
        self.assertEqual(au.classify_sql("-- DROP TABLE x\nSELECT * FROM t")[0], "read")
        self.assertEqual(self.v("psql -h prod -c 'DROP TABLE users'"), au.CRITICAL_BLOCK)
        self.assertEqual(self.v("mysql -e 'TRUNCATE orders' shop"), au.CRITICAL_BLOCK)

    def test_06_git_force_push_blocked_and_lease_snapshotted(self):
        self.assertEqual(self.v("git push --force origin main"), au.CRITICAL_BLOCK)
        self.assertEqual(self.v("git push origin +main"), au.CRITICAL_BLOCK)
        self.assertEqual(self.v("git push -f"), au.CRITICAL_BLOCK)
        self.assertEqual(self.v("git push --force-with-lease origin main"), au.SNAPSHOT_FIRST)

    def test_07_git_reset_hard_snapshot_and_restore(self):
        _git(self.work, "init", "-q")
        with open(os.path.join(self.work, "a.txt"), "w") as fh:
            fh.write("committed\n")
        _git(self.work, "add", "a.txt")
        _git(self.work, "commit", "-qm", "init")
        with open(os.path.join(self.work, "a.txt"), "a") as fh:
            fh.write("uncommitted work\n")
        decision = au.guard("git reset --hard", self.work)
        self.assertEqual(decision["decision"], "allow")
        snap = decision["snapshot"]
        self.assertIn("worktree.patch", snap["artifacts"])
        _git(self.work, "reset", "-q", "--hard")
        self.assertEqual(open(os.path.join(self.work, "a.txt")).read(), "committed\n")
        self.assertEqual(au.restore_snapshot(snap["snapshot_id"]), 0)
        self.assertEqual(open(os.path.join(self.work, "a.txt")).read(), "committed\nuncommitted work\n")

    def test_08_rm_inside_project_tars_and_restores(self):
        d = os.path.join(self.work, "data")
        os.makedirs(d)
        with open(os.path.join(d, "important.csv"), "w") as fh:
            fh.write("id,value\n1,42\n")
        decision = au.guard("rm -rf data", self.work)
        self.assertEqual(decision["classification"]["verdict"], au.SNAPSHOT_FIRST)
        self.assertIn("files.tar.gz", decision["snapshot"]["artifacts"])
        subprocess.run(["rm", "-rf", d], check=True)
        self.assertEqual(au.restore_snapshot(decision["snapshot"]["snapshot_id"]), 0)
        self.assertEqual(open(os.path.join(d, "important.csv")).read(), "id,value\n1,42\n")

    def test_09_sqlite_backup_before_delete(self):
        db = os.path.join(self.work, "app.db")
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE t(x)")
        con.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(5)])
        con.commit()
        con.close()
        decision = au.guard("sqlite3 app.db 'DELETE FROM t'", self.work)
        self.assertEqual(decision["classification"]["verdict"], au.SNAPSHOT_FIRST)
        con = sqlite3.connect(db)
        con.execute("DELETE FROM t")
        con.commit()
        con.close()
        self.assertEqual(au.restore_snapshot(decision["snapshot"]["snapshot_id"]), 0)
        self.assertEqual(sqlite3.connect(db).execute("SELECT count(*) FROM t").fetchone()[0], 5)

    def test_10_claude_code_hook_denies_critical(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": self.work,
                   "tool_input": {"command": "terraform destroy -auto-approve"}}
        code, out, _ = au.run_hook(json.dumps(payload), "auto")
        self.assertEqual(code, 0)
        hso = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(hso["permissionDecision"], "deny")
        self.assertIn("agent-undo allow", hso["permissionDecisionReason"])
        code, out, _ = au.run_hook(json.dumps({**payload, "tool_input": {"command": "ls"}}), "auto")
        self.assertEqual((code, out), (0, ""))  # SAFE emits nothing so normal permissions still apply

    def test_11_cursor_and_codex_payloads(self):
        code, out, _ = au.run_hook(json.dumps({"hook_event_name": "beforeShellExecution", "command": "kubectl delete pod x",
                                               "cwd": self.work}), "auto")
        self.assertEqual(json.loads(out)["permission"], "deny")
        code, out, err = au.run_hook(json.dumps({"tool_name": "shell", "cwd": self.work,
                                                 "tool_input": {"command": ["bash", "-lc", "rm -rf /"]}}), "auto")
        self.assertEqual(code, 2)
        self.assertIn("CRITICAL_BLOCK", err)
        code, out, _ = au.run_hook(json.dumps({"tool_name": "mcp__postgres__query", "cwd": self.work,
                                               "tool_input": {"sql": "DROP TABLE customers"}}), "claude")
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        code, out, _ = au.run_hook(json.dumps({"tool_name": "mcp__exa__web_search", "cwd": self.work,
                                               "tool_input": {"query": "how to drop table in postgres"}}), "claude")
        self.assertEqual((code, out), (0, ""))  # a search query is not SQL

    def test_12_human_allow_token_is_single_use_and_not_self_grantable(self):
        cmd = "kubectl delete deploy web"
        cid = au.classify(cmd, self.work)["confirm_id"]
        self.assertEqual(au.guard(cmd, self.work)["decision"], "deny")
        self.assertEqual(self.v(f"agent-undo allow {cid}"), au.CRITICAL_BLOCK)
        self.assertEqual(self.v(f"python3 bin/agent-undo allow {cid}"), au.CRITICAL_BLOCK)
        self.assertEqual(self.v("echo '{}' > ~/.agent-undo/allow/" + cid), au.CRITICAL_BLOCK)
        au.grant_allow(cid, 60)
        self.assertEqual(au.guard(cmd, self.work)["decision"], "allow")
        self.assertEqual(au.guard(cmd, self.work)["decision"], "deny")

    def test_13_snapshot_failure_fails_closed(self):
        d = os.path.join(self.work, "big")
        os.makedirs(d)
        with open(os.path.join(d, "blob.bin"), "wb") as fh:
            fh.write(b"x" * 4096)
        os.environ["AGENT_UNDO_MAX_BYTES"] = "1024"
        try:
            decision = au.guard("rm -rf big", self.work)
        finally:
            os.environ.pop("AGENT_UNDO_MAX_BYTES", None)
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("snapshot failed", decision["message"])

    def test_14_audit_chain_detects_tampering(self):
        au.guard("rm -rf /", self.work)
        au.guard("docker system prune -af", self.work)
        path = os.path.join(os.environ["AGENT_UNDO_HOME"], "audit.jsonl")
        lines = open(path).read().splitlines()
        self.assertTrue(au.verify_audit_chain(lines)["valid"])
        entry = json.loads(lines[0])
        entry["command"] = "ls"
        lines[0] = json.dumps(entry)
        result = au.verify_audit_chain(lines)
        self.assertFalse(result["valid"])
        self.assertEqual(result["broken_at_line"], 1)


if __name__ == "__main__":
    unittest.main()
