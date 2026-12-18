@echo off
chcp 65001 >nul
rem AI 여행 쇼츠 스튜디오 — Windows 원클릭 실행
cd /d "%~dp0"

set PY=python
where py >nul 2>nul && set PY=py -3
where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo [오류] Python 3.10 이상이 필요합니다. https://www.python.org/downloads/ 에서 설치해 주세요.
    pause
    exit /b 1
  )
)

if not exist ".venv" (
  echo [1/3] 가상환경 .venv 를 만드는 중...
  %PY% -m venv .venv
)
call .venv\Scripts\activate.bat

echo [2/3] 필요한 패키지를 설치하는 중... ^(처음 한 번만 시간이 걸려요^)
python -m pip install -q --upgrade pip
python -m pip install -q -r requirements.txt

if "%PORT%"=="" set PORT=8000
echo [3/3] 서버를 시작합니다 - 브라우저에서 http://127.0.0.1:%PORT% 를 엽니다
start "" "http://127.0.0.1:%PORT%"
python -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%

pause
