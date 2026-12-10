@echo off
rem Build HFRCore.sys from the WDK NuGet payload + Visual Studio toolchain.
rem
rem Layout produced by extracting the NuGet packages into one root (see BUILD_NOTES.md):
rem   <WDK_ROOT>\c\Include\10.0.26100.0\{km,shared,um}      Microsoft.Windows.WDK.x64
rem   <WDK_ROOT>\c\Lib\10.0.26100.0\km\x64                  Microsoft.Windows.WDK.x64
rem   <WDK_ROOT>\sdkinc\c\Include\10.0.26100.0\{um,shared,ucrt}  Microsoft.Windows.SDK.CPP
rem   <WDK_ROOT>\sdkcpp\c\{um,ucrt}\x64                       Microsoft.Windows.SDK.CPP.x64
rem
rem Usage: build-driver.cmd [WDK_ROOT]   (default: <repo>\hfrcore\build\wdk)
setlocal enabledelayedexpansion
set "HERE=%~dp0"
if "%~1"=="" (set "WDKROOT=%HERE%..\build\wdk") else (set "WDKROOT=%~1")

set "VCVARS=C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat"
if not exist "%VCVARS%" set "VCVARS=C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
if not exist "%VCVARS%" set "VCVARS=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
if not exist "%VCVARS%" (
  echo ERROR: vcvars64.bat not found
  exit /b 2
)
call "%VCVARS%" >nul
if errorlevel 1 (
  echo ERROR: vcvars64.bat failed
  exit /b 2
)

set "KMINC="
for /d %%D in ("%WDKROOT%\c\Include\10.0.*") do set "KMINC=%%~fD\km"
set "WDKSHARED="
for /d %%D in ("%WDKROOT%\c\Include\10.0.*") do set "WDKSHARED=%%~fD\shared"
set "WDKUM="
for /d %%D in ("%WDKROOT%\c\Include\10.0.*") do set "WDKUM=%%~fD\um"
set "KMLIB="
for /d %%D in ("%WDKROOT%\c\Lib\10.0.*") do set "KMLIB=%%~fD\km\x64"

set "SDKINC="
for /d %%D in ("%WDKROOT%\sdkinc\c\Include\10.0.*") do set "SDKINC=%%~fD"
set "SDKSHARED=%SDKINC%\shared"
set "SDKUM=%SDKINC%\um"
set "SDKUCRT=%SDKINC%\ucrt"

if not exist "%KMINC%\wdm.h" (
  echo ERROR: wdm.h not found under "%KMINC%"
  exit /b 3
)
if not exist "%SDKSHARED%\ntdef.h" (
  echo ERROR: Windows SDK headers not found under "%SDKSHARED%"
  exit /b 3
)
if not exist "%KMLIB%\ntoskrnl.lib" (
  echo ERROR: ntoskrnl.lib not found under "%KMLIB%"
  exit /b 3
)

set "OBJDIR=%HERE%..\build\obj"
if not exist "%OBJDIR%" mkdir "%OBJDIR%"
if not exist "%HERE%..\bin" mkdir "%HERE%..\bin"

pushd "%OBJDIR%"
echo [cl] HFRCore.c
cl /nologo /c /O2 /GS- /W3 /WX- /kernel /D_AMD64_ /DAMD64 /DWIN64 /D_WIN64 /DWIN32 /DNT /D_KERNEL_MODE /DUNICODE /D_UNICODE ^
   /I"%KMINC%" /I"%SDKSHARED%" /I"%WDKSHARED%" /I"%SDKUM%" /I"%WDKUM%" /I"%SDKUCRT%" ^
   "%HERE%HFRCore.c" /FoHFRCore.obj
if errorlevel 1 (popd & exit /b 4)

echo [link] HFRCore.sys
link /nologo /DRIVER /SUBSYSTEM:NATIVE /MACHINE:X64 /ENTRY:DriverEntry /OUT:"%HERE%..\bin\HFRCore.sys" ^
   HFRCore.obj "%KMLIB%\ntoskrnl.lib" "%KMLIB%\bufferoverflowfastfailk.lib" ^
   /NODEFAULTLIB:libcntpr.lib
if errorlevel 1 (popd & exit /b 5)
popd

echo built %HERE%..\bin\HFRCore.sys
exit /b 0
