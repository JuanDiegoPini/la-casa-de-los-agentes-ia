@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo =========================================
echo   LA CASA DE LOS AGENTES - CINEMATIC EDITION V4.1 - Q-LEARNING
 echo =========================================
echo.
if not exist ".env" (
  echo No existe .env. Copiando ejemplo...
  copy /Y ".env.example" ".env" >nul
  echo.
  echo IMPORTANTE: Abre el archivo .env y pega tus dos claves API antes de iniciar.
  notepad ".env"
)
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 app.py
) else (
  python app.py
)
echo.
echo Programa finalizado. Pulsa una tecla para cerrar.
pause >nul
