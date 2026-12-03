#!/usr/bin/env bash
# Self-test for tools/gha_commit.sh: a push that loses the race to another writer is rebased
# and retried; an unchanged file makes no commit. Runs offline against a local bare repo.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
git init -q --bare -b main "$t/remote.git"
git clone -q "$t/remote.git" "$t/a" 2>/dev/null
cd "$t/a"; git config user.email t@t; git config user.name t
echo 1 > data.json; echo x > other.txt; git add .; git commit -qm init; git push -q origin HEAD:main
git clone -q "$t/remote.git" "$t/b"
# Writer B pushes a change to a different file first.
cd "$t/b"; git config user.email t@t; git config user.name t
echo y > other.txt; git commit -qam "other writer"; git push -q origin HEAD:main
# Writer A, behind by one commit, must still land its change.
cd "$t/a"; echo 2 > data.json
out=$("$here/gha_commit.sh" "data update" data.json 2>&1)
echo "$out" | grep -q "pushed" || { echo "FAIL: no push: $out"; exit 1; }
git fetch -q origin
[ "$(git show origin/main:data.json)" = 2 ] || { echo "FAIL: data.json not on remote"; exit 1; }
[ "$(git show origin/main:other.txt)" = y ] || { echo "FAIL: other writer's commit lost"; exit 1; }
# No change means no commit.
before=$(git rev-parse origin/main)
out=$("$here/gha_commit.sh" "noop" data.json 2>&1)
echo "$out" | grep -q "no change" || { echo "FAIL: expected no change: $out"; exit 1; }
git fetch -q origin; [ "$(git rev-parse origin/main)" = "$before" ] || { echo "FAIL: empty commit pushed"; exit 1; }
echo "test_gha_commit.sh: all passed"
