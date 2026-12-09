#!/usr/bin/env bash
# 离线签收包一键演练入口（接手同事从洁净目录使用）。
#
# 用法：
#   bash run.sh [待签收版本根目录]
# 默认待签收版本为资料包的上级目录（即仓库根，其下有 lexmortise/）。
# 全程仅用 Python 标准库；不安装依赖、不启动服务、不访问网络。
set -euo pipefail

PACK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CANDIDATE="${1:-$PACK_DIR/..}"

if [[ ! -d "$CANDIDATE/lexmortise" ]]; then
  echo "错误：待签收版本目录 '$CANDIDATE' 下找不到 lexmortise/ 包。" >&2
  echo "用法：bash run.sh /path/to/lexmortise-release-root" >&2
  exit 2
fi

echo "=========================================================="
echo " Lexmortise 离线签收包演练"
echo " 资料包   : $PACK_DIR"
echo " 待签收版 : $(cd "$CANDIDATE" && pwd)"
echo " Python   : $(python3 -I --version 2>&1)"
echo "=========================================================="

exec python3 -I "$PACK_DIR/tools/run_drills.py" \
  --material "$PACK_DIR" \
  --candidate "$(cd "$CANDIDATE" && pwd)"
