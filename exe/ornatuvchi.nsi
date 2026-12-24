; Control Win o'rnatuvchisi. Administrator huquqi so'ralmaydi, faqat joriy foydalanuvchiga o'rnatiladi.
;   makensis -DMANBA=<"Control Win" papkasi> -DNATIJA=ControlWin-Setup.exe exe/ornatuvchi.nsi
Unicode true
Target x86-unicode
SetCompressor /SOLID lzma

!include "MUI2.nsh"

!define NOM "Control Win"
!define VERSIYA "2.1.9"
!define KALIT "Software\Microsoft\Windows\CurrentVersion\Uninstall\${NOM}"

Name "${NOM}"
OutFile "${NATIJA}"
InstallDir "$LOCALAPPDATA\Programs\${NOM}"
RequestExecutionLevel user
BrandingText "${NOM} ${VERSIYA}"
Caption "${NOM} o'rnatuvchisi"
UninstallCaption "${NOM}ni o'chirish"
ShowInstDetails nevershow
ShowUninstDetails nevershow
ManifestDPIAware true

VIProductVersion "2.1.9.0"
VIAddVersionKey "ProductName" "${NOM}"
VIAddVersionKey "FileDescription" "${NOM} o'rnatuvchisi"
VIAddVersionKey "FileVersion" "${VERSIYA}"
VIAddVersionKey "LegalCopyright" "Shaxsiy foydalanish uchun"

!define MUI_ICON "belgi.ico"
!define MUI_UNICON "belgi.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "yon.bmp"
!define MUI_WELCOMEPAGE_TITLE "${NOM} o'rnatiladi"
!define MUI_WELCOMEPAGE_TEXT "Dastur kompyuteringizni yozma va ovozli buyruq bilan boshqaradi.$\r$\n$\r$\nO'rnatish bir daqiqadan kam vaqt oladi. Python yoki boshqa dastur kerak emas."
!define MUI_BUTTONTEXT_FINISH "Tayyor"
!define MUI_FINISHPAGE_TITLE "Tayyor"
!define MUI_FINISHPAGE_TEXT "Avatar orolda turadi. Uni istalgan joyga surish mumkin. Ism: Yordamchi. Yoki Ctrl+Shift+Space bilan chaqiring."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${NOM}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "${NOM}ni hozir ochish"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Uzbek"

!macro YOPISH
  nsExec::Exec 'taskkill /IM "${NOM}.exe" /F'
  Pop $0
  Sleep 700
!macroend

Section
  !insertmacro YOPISH
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "${MANBA}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortCut "$SMPROGRAMS\${NOM}.lnk" "$INSTDIR\${NOM}.exe"
  CreateShortCut "$DESKTOP\${NOM}.lnk" "$INSTDIR\${NOM}.exe"
  WriteRegStr HKCU "${KALIT}" "DisplayName" "${NOM}"
  WriteRegStr HKCU "${KALIT}" "DisplayVersion" "${VERSIYA}"
  WriteRegStr HKCU "${KALIT}" "DisplayIcon" "$INSTDIR\${NOM}.exe"
  WriteRegStr HKCU "${KALIT}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KALIT}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KALIT}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KALIT}" "NoModify" 1
  WriteRegDWORD HKCU "${KALIT}" "NoRepair" 1
  ExecWait '"$INSTDIR\${NOM}.exe" --mikrofon'
  ExecShell "open" "ms-settings:privacy-microphone"
SectionEnd

Section "Uninstall"
  !insertmacro YOPISH
  Delete "$INSTDIR\${NOM}.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${NOM}.lnk"
  Delete "$DESKTOP\${NOM}.lnk"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${NOM}"
  DeleteRegKey HKCU "${KALIT}"
  MessageBox MB_YESNO|MB_ICONQUESTION "Sozlamalar va saqlangan API kalit ham o'chirilsinmi?" /SD IDNO IDNO qolsin
    RMDir /r "$PROFILE\.control-win"
  qolsin:
SectionEnd
