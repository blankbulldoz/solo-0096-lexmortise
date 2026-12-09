#!/usr/bin/env bash
# 词榫 Lexmortise 可重复发布检查的单条本机命令入口。
# 从仓库任意位置执行：bash scripts/release-check.sh [额外参数]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

cd "${REPO_ROOT}"
exec python3 -m lexmortise.release_check "$@"
