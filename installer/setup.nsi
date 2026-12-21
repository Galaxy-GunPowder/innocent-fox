; Innocent Fox with Adorea: one file, no questions, no admin prompt.
; Built by installer/build.py, which passes VERSION, STAGE, OUT, ICON, PLUGINS and SIZE_KB.
;
;   InnocentFox-Setup.exe              installs, then opens the browser
;   InnocentFox-Setup.exe /S           installs without a window and opens nothing
;     /UPDATE                          an update: shortcuts stay as the person left them
;     /NAME=Other                      a second copy under another name (tests)
;     /D=C:\some\folder                another folder; last, without quotes
;   uninstall.exe /S [/PURGE]          /PURGE also deletes profiles and Adorea's data
;
; New files are unpacked beside the old ones and swapped in by a rename, so a copy that fails or
; runs out of disk space leaves the installed one working.

Unicode true
ManifestDPIAware true
ManifestSupportedOS all
RequestExecutionLevel user
!ifdef FAST
  SetCompressor /FINAL zlib                          ; test builds: 5 times quicker, a third larger
!else
  SetCompressor /FINAL lzma
  SetCompressorDictSize 64
!endif
AllowSkipFiles off
AutoCloseWindow true
ShowInstDetails nevershow
ShowUninstDetails nevershow
BrandingText " "

!addplugindir /x86-unicode "${PLUGINS}"
!include LogicLib.nsh
!include WinVer.nsh
!include x64.nsh
!include FileFunc.nsh
!insertmacro un.GetParameters
!insertmacro un.GetOptions

!define APPID "InnocentFox"
!define MUTEX "Local\InnocentFoxApp"
!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall"
!define FF "Software\Mozilla\Firefox"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!include MUI2.nsh

Var AppName      ; the shortcuts' and the Installed apps entry's name
Var Update
Var Purge
Var Home

Name "Innocent Fox"
Caption "Innocent Fox"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\Innocent Fox"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Innocent Fox"
VIAddVersionKey "FileDescription" "Innocent Fox with Adorea, setup"
VIAddVersionKey "CompanyName" "Innocent Fox"
VIAddVersionKey "LegalCopyright" "Browser: Mozilla Public License 2.0"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"

!define MUI_PAGE_HEADER_TEXT "Installing Innocent Fox with Adorea"
!define MUI_PAGE_HEADER_SUBTEXT "It opens by itself when this is done."
!insertmacro MUI_PAGE_INSTFILES
!define MUI_UNCONFIRMPAGE_TEXT_TOP "This removes Innocent Fox and Adorea from this computer."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; $0 = 1 while an installed Innocent Fox is open.
!macro IsOpen
  StrCpy $0 0
  System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "${MUTEX}") p .r1'
  ${If} $1 P<> 0
    System::Call 'kernel32::CloseHandle(p r1)'
    StrCpy $0 1
  ${EndIf}
!macroend

; Waits for the window to close: up to 60 s when silent, else as long as the person likes.
!macro WaitClosed
  StrCpy $2 0
  ${Do}
    !insertmacro IsOpen
    ${If} $0 = 0
      ${ExitDo}
    ${EndIf}
    ${If} ${Silent}
      IntOp $2 $2 + 1
      ${If} $2 > 120
        SetErrorLevel 4
        Quit
      ${EndIf}
      Sleep 500
    ${Else}
      MessageBox MB_RETRYCANCEL|MB_ICONINFORMATION "Innocent Fox is open. Close its window, then press Retry." IDRETRY +3
      SetErrorLevel 4
      Quit
    ${EndIf}
  ${Loop}
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "Innocent Fox needs 64-bit Windows 10 or 11." /SD IDOK
    SetErrorLevel 3
    Quit
  ${EndIf}
  ; Opened twice by an impatient double-click: the first one goes on alone.
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\InnocentFoxSetup") p .r1 ?e'
  Pop $0
  ${If} $0 = 183
    SetErrorLevel 4
    Quit
  ${EndIf}
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/UPDATE" $R1
  ${IfNot} ${Errors}
    StrCpy $Update 1
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/NAME=" $AppName
  ${If} ${Errors}
    StrCpy $AppName "Innocent Fox"
    ClearErrors
    FileOpen $R1 "$INSTDIR\name.txt" r             ; an update keeps the name it has
    ${IfNot} ${Errors}
      FileReadUTF16LE $R1 $AppName
      FileClose $R1
    ${EndIf}
  ${EndIf}
  !insertmacro WaitClosed
