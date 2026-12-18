#!/usr/bin/env bash
# AI 여행 쇼츠 스튜디오 — Mac/Linux 원클릭 실행
set -e
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "❌ Python 3.10 이상이 필요합니다. https://www.python.org/downloads/ 에서 설치해 주세요."
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo "📦 [1/3] 가상환경(.venv)을 만드는 중..."
  "$PYTHON" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "📥 [2/3] 필요한 패키지를 설치하는 중... (처음 한 번만 시간이 걸려요)"
python -m pip install -q --upgrade pip
python -m pip install -q -r requirements.txt

PORT="${PORT:-8000}"
echo "🚀 [3/3] 서버를 시작합니다 → http://127.0.0.1:${PORT}"
( sleep 1.5
  if command -v open >/dev/null 2>&1; then open "http://127.0.0.1:${PORT}"
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "http://127.0.0.1:${PORT}"
  fi ) >/dev/null 2>&1 &

exec python -m uvicorn app.main:app --host 127.0.0.1 --port "${PORT}"
