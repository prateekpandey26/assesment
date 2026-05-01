#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8080}"
ADMIN_EMAIL="admin_$(date +%s)@example.com"
MEMBER_EMAIL="member_$(date +%s)@example.com"

json_get() {
  python -c 'import sys,json; d=json.load(sys.stdin); print(d[sys.argv[1]])' "$1"
}

echo "[1] Health check"
curl -fsS "$BASE_URL/health" >/dev/null

echo "[2] Signup admin"
ADMIN_SIGNUP=$(curl -fsS -X POST "$BASE_URL/api/auth/signup" -H "Content-Type: application/json" -d "{\"name\":\"Admin\",\"email\":\"$ADMIN_EMAIL\",\"password\":\"admin123\",\"role\":\"admin\"}")
ADMIN_TOKEN=$(echo "$ADMIN_SIGNUP" | python -c 'import sys,json; print(json.load(sys.stdin)["token"])')

echo "[3] Create project"
PROJECT_RESP=$(curl -fsS -X POST "$BASE_URL/api/projects" -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"name":"Smoke Project","description":"auto"}')
PROJECT_ID=$(echo "$PROJECT_RESP" | python -c 'import sys,json; print(json.load(sys.stdin)["id"])')

echo "[4] Signup member"
MEMBER_SIGNUP=$(curl -fsS -X POST "$BASE_URL/api/auth/signup" -H "Content-Type: application/json" -d "{\"name\":\"Member\",\"email\":\"$MEMBER_EMAIL\",\"password\":\"member123\",\"role\":\"member\"}")
MEMBER_ID=$(echo "$MEMBER_SIGNUP" | python -c 'import sys,json; print(json.load(sys.stdin)["user"]["id"])')

echo "[5] Add member to project"
curl -fsS -X POST "$BASE_URL/api/project-members" -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d "{\"project_id\":$PROJECT_ID,\"user_id\":$MEMBER_ID}" >/dev/null

echo "[6] Create task"
TASK_RESP=$(curl -fsS -X POST "$BASE_URL/api/tasks" -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d "{\"project_id\":$PROJECT_ID,\"title\":\"Smoke Task\",\"assigned_to\":$MEMBER_ID,\"status\":\"todo\",\"due_date\":\"2030-01-01\"}")
TASK_ID=$(echo "$TASK_RESP" | python -c 'import sys,json; print(json.load(sys.stdin)["id"])')

echo "[7] Update task"
curl -fsS -X PUT "$BASE_URL/api/tasks/$TASK_ID" -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"status":"in_progress"}' >/dev/null

echo "[8] Dashboard"
DASH=$(curl -fsS "$BASE_URL/api/dashboard" -H "Authorization: Bearer $ADMIN_TOKEN")
TOTAL=$(echo "$DASH" | python -c 'import sys,json; print(json.load(sys.stdin)["total"])')
if [[ "$TOTAL" -lt 1 ]]; then
  echo "Dashboard total check failed"
  exit 1
fi

echo "Smoke test passed against $BASE_URL"
