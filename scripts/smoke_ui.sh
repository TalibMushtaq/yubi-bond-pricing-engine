#!/usr/bin/env bash
# Build the compose stack, wait for the proxy health endpoint, then price one bond
# through the browser-facing path and compare the exact decimal string.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

cleanup() {
  docker compose down --volumes --remove-orphans >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker compose up --build --detach

for _ in $(seq 1 120); do
  if curl -fsS "http://127.0.0.1:3000/api/engine/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

health="$(curl -fsS http://127.0.0.1:3000/api/engine/health)"
echo "health: ${health}"

python3 - "${health}" <<'PY'
import json
import sys

payload = json.loads(sys.argv[1])
assert payload == {"status": "ok", "version": "0.1.0"}, payload
PY

body='{"bond":{"bond_id":"SMOKE","coupon_rate":"0.065","frequency":2,"issue_date":"2020-07-15","maturity_date":"2030-07-15","day_count":"THIRTY_E_360"},"settlement":"2025-06-16","yield":"0.071"}'
response="$(curl -fsS -X POST "http://127.0.0.1:3000/api/engine/price" \
  -H "content-type: application/json" \
  -d "${body}")"

python3 - "${response}" <<'PY'
import json
import sys

payload = json.loads(sys.argv[1])
expected = "97.47018874607362060693714500218616581691"
assert payload["clean_price"] == expected, payload["clean_price"]
assert payload["dirty_price"] == "100.1965776349625094958260338910750547058", payload["dirty_price"]
assert isinstance(payload["clean_price"], str)
print("clean price:", payload["clean_price"])
PY

echo "smoke ok"