FunctionEnd

; The person's own shortcut of that name (say, from ifox-shortcut) is never replaced: ours is made
; only where the place is free or the one there is ours, and only ours is deleted.
!macro Shortcut KIND FILE
  ReadRegStr $R2 HKCU "${UNINST}\$AppName" "${KIND}"
  ${If} $R2 == "${FILE}"
  ${OrIfNot} ${FileExists} "${FILE}"
    CreateShortcut "${FILE}" "$INSTDIR\app\python\pythonw.exe" '"$INSTDIR\app\start.py"' "$INSTDIR\app\icon.ico" 0 \
      SW_SHOWNORMAL "" "Innocent Fox with Adorea"
    ; The same id as the window's (TaskBarIDs below), so pinning the window pins this shortcut.
    ApplicationID::Set "${FILE}" "${APPID}" "true"
    Pop $R3
    WriteRegStr HKCU "${UNINST}\$AppName" "${KIND}" "${FILE}"
  ${EndIf}
!macroend

Section
  SetDetailsPrint none
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\app.new"
  RMDir /r "$INSTDIR\app.old"
  ClearErrors
  SetOutPath "$INSTDIR\app.new"
  File /r "${STAGE}\*"
  SetOutPath "$INSTDIR"
  ${If} ${Errors}
    Goto failed
  ${EndIf}

  !insertmacro WaitClosed                            ; opened again while the files were unpacked
  StrCpy $R9 0
  ${Do}                                              ; a virus scanner may hold a new file for a moment
    ClearErrors
    ${If} ${FileExists} "$INSTDIR\app\*.*"
      Rename "$INSTDIR\app" "$INSTDIR\app.old"
    ${EndIf}
    ${IfNot} ${Errors}
      Rename "$INSTDIR\app.new" "$INSTDIR\app"
      ${IfNot} ${Errors}
        ${ExitDo}
      ${EndIf}
      Rename "$INSTDIR\app.old" "$INSTDIR\app"       ; the old copy goes back in its place
    ${EndIf}
    IntOp $R9 $R9 + 1
    ${If} $R9 > 20
      Goto failed
    ${EndIf}
    Sleep 500
  ${Loop}
  RMDir /r "$INSTDIR\app.old"

  FileOpen $R1 "$INSTDIR\name.txt" w
  FileWriteUTF16LE $R1 "$AppName"
  FileClose $R1
  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "${FF}\TaskBarIDs" "$INSTDIR\app\browser\firefox" "${APPID}"
  WriteRegStr HKCU "${UNINST}\$AppName" "DisplayName" "$AppName"
  WriteRegStr HKCU "${UNINST}\$AppName" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST}\$AppName" "Publisher" "Innocent Fox"
  WriteRegStr HKCU "${UNINST}\$AppName" "DisplayIcon" "$INSTDIR\app\icon.ico"
  WriteRegStr HKCU "${UNINST}\$AppName" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST}\$AppName" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${UNINST}\$AppName" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegStr HKCU "${UNINST}\$AppName" "URLInfoAbout" "https://github.com/Galaxy-GunPowder/innocent-fox"
  WriteRegDWORD HKCU "${UNINST}\$AppName" "EstimatedSize" ${SIZE_KB}
  WriteRegDWORD HKCU "${UNINST}\$AppName" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST}\$AppName" "NoRepair" 1
  ${If} $Update != 1
    !insertmacro Shortcut "StartMenu" "$SMPROGRAMS\$AppName.lnk"
    !insertmacro Shortcut "Desktop" "$DESKTOP\$AppName.lnk"
  ${EndIf}
  ${IfNot} ${Silent}
    SetOutPath "$PROFILE"
    Exec '"$INSTDIR\app\python\pythonw.exe" "$INSTDIR\app\start.py"'
  ${EndIf}
  Return

