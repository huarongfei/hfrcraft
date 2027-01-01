@echo off
rem Stop + delete the HFRCore kernel driver.
sc stop HFRCore
sc delete HFRCore
echo.
echo HFRCore service removed.
pause
