#!/usr/bin/env bash
# 启动中药显微鉴别前端（Chainlit，统一使用项目 .venv 的 Python 3.12）。
#
# 用法：
#   ./frontend/start.sh            # 默认 8000 端口，headless
#   ./frontend/start.sh 8123       # 指定端口
#   TCM_UI_PORT=8123 ./frontend/start.sh
#   TCM_A_PYTHON=/path/to/python ./frontend/start.sh 8123
#
# 其余参数原样传给 chainlit run，例如 --watch。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
PORT="${1:-${TCM_UI_PORT:-8000}}"
if [[ $# -gt 0 ]]; then
  shift
fi
A_PYTHON="${TCM_A_PYTHON:-$ROOT/.venv/vision/bin/python}"

if [[ ! -x "$PY" ]]; then
  echo "缺少前端环境：$PY" >&2
  echo "请先建立 3.12 环境并安装依赖：" >&2
  echo "  python3.12 -m venv .venv" >&2
  echo "  .venv/bin/python -m pip install -r requirements-agent.txt -r frontend/requirements-frontend.txt" >&2
  exit 1
fi

if ! "$PY" -c "import chainlit" >/dev/null 2>&1; then
  echo "当前环境未安装 chainlit：$PY" >&2
  echo "  $PY -m pip install -r frontend/requirements-frontend.txt" >&2
  exit 1
fi

if [[ ! -x "$A_PYTHON" ]]; then
  echo "提示：A 解释器不存在：$A_PYTHON" >&2
  echo "      启动后可在页面设置面板中修改。" >&2
fi

export TCM_A_PYTHON="$A_PYTHON"
cd "$ROOT"

echo "前端启动：$PY -m chainlit run frontend/app.py --headless --port $PORT"
echo "A 解释器：$A_PYTHON"
exec "$PY" -m chainlit run frontend/app.py --headless --port "$PORT" "$@"
