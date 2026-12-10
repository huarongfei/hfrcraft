; ---------------------------------------------------------------------------
; HFRCraft 1.0.0 - single-file NSIS installer (app + engines in one exe)
; Build:  build/make_installer.py   (prunes payload, writes license text,
;         runs makensis, prints SHA-256)
; Layout: per-user install (no elevation), everything stays under
;         %LOCALAPPDATA%\Programs\HFRCraft so the app can write its
;         output/ and cache/ directories without admin rights.
;
; Compression note: 32-bit makensis cannot map one ~3 GB solid datablock
; ("error mmapping datablock"), so this script uses non-solid zlib - every
; file gets its own small datablock. Output is bigger than solid LZMA but
; the whole product still ships as ONE setup exe.
; ---------------------------------------------------------------------------
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

!define APPNAME     "HFRCraft"
!define APPVERSION  "1.0.0"
!define PUBLISHER   "HuaFeiRong"
!define HOMEPAGE    "https://huafeirong.com"
!define REGKEY      "Software\Microsoft\Windows\CurrentVersion\Uninstall\HFRCraft"

Name "${APPNAME} ${APPVERSION}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\HFRCraft"
InstallDirRegKey HKCU "Software\HFRCraft" "InstallDir"
RequestExecutionLevel user
SetCompressor zlib
SetCompressorDictSize 32
BrandingText "${APPNAME} ${APPVERSION} - ${HOMEPAGE}"

VIProductVersion "${APPVERSION}.0"
VIAddVersionKey "ProductName"     "${APPNAME}"
VIAddVersionKey "ProductVersion"  "${APPVERSION}"
VIAddVersionKey "FileDescription" "${APPNAME} 逆向工程套件安装程序"
VIAddVersionKey "FileVersion"     "${APPVERSION}.0"
VIAddVersionKey "CompanyName"     "${PUBLISHER}"
VIAddVersionKey "LegalCopyright"  "(c) 2026 ${PUBLISHER}. 官方站点 ${HOMEPAGE}"
VIAddVersionKey "Comments"        "离线逆向工程工作台：自动识别、自动反编译、54 个引擎"

!define MUI_ABORTWARNING
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_WELCOMEPAGE_TITLE "${APPNAME} ${APPVERSION} 安装向导"
!define MUI_WELCOMEPAGE_TEXT "即将安装 ${APPNAME} —— 离线逆向工程套件。\r\n\r\n包含 Qt 6 界面、Python 3.12 核心、内置 JRE 与 54 个逆向引擎，安装约占用 3.1 GB 磁盘，全部功能离线可用。\r\n\r\n下一页是安全声明，请务必阅读（尤其是 HFRCore 内核组件与杀毒软件误报说明）。"
!define MUI_LICENSEPAGE_CHECKBOX
!define MUI_LICENSEPAGE_CHECKBOX_TEXT "我已阅读并理解安全声明，特别是 HFRCore 的蓝屏与反作弊风险"
!define MUI_FINISHPAGE_RUN "$INSTDIR\HFRCraft.exe"
!define MUI_FINISHPAGE_RUN_TEXT "立即启动 ${APPNAME}"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\SECURITY.md"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "查看安全声明"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${LICENSEFILE}"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH

!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "${APPNAME} 需要 64 位 Windows 10 或更高版本。"
    Abort
  ${EndIf}

  ${DriveSpace} "$LOCALAPPDATA" "/D=FREE" $0
  ${If} $0 < 3600000
    MessageBox MB_ICONEXCLAMATION|MB_YESNO "可用磁盘空间不足 3.6 GB，安装可能失败。是否继续？" IDYES +2
    Abort
  ${EndIf}

  ; silent upgrades keep the previous location
  ReadRegStr $0 HKCU "Software\HFRCraft" "InstallDir"
  ${If} $0 != ""
    StrCpy $INSTDIR $0
  ${EndIf}
FunctionEnd

