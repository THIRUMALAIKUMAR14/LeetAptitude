@echo off
setlocal
cd /d "%~dp0"
if not exist "server.py" (
  echo Copy this launcher into the folder containing LeetApptitude server.py.
  pause
  exit /b 1
)
set "PY=python"
python -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 set "PY=py -3"
%PY% -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 (
  echo Install Python 3.10 or newer, then reopen this launcher.
  pause
  exit /b 1
)
%PY% -c "import websockets,fastapi,uvicorn,pydantic,firebase_admin,dotenv,pyotp,qrcode,cryptography,PIL,webauthn,google.genai,sympy; assert pydantic.VERSION.startswith('2.')" >nul 2>&1
if errorlevel 1 (
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)
%PY% -c "import socket,sys; sys.exit(int(socket.socket().connect_ex(('127.0.0.1',8000))==0))"
if errorlevel 1 (
 echo Port 8000 is already in use. Stop the previous server with Ctrl+C, then restart here.
 goto failed
)
if not exist "dist\index.html" (
 echo Missing web build. Run npm ci and npm run build.
 goto failed
)
REM Optional non-blocking local Ollama detection/startup (never blocks FastAPI)
%PY% -c "from dotenv import load_dotenv; import os,shutil,subprocess,urllib.request; load_dotenv('.env',override=False); en=os.getenv('OLLAMA_ENABLED','true').lower() in ('1','true','yes','on'); url=os.getenv('OLLAMA_BASE_URL','http://127.0.0.1:11434').rstrip('/'); model=os.getenv('OLLAMA_MODEL','qwen3:1.7b'); b=shutil.which('ollama') or os.path.expandvars(r'%%LOCALAPPDATA%%\Programs\Ollama\ollama.exe'); ok=False;
try:
 urllib.request.urlopen(url+'/api/tags',timeout=1.5); ok=True
except Exception:
 pass
if en and not ok and os.path.isfile(b):
 subprocess.Popen([b,'serve'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
 print('Started local Ollama service (non-blocking).')
elif en and ok:
 print('Ollama service detected at '+url+' (configured model: '+model+').')
elif en:
 print('Ollama not installed/running; Hybrid AI will use Cache, Gemini (if configured), and verified solutions.')
" 2>nul
%PY% -c "from contextlib import closing; from server import connect, ensure_schema; db=connect(); ensure_schema(db); db.close()" >nul 2>&1
echo Open http://127.0.0.1:8000 after startup. Keep this window open.
if not exist "%LOCALAPPDATA%\LeetApptitude\gmail.credential" if not "%LEET_SETUP_GMAIL%"=="1" goto local
powershell.exe -NoProfile -Command ^
 "$ErrorActionPreference='Stop'; $folder=Join-Path $env:LOCALAPPDATA 'LeetApptitude'; $file=Join-Path $folder 'gmail.credential';" ^
 "$env:SMTP_HOST='smtp.gmail.com'; $env:SMTP_PORT='587'; $env:SMTP_FROM='thirumalaikumarc.9489@gmail.com'; $env:SMTP_USER=$env:SMTP_FROM;" ^
 "$fresh=!(Test-Path $file); if($fresh){ Write-Host 'Enable Google 2-Step Verification and create an App Password for LeetApptitude in the sender account.'; Start-Process 'https://myaccount.google.com/apppasswords'; $secret=Read-Host 'Paste Gmail App Password here' -AsSecureString }else{ $secret=Get-Content -Raw $file | ConvertTo-SecureString };" ^
 "$env:SMTP_PASSWORD=([Net.NetworkCredential]::new('', $secret)).Password.Replace(' ',''); $py=(Get-Command ($env:PY.Split(' ')[0])).Source; $flags=@(); if($env:PY -eq 'py -3'){$flags+=('-3')};" ^
 "& $py @flags -c 'import os,smtplib,ssl,sys; host,user,password=[os.environ[k] for k in sys.argv[1:]]; c=smtplib.SMTP(host,587,timeout=15); c.starttls(context=ssl.create_default_context()); c.login(user,password); c.quit()' SMTP_HOST SMTP_USER SMTP_PASSWORD;" ^
 "if($LASTEXITCODE -ne 0){Write-Host 'SMTP check failed. Check internet access and the Gmail App Password.'; if(!$fresh){Write-Host ('To enter a replacement password, delete '+$file)};exit 1};" ^
 "if($fresh){New-Item -Force -ItemType Directory $folder | Out-Null; $secret | ConvertFrom-SecureString | Set-Content $file}; Write-Host 'Gmail login verified. Open http://127.0.0.1:8000 after startup. Keep this window open.'; & $py @flags -m uvicorn server:app --port 8000;exit $LASTEXITCODE"
if errorlevel 1 goto failed
exit /b 0
:local
%PY% -m uvicorn server:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto failed
exit /b 0
:failed
pause
exit /b 1
