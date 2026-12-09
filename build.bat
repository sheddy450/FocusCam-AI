@echo off
REM Builds dist\FocusCamAI\FocusCamAI.exe  (run from this folder, on Windows)
setlocal

python -m pip install --upgrade pyinstaller
if errorlevel 1 goto :fail

if not exist models mkdir models
if not exist models\face_landmarker.task (
  if exist "%USERPROFILE%\.focuscam\face_landmarker.task" (
    copy /Y "%USERPROFILE%\.focuscam\face_landmarker.task" models\ >nul
    echo Bundled the face model from %USERPROFILE%\.focuscam
  ) else (
    echo WARNING: no face model found. Run the app once first so it downloads, then rebuild.
  )
)

python -m PyInstaller --noconfirm --clean focuscam.spec
if errorlevel 1 goto :fail

echo.
echo Done. Run: dist\FocusCamAI\FocusCamAI.exe
echo To make a setup installer, open installer.iss in Inno Setup and click Compile.
exit /b 0

:fail
echo.
echo Build failed. See the messages above.
exit /b 1