Section "HFRCraft 主程序与引擎（必需）" SEC_CORE
  SectionIn RO
  SetOutPath "$INSTDIR"
  SetOverwrite on

  File "${STAGE}\HFRCraft.exe"
  File "${STAGE}\HFRCraft.bat"
  File "${STAGE}\README.md"
  File "${STAGE}\ENGINE_CONTRACT.md"
  File "${STAGE}\SECURITY.md"

  SetOutPath "$INSTDIR\_internal"
  File /r "${STAGE}\_internal\*.*"

  SetOutPath "$INSTDIR\engines"
  File /r "${STAGE}\engines\*.*"

  SetOutPath "$INSTDIR\runtime"
  File /r "${STAGE}\runtime\*.*"

  SetOutPath "$INSTDIR\scripts"
  File /r "${STAGE}\scripts\*.*"

  SetOutPath "$INSTDIR\hfrcore"
  File /r "${STAGE}\hfrcore\*.*"

  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall-HFRCraft.exe"

  WriteRegStr HKCU "Software\HFRCraft" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\HFRCraft" "Version" "${APPVERSION}"

  WriteRegStr HKCU "${REGKEY}" "DisplayName"     "${APPNAME} ${APPVERSION}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion"  "${APPVERSION}"
  WriteRegStr HKCU "${REGKEY}" "Publisher"       "${PUBLISHER}"
  WriteRegStr HKCU "${REGKEY}" "URLInfoAbout"    "${HOMEPAGE}"
  WriteRegStr HKCU "${REGKEY}" "HelpLink"        "${HOMEPAGE}"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon"     "$INSTDIR\HFRCraft.exe"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall-HFRCraft.exe"'
  WriteRegStr HKCU "${REGKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall-HFRCraft.exe" /S'
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${REGKEY}" "EstimatedSize" "$0"

  CreateDirectory "$SMPROGRAMS\HFRCraft"
  CreateShortcut  "$SMPROGRAMS\HFRCraft\HFRCraft.lnk" "$INSTDIR\HFRCraft.exe" "" "$INSTDIR\HFRCraft.exe" 0
  CreateShortcut  "$SMPROGRAMS\HFRCraft\安全声明.lnk" "$INSTDIR\SECURITY.md" "" "" 0
  CreateShortcut  "$SMPROGRAMS\HFRCraft\卸载 HFRCraft.lnk" "$INSTDIR\Uninstall-HFRCraft.exe"
SectionEnd

Section "桌面快捷方式" SEC_DESK
  CreateShortcut "$DESKTOP\HFRCraft.lnk" "$INSTDIR\HFRCraft.exe" "" "$INSTDIR\HFRCraft.exe" 0
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_CORE} "主程序、内置运行时、全部引擎与插件。必装。"
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_DESK} "在当前用户桌面创建快捷方式。"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  Delete "$INSTDIR\HFRCraft.exe"
  Delete "$INSTDIR\HFRCraft.bat"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\ENGINE_CONTRACT.md"
  Delete "$INSTDIR\SECURITY.md"
  Delete "$INSTDIR\Uninstall-HFRCraft.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\engines"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\scripts"
  RMDir /r "$INSTDIR\hfrcore"
  RMDir /r "$INSTDIR\.hfr-cache"

  ; outputs and test data are user data - ask first, never block a silent uninstall
  ${If} ${Silent}
    Goto un_data_done
  ${EndIf}
  IfFileExists "$INSTDIR\output\*.*" 0 un_output_done
    MessageBox MB_ICONQUESTION|MB_YESNO "是否同时删除分析输出目录？\r\n$INSTDIR\output\r\n\r\n选“否”将保留所有分析结果。" IDNO un_output_done
    RMDir /r "$INSTDIR\output"
  un_output_done:
  IfFileExists "$INSTDIR\testdata\*.*" 0 un_testdata_done
    RMDir /r "$INSTDIR\testdata"
  un_testdata_done:
  un_data_done:

  Delete "$SMPROGRAMS\HFRCraft\HFRCraft.lnk"
  Delete "$SMPROGRAMS\HFRCraft\安全声明.lnk"
  Delete "$SMPROGRAMS\HFRCraft\卸载 HFRCraft.lnk"
  RMDir  "$SMPROGRAMS\HFRCraft"
  Delete "$DESKTOP\HFRCraft.lnk"

  DeleteRegKey HKCU "${REGKEY}"
  DeleteRegKey HKCU "Software\HFRCraft"

  RMDir "$INSTDIR"
SectionEnd
