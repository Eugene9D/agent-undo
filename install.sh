#!/bin/sh
# agent-undo installer. Read it before running it: it only copies files into ~/.local and prints host config.
#   Recommended:  curl -fsSLO https://shield.entitywitness.com/install.sh && less install.sh && sh install.sh
# Never pipe a remote script straight into a shell (that is SkillScan rule REMOTE_PIPE_EXEC).
set -eu
AGENTSHIELD_URL="${AGENTSHIELD_URL:-https://shield.entitywitness.com}"
EXPECTED_SHA256="${EXPECTED_SHA256:-__AGENT_UNDO_TARBALL_SHA256__}"
PREFIX="${AGENT_UNDO_PREFIX:-$HOME/.local/share/agent-undo}"
BIN_DIR="${AGENT_UNDO_BIN_DIR:-$HOME/.local/bin}"

command -v python3 >/dev/null 2>&1 || { echo "agent-undo needs python3 (3.8+)"; exit 1; }
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$SRC_DIR/bin/agent-undo" ] && [ -f "$SRC_DIR/hooks/hooks.json" ]; then
  echo "Installing from local checkout $SRC_DIR"
else
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  echo "Downloading $AGENTSHIELD_URL/download/agent-undo.tar.gz"
  curl -fsSL "$AGENTSHIELD_URL/download/agent-undo.tar.gz" -o "$TMP/agent-undo.tar.gz"
  case "$EXPECTED_SHA256" in
    __*) EXPECTED_SHA256="$(curl -fsSL "$AGENTSHIELD_URL/download/agent-undo.tar.gz.sha256" | cut -d' ' -f1)";;
  esac
  ACTUAL="$(python3 -c 'import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$TMP/agent-undo.tar.gz")"
  if [ "$ACTUAL" != "$EXPECTED_SHA256" ]; then
    echo "Checksum mismatch: expected $EXPECTED_SHA256 got $ACTUAL. Aborting."; exit 1
  fi
  mkdir -p "$TMP/x" && tar -xzf "$TMP/agent-undo.tar.gz" -C "$TMP/x"
  SRC_DIR="$TMP/x/agent-undo"
fi
mkdir -p "$PREFIX" "$BIN_DIR"
cp -R "$SRC_DIR/." "$PREFIX/"
chmod +x "$PREFIX/bin/agent-undo" "$PREFIX/bin/agent-undo.js"
ln -sf "$PREFIX/bin/agent-undo" "$BIN_DIR/agent-undo"
"$BIN_DIR/agent-undo" selftest
cat <<MSG

agent-undo installed: $BIN_DIR/agent-undo  (make sure $BIN_DIR is on PATH)

Claude Code:  /plugin marketplace add Eugene9D/agent-undo   then   /plugin install agent-undo
              or add to .claude/settings.json:
              {"hooks":{"PreToolUse":[{"matcher":"Bash|mcp__.*","hooks":[{"type":"command","command":"agent-undo hook --host claude","timeout":90}]}]}}
Cursor:       copy $PREFIX/cursor/hooks.json to .cursor/hooks.json (or ~/.cursor/hooks.json)
Codex CLI:    copy $PREFIX/codex/hooks.json to ~/.codex/hooks.json (hooks feature), or run commands via agent-undo exec --
Antigravity:  copy $PREFIX/antigravity/agent-undo.md to .agent/rules/agent-undo.md
MSG
