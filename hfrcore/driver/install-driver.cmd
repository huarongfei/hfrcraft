@echo off
rem Install + start the HFRCore kernel driver. Requires an elevated prompt and
rem test signing enabled (bcdedit /set testsigning on, then reboot).
setlocal
if not exist "%~dp0HFRCore.sys" (
  echo ERROR: HFRCore.sys not found next to this script
  exit /b 2
)
sc create HFRCore type= kernel start= demand binPath= "%~dp0HFRCore.sys" DisplayName= "HFRCore dynamic analysis driver"
sc description HFRCore "HFRCraft ring0 dynamic analysis driver (read-only process memory)"
sc start HFRCore
echo.
echo Driver state:
sc query HFRCore
pause