failed:
  RMDir /r "$INSTDIR\app.new"
  ${If} ${FileExists} "$INSTDIR\app\*.*"
  ${Else}
    RMDir "$INSTDIR"
  ${EndIf}
  MessageBox MB_OK|MB_ICONSTOP "Innocent Fox was not installed. It needs about 450 MB free on this drive." /SD IDOK
  SetErrorLevel 2
  Quit
SectionEnd

Function un.onInit
  FileOpen $R1 "$INSTDIR\name.txt" r
  FileReadUTF16LE $R1 $AppName
  FileClose $R1
  ${If} $AppName == ""
    StrCpy $AppName "Innocent Fox"
  ${EndIf}
  ReadEnvStr $Home IFOX_HOME
  ${If} $Home == ""
    StrCpy $Home "$LOCALAPPDATA\InnocentFox"
  ${EndIf}
  ${un.GetParameters} $R0
  ClearErrors
  ${un.GetOptions} $R0 "/PURGE" $R1
  ${IfNot} ${Errors}
    StrCpy $Purge 1
  ${EndIf}
  !insertmacro WaitClosed
FunctionEnd

; Firefox notes each firefox.exe it starts from as a registry value named by its path.
!macro ForgetPaths KEY
  StrLen $R5 "$INSTDIR\"
  StrCpy $R4 0
  ${Do}
    EnumRegValue $R6 HKCU "${KEY}" $R4
    ${If} $R6 == ""
      ${ExitDo}
    ${EndIf}
    StrCpy $R7 $R6 $R5
    ${If} $R7 == "$INSTDIR\"
      DeleteRegValue HKCU "${KEY}" "$R6"
    ${Else}
      IntOp $R4 $R4 + 1
    ${EndIf}
  ${Loop}
!macroend

Section "Uninstall"
  SetDetailsPrint none
  ${IfNot} ${Silent}
    MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 \
      "Also delete your profiles, sign-ins and Adorea's data?$\r$\nThis can't be undone. Choose No to keep them for later." IDNO +2
    StrCpy $Purge 1
  ${EndIf}
  SetOutPath "$TEMP"
  ReadRegStr $R2 HKCU "${UNINST}\$AppName" "StartMenu"
  ${If} $R2 != ""
    Delete "$R2"
  ${EndIf}
  ReadRegStr $R2 HKCU "${UNINST}\$AppName" "Desktop"
  ${If} $R2 != ""
    Delete "$R2"
  ${EndIf}
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\app.new"
  RMDir /r "$INSTDIR\app.old"
  RMDir /r "$INSTDIR\update"
  Delete "$INSTDIR\name.txt"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINST}\$AppName"
  !insertmacro ForgetPaths "${FF}\TaskBarIDs"
  !insertmacro ForgetPaths "${FF}\DllPrefetchExperiment"
  !insertmacro ForgetPaths "${FF}\Launcher"
  !insertmacro ForgetPaths "${FF}\PreXULSkeletonUISettings"
  ; ... and as a key named by Firefox's own hash of that folder.
  CityHash::GetCityHash64 "$INSTDIR\app\browser\firefox"
  Pop $R6
  StrLen $R5 "$R6"
  ${If} $R5 > 10                                     ; never the whole Installer key
    DeleteRegKey HKCU "${FF}\Installer\$R6"
  ${EndIf}
  Delete "$Home\desktop.log"
  ${If} $Purge = 1
    RMDir /r "$Home\profiles"
    RMDir /r "$Home\addons"
    RMDir /r "$Home\addon-data"
  ${EndIf}
  RMDir "$Home"                                      ; only if nothing is left in it
SectionEnd
