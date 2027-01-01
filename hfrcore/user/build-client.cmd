@echo off
setlocal
set "VSROOT=C:\Program Files\Microsoft Visual Studio\18\Community"
if not exist "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" (
  set "VSROOT=C:\Program Files\Microsoft Visual Studio\2022\Community"
)
if not exist "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" (
  echo vcvars64.bat not found & exit /b 1
)
call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "ROOT=%~dp0.."
if not exist "%ROOT%\bin" mkdir "%ROOT%\bin"
cd /d "%ROOT%\user" || exit /b 1
cl /nologo /O2 /W3 /DUNICODE /D_UNICODE hfrcorectl.c /Fe:"%ROOT%\bin\hfrcorectl.exe" /Fo:"%ROOT%\build\obj\hfrcorectl.obj" /link psapi.lib
if errorlevel 1 exit /b 1
echo built %ROOT%\bin\hfrcorectl.exe
