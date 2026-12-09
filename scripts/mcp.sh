#!/usr/bin/env bash
# Stdio launcher for MCP clients.
#
# Harnesses often start servers with a minimal PATH and no project environment,
# so this pins the venv interpreter and PYTHONPATH before exec'ing the server.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

# Never fall through to a host python3: an unpinned interpreter may be 3.11/3.13/3.14
# and would import a different Decimal/pydantic stack than the one under test.
if [ ! -x "$root/.venv/bin/python" ]; then
  echo "mcp.sh: no .venv/bin/python; create one with 'python3.12 -m venv .venv && .venv/bin/pip install -r requirements.lock', or use the Docker MCP command in README.md" >&2
  exit 1
fi

export PYTHONPATH="$root/src"
exec "$root/.venv/bin/python" -m bondengine.mcp_server
