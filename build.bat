@echo off
setlocal EnableExtensions

REM FocusCam AI reproducible Windows x64 build.
REM Use Python 3.11 or 3.12: MediaPipe wheels are not guaranteed for newer Python versions.
cd /d "%~dp0"
if errorlevel 1 goto :fail

echo.
echo [1/7] Checking Python...
where py >nul 2>nul
if not errorlevel 1 (
    py -3.12 --version >nul 2>nul
    if not errorlevel 1 (
        set "PY=py -3.12"
        goto :python_ok
    )
    py -3.11 --version >nul 2>nul
    if not errorlevel 1 (
        set "PY=py -3.11"
        goto :python_ok
    )
)
python --version >nul 2>nul
if errorlevel 1 (
    echo ERROR: Install 64-bit Python 3.11 or 3.12 and add it to PATH.
    goto :fail
)
for /f "tokens=1" %%V in ('python -c "import sys; print(str(sys.version_info.major)+'.'+str(sys.version_info.minor))"') do set "PYVER=%%V"
if not "%PYVER%"=="3.11" if not "%PYVER%"=="3.12" (
    echo ERROR: Python %PYVER% detected. Use 64-bit Python 3.11 or 3.12 for MediaPipe compatibility.
    goto :fail
)
set "PY=python"

:python_ok
%PY% -c "import struct,sys; assert struct.calcsize('P')*8 == 64; print('Using',sys.version)" || goto :fail

echo.
echo [2/7] Creating isolated build environment...
if not exist .venv-build (
    %PY% -m venv .venv-build
    if errorlevel 1 goto :fail
)
set "VENV_PY=%CD%\.venv-build\Scripts\python.exe"
if not exist "%VENV_PY%" (
    echo ERROR: Build virtual environment is incomplete.
    goto :fail
)

echo.
echo [3/7] Installing runtime and packaging dependencies...
"%VENV_PY%" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :fail
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
"%VENV_PY%" -m pip install --upgrade pyinstaller
if errorlevel 1 goto :fail

echo.
echo [4/7] Verifying imports...
"%VENV_PY%" -c "import cv2, mediapipe, numpy, pyvirtualcam, PySide6, matplotlib; print('Runtime imports OK')"
if errorlevel 1 (
    echo ERROR: A runtime dependency failed to import. See the error above.
    goto :fail
)

echo.
echo [5/7] Downloading and validating MediaPipe face model...
if not exist models mkdir models
if not exist models\face_landmarker.task (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Invoke-WebRequest -Uri 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task' -OutFile 'models\face_landmarker.task'"
    if errorlevel 1 goto :fail
)
for %%F in (models\face_landmarker.task) do set "MODEL_SIZE=%%~zF"
if not defined MODEL_SIZE (
    echo ERROR: Face landmark model download failed.
    goto :fail
)
if %MODEL_SIZE% LSS 1000000 (
    echo ERROR: Face landmark model is incomplete. Delete models\face_landmarker.task and retry.
    goto :fail
)

echo.
echo [6/7] Building one-folder application...
if exist build rmdir /s /q build
if exist dist\FocusCamAI rmdir /s /q dist\FocusCamAI
"%VENV_PY%" -m PyInstaller --noconfirm --clean focuscam.spec
if errorlevel 1 goto :fail

echo.
echo [7/7] Verifying build output...
if not exist "dist\FocusCamAI\FocusCamAI.exe" (
    echo ERROR: PyInstaller completed but FocusCamAI.exe was not produced.
    goto :fail
)
echo.
echo SUCCESS: dist\FocusCamAI\FocusCamAI.exe
echo Open installer.iss in Inno Setup to create the setup installer.
exit /b 0

:fail
echo.
echo BUILD FAILED. Review the first error above. No installer was produced.
exit /b 1
