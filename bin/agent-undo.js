#!/usr/bin/env node
// agent-undo Node entry point: runs the zero-dependency Python engine that ships next to this file.
"use strict";
const { spawnSync } = require("child_process");
const path = require("path");
const args = process.argv.slice(2);
const candidates = process.env.AGENT_UNDO_PYTHON ? [process.env.AGENT_UNDO_PYTHON] : ["python3", "python"];
for (const py of candidates) {
  const r = spawnSync(py, [path.join(__dirname, "agent-undo"), ...args], { stdio: "inherit" });
  if (r.error && r.error.code === "ENOENT") continue;
  if (r.error) { console.error("agent-undo: " + r.error.message); process.exit(args[0] === "hook" ? 2 : 1); }
  process.exit(r.status === null ? 1 : r.status);
}
console.error("agent-undo: Python 3.8+ is required (set AGENT_UNDO_PYTHON). Failing closed.");
process.exit(args[0] === "hook" ? 2 : 1);
