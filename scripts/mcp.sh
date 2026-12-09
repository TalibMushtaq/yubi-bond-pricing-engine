#!/usr/bin/env bash
# Stdio launcher for MCP clients.
#
# Harnesses often start servers with a minimal PATH and no project environment,
# so this pins the venv interpreter and PYTHONPATH before exec'ing the server.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
export PYTHONPATH="$root/src"
exec "$root/.venv/bin/python" -m bondengine.mcp_server
