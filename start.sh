#!/usr/bin/env bash
# start.sh - Botを起動するスクリプト

set -e
cd "$(dirname "$0")"

# 仮想環境がなければ作成
if [ ! -d ".venv" ]; then
    echo "[setup] 仮想環境を作成中..."
    python3 -m venv .venv
fi

source .venv/bin/activate
pip install -q -r requirements.txt

# ngrokが起動しているか確認
if ! curl -s http://localhost:4040/api/tunnels > /dev/null 2>&1; then
    echo "[警告] ngrokが起動していません。別ターミナルで起動してください:"
    echo "  ngrok http 8000"
    echo ""
fi

echo "[起動] FastAPIサーバーを起動中..."
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
