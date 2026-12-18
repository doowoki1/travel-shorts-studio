@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
title AI 여행 쇼츠 스튜디오
cd /d "%~dp0"

rem ======================================================================
rem  AI 여행 쇼츠 스튜디오 - Windows 원클릭 실행
rem   1순위: 폴더 내장 포터블 Python (.python\python.exe)
rem   2순위: 시스템 Python (py -3 / python) -> .venv 가상환경
rem   3순위: 둘 다 없으면 .python\ 폴더에 Python 3.12 embeddable 자동 설치
rem ======================================================================

set "PY_VER=3.12.10"
set "PY_URL=https://www.python.org/ftp/python/%PY_VER%/python-%PY_VER%-embed-amd64.zip"
set "GET_PIP_URL=https://bootstrap.pypa.io/get-pip.py"

rem ---------- v1.3.0 포트 자동 선택 (8000 → 8001 → 8002 …) ----------
rem   이미 8000 포트에 구버전 서버가 떠 있으면 그 서버에 붙어 'Not Found'가 뜨는 문제를 막기 위해
rem   PowerShell 로 현재 LISTEN 중인 포트를 확인해 비어 있는 첫 포트를 자동으로 고릅니다.
rem   (사용자가 set PORT=9000 처럼 직접 지정한 경우에는 그 값을 그대로 사용합니다)
if defined PORT goto :port_ready
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand JABFAHIAcgBvAHIAQQBjAHQAaQBvAG4AUAByAGUAZgBlAHIAZQBuAGMAZQA9ACcAUwBpAGwAZQBuAHQAbAB5AEMAbwBuAHQAaQBuAHUAZQAnAA0ACgAkAHUAcwBlAGQAPQBAACgAWwBTAHkAcwB0AGUAbQAuAE4AZQB0AC4ATgBlAHQAdwBvAHIAawBJAG4AZgBvAHIAbQBhAHQAaQBvAG4ALgBJAFAARwBsAG8AYgBhAGwAUAByAG8AcABlAHIAdABpAGUAcwBdADoAOgBHAGUAdABJAFAARwBsAG8AYgBhAGwAUAByAG8AcABlAHIAdABpAGUAcwAoACkALgBHAGUAdABBAGMAdABpAHYAZQBUAGMAcABMAGkAcwB0AGUAbgBlAHIAcwAoACkAIAB8ACAARgBvAHIARQBhAGMAaAAtAE8AYgBqAGUAYwB0ACAAewAgACQAXwAuAFAAbwByAHQAIAB9ACkADQAKACQAcABpAGMAawA9ADAADQAKAGYAbwByACgAJABwAD0AOAAwADAAMAA7ACAAJABwACAALQBsAGUAIAA4ADEAMAAwADsAIAAkAHAAKwArACkAewAgAGkAZgAoACQAdQBzAGUAZAAgAC0AbgBvAHQAYwBvAG4AdABhAGkAbgBzACAAJABwACkAewAgACQAcABpAGMAawA9ACQAcAA7ACAAYgByAGUAYQBrACAAfQAgAH0ADQAKAGkAZgAoACQAcABpAGMAawAgAC0AZQBxACAAMAApAHsAIAAkAHAAaQBjAGsAPQA4ADAAMAAwACAAfQANAAoAVwByAGkAdABlAC0ATwB1AHQAcAB1AHQAIAAkAHAAaQBjAGsADQAKAA==`) do set "PORT=%%P"
if not defined PORT set "PORT=8000"
:port_ready
echo [포트] http://127.0.0.1:%PORT% 를 사용합니다. (8000이 사용 중이면 8001·8002… 로 자동 우회)

set "PY_EXE="

rem ---------- 1순위: 폴더 내장 포터블 Python ----------
if exist ".python\python.exe" (
  echo [준비] 폴더 내장 포터블 Python 을 사용합니다.
  set "PY_EXE=.python\python.exe"
  goto :ensure_pip
)

rem ---------- 2순위: 시스템 Python (py -3 / python) ----------
set "SYS_PY="
py -3 -c "import sys; assert sys.version_info.major == 3 and sys.version_info.minor >= 10" >nul 2>nul && set "SYS_PY=py -3"

if not defined SYS_PY (
  for /f "delims=" %%I in ('where python 2^>nul ^| findstr /i /l /v /c:"\WindowsApps"') do (
    if not defined SYS_PY (
      "%%I" -c "import sys; assert sys.version_info.major == 3 and sys.version_info.minor >= 10" >nul 2>nul
      if not errorlevel 1 set "SYS_PY="%%I""
    )
  )
)

if not defined SYS_PY goto :install_portable

echo [준비] 시스템 Python 을 사용합니다: !SYS_PY!
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo [1/3] 기존 가상환경 .venv 가 손상되어 다시 만듭니다...
    rmdir /s /q ".venv"
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo [1/3] 가상환경 .venv 를 만드는 중...
  !SYS_PY! -m venv .venv
  if errorlevel 1 goto :venv_error
)
set "PY_EXE=.venv\Scripts\python.exe"
goto :ensure_pip

rem ---------- 3순위: 포터블 Python 자동 설치 ----------
:install_portable
echo ======================================================================
echo  Python 이 설치되어 있지 않아 폴더 안에 포터블 Python %PY_VER% 을 준비합니다.
echo  처음 한 번만 인터넷에서 내려받으면 되고, 다음부터는 바로 실행됩니다.
echo ======================================================================
where powershell >nul 2>nul
if errorlevel 1 goto :no_powershell

if not exist ".python" mkdir ".python"

echo [1/3] Python %PY_VER% 을 내려받는 중... ^(약 11MB^)
call :ps_download "%PY_URL%" ".python\python-embed.zip"
if errorlevel 1 goto :download_error

echo [1/3] 내려받은 파일의 압축을 푸는 중...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { Expand-Archive -LiteralPath '.python\python-embed.zip' -DestinationPath '.python' -Force } catch { Add-Type -AssemblyName System.IO.Compression.FileSystem; [System.IO.Compression.ZipFile]::ExtractToDirectory((Resolve-Path '.python\python-embed.zip').Path, (Resolve-Path '.python').Path) }"
if errorlevel 1 goto :extract_error
del /q ".python\python-embed.zip" >nul 2>nul
if not exist ".python\python.exe" goto :extract_error

echo [1/3] python312._pth 설정을 수정하는 중... ^(import site 활성화^)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $f='.python\python312._pth'; if (-not (Test-Path -LiteralPath $f)) { throw 'python312._pth not found' }; $t=Get-Content -Raw -LiteralPath $f; $t=$t -replace '#import site','import site'; $t=$t.TrimEnd(); if ($t -notmatch '(?m)^\.\.\s*$') { $t=$t+[Environment]::NewLine+'..' }; Set-Content -LiteralPath $f -Value $t -Encoding ASCII"
if errorlevel 1 goto :pth_error

echo [1/3] pip 을 설치하는 중...
call :ps_download "%GET_PIP_URL%" ".python\get-pip.py"
if errorlevel 1 goto :download_error
".python\python.exe" ".python\get-pip.py" --no-warn-script-location
if errorlevel 1 goto :pip_error

set "PY_EXE=.python\python.exe"
goto :install_requirements

rem ---------- pip 확인 (중간에 끊긴 포터블 설치 복구) ----------
:ensure_pip
if /i not "%PY_EXE%"==".python\python.exe" goto :install_requirements
".python\python.exe" -m pip --version >nul 2>nul
if not errorlevel 1 goto :install_requirements

echo [1/3] 포터블 Python 의 pip 이 없어 pip 을 설치합니다...
if not exist ".python\get-pip.py" (
  call :ps_download "%GET_PIP_URL%" ".python\get-pip.py"
  if errorlevel 1 goto :download_error
)
".python\python.exe" ".python\get-pip.py" --no-warn-script-location
if errorlevel 1 goto :pip_error
goto :install_requirements

rem ---------- 패키지 설치 & 서버 실행 ----------
:install_requirements
echo [2/3] pip 을 최신 버전으로 업데이트하는 중...
"%PY_EXE%" -m pip install --upgrade pip --no-warn-script-location --disable-pip-version-check

echo [2/3] 필요한 패키지를 설치하는 중... ^(처음 한 번만 시간이 걸려요^)
"%PY_EXE%" -m pip install -r requirements.txt --no-warn-script-location --disable-pip-version-check
if errorlevel 1 goto :pip_install_error

echo [3/3] 서버를 시작합니다 - 브라우저에서 http://127.0.0.1:%PORT% 를 엽니다.
echo       ^(이 창을 닫으면 서버가 함께 종료됩니다.^)

rem 서버가 뜨기를 2초 기다린 뒤 기본 브라우저로 http://127.0.0.1:%PORT% 를 엽니다
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:%PORT%'"

"%PY_EXE%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
if errorlevel 1 goto :server_error

echo.
echo 서버가 종료되었습니다.
pause
exit /b 0

rem ---------- 오류 안내 (창이 바로 닫히지 않도록 pause) ----------
:no_powershell
echo.
echo [오류] Windows PowerShell 을 찾을 수 없어 포터블 Python 을 자동 설치할 수 없습니다.
echo        - https://www.python.org/downloads/ 에서 Python 3.12 이상을 직접 설치해 주세요.
echo          설치할 때 "Add python.exe to PATH" 를 꼭 체크해 주세요.
pause
exit /b 1

:venv_error
echo.
echo [오류] 가상환경 .venv 를 만들지 못했습니다.
echo        - 디스크 공간이 충분한지 확인해 주세요.
echo        - .venv 폴더를 지운 뒤 다시 실행해 보세요.
pause
exit /b 1

:download_error
if exist ".python\python-embed.zip" del /q ".python\python-embed.zip" >nul 2>nul
if exist ".python\get-pip.py" del /q ".python\get-pip.py" >nul 2>nul
echo.
echo [오류] 인터넷에서 파일을 내려받지 못했습니다.
echo        - 인터넷 연결을 확인한 뒤 다시 실행해 주세요.
echo        - python.org / bootstrap.pypa.io 접속이 차단된 환경이라면
echo          https://www.python.org/downloads/ 에서 Python 3.12 이상을 직접 설치해 주세요.
pause
exit /b 1

:extract_error
echo.
echo [오류] 내려받은 Python 압축을 풀지 못했습니다.
echo        - .python 폴더를 지운 뒤 다시 실행해 주세요.
pause
exit /b 1

:pth_error
echo.
echo [오류] Python 설정 파일 .python\python312._pth 를 수정하지 못했습니다.
echo        - .python 폴더를 지운 뒤 다시 실행해 주세요.
pause
exit /b 1

:pip_error
echo.
echo [오류] pip 설치에 실패했습니다.
echo        - 인터넷 연결을 확인한 뒤 다시 실행해 주세요.
echo        - 계속 실패하면 .python 폴더를 지운 뒤 다시 실행해 주세요.
pause
exit /b 1

:pip_install_error
echo.
echo [오류] 필요한 패키지 설치에 실패했습니다.
echo        - 인터넷 연결을 확인한 뒤 다시 실행해 주세요.
echo        - 위에 표시된 오류 내용을 확인해 주세요.
pause
exit /b 1

:server_error
echo.
echo [오류] 서버가 오류로 종료되었습니다.
echo        - 위에 표시된 오류 메시지를 확인해 주세요.
echo        - 방화벽/백신이 로컬 포트를 막고 있다면 다른 포트로 실행해 보세요:
echo          set PORT=9000 ^&^& run.bat
pause
exit /b 1

rem ---------- PowerShell 다운로드 도우미: :ps_download <URL> <저장경로> ----------
:ps_download
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri '%~1' -OutFile '%~2'"
exit /b %errorlevel%
