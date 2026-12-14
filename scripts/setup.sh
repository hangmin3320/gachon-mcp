#!/usr/bin/env bash
# 클론 직후 한 번 실행한다. 이미 설정돼 있어도 다시 실행해도 된다. (AGENTS.md §0)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

chmod +x .githooks/*
git config core.hooksPath .githooks

# main/develop으로의 병합은 항상 병합 커밋을 남긴다 (git flow --no-ff)
git config branch.main.mergeoptions --no-ff
git config branch.develop.mergeoptions --no-ff

mkdir -p .private

echo "완료: hooksPath=$(git config core.hooksPath), main/develop 병합은 --no-ff"
