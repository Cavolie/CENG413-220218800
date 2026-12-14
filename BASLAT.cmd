@echo off
setlocal
cd /d "%~dp0"
docker info --format "{{.ServerVersion}}" >nul 2>&1
if errorlevel 1 goto :docker

python --version >nul 2>&1
if errorlevel 1 goto :launcher
python scripts\local_env.py
goto :afterenv
:launcher
py -3 scripts\local_env.py
:afterenv
if errorlevel 1 goto :failed

docker compose up -d --build --wait
if errorlevel 1 goto :failed
for /f "tokens=2 delims=:" %%P in ('docker compose port web 8080') do (
    echo Opening http://localhost:%%P/
    start "" "http://localhost:%%P/"
    exit /b 0
)
goto :failed

:docker
echo Docker Desktop'i ac, hazir olmasini bekle ve BASLAT.cmd dosyasini tekrar calistir.
pause
exit /b 1

:failed
echo Baslatma tamamlanamadi. Yukaridaki hata mesajini kontrol et.
pause
exit /b 1
