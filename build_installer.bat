@echo off
REM Builds a fully self-contained PhotoKit (all AI models inside).
REM Usage:  build_installer.bat        -> standard edition (about 600 MB)
REM         build_installer.bat ai     -> AI edition with face restoration (about 2.5 GB)
REM Needs Python 3.10-3.12 (python.org, "Add to PATH"). For a setup .exe also install Inno Setup 6 (jrsoftware.org).
setlocal
set AI=%1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
if /I "%AI%"=="ai" (
  python -m pip install -r requirements-ai.txt
  python prefetch_models.py --ai
  set EXTRA=--collect-all gfpgan --collect-all basicsr --collect-all facexlib --collect-all torch
) else (
  python prefetch_models.py
  set EXTRA=
)
python -m PyInstaller --noconfirm --clean --onedir --windowed --name PhotoKit ^
  --add-data "models;models" ^
  --collect-all rembg --collect-all onnxruntime --collect-all pymatting --collect-all numba --collect-all llvmlite ^
  --collect-all skimage --collect-all sv_ttk --collect-all fitz --collect-all pymupdf %EXTRA% photokit.py
if errorlevel 1 (echo BUILD FAILED & exit /b 1)
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
  %ISCC% photokit.iss
  echo.
  echo Installer ready: installer\PhotoKit_Setup.exe
) else (
  echo.
  echo App folder ready: dist\PhotoKit\PhotoKit.exe  ^(install Inno Setup 6 and rerun to get a single Setup.exe^)
)
if not defined CI pause
