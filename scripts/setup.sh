#!/usr/bin/env bash
# 클론 직후 한 번 실행한다. 이미 설정돼 있어도 다시 실행해도 된다. (AGENTS.md §0)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

chmod +x .githooks/*
git config core.hooksPath .githooks

mkdir -p .private

git config --unset branch.main.mergeoptions 2>/dev/null || true    # 예전 setup.sh가 넣은 설정 정리 (pull --ff-only와 충돌)
git config --unset branch.develop.mergeoptions 2>/dev/null || true

echo "완료: hooksPath=$(git config core.hooksPath)"
