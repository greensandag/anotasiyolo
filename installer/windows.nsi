; Installer per pengguna: tidak meminta hak administrator.
Unicode true
!include "MUI2.nsh"
!include "x64.nsh"

!define NAMA "AnotasiYOLO"
!define KUNCI "Software\Microsoft\Windows\CurrentVersion\Uninstall\${NAMA}"
!define PYTHON '"$INSTDIR\python\pythonw.exe" -I -B -m app.peluncur'

Name "${NAMA}"
OutFile "${HASIL}"
InstallDir "$LOCALAPPDATA\Programs\${NAMA}"
InstallDirRegKey HKCU "Software\${NAMA}" "Folder"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
ManifestDPIAware true
BrandingText "${NAMA} ${VERSI}"

VIProductVersion "${VERSI}.0"
VIAddVersionKey "ProductName" "${NAMA}"
VIAddVersionKey "FileDescription" "Pemasang ${NAMA}"
VIAddVersionKey "FileVersion" "${VERSI}"
VIAddVersionKey "ProductVersion" "${VERSI}"
VIAddVersionKey "LegalCopyright" ""

!define MUI_ICON "${SUMBER}\ikon.ico"
!define MUI_UNICON "${SUMBER}\ikon.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Buka ${NAMA} sekarang"
!define MUI_FINISHPAGE_RUN_FUNCTION Buka
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "Aplikasinya akan dihapus. Proyek dan label Anda tetap disimpan di $LOCALAPPDATA\${NAMA} Data."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Indonesian"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "${NAMA} membutuhkan Windows 64-bit." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function Buka
  SetOutPath "$INSTDIR"
  Exec '${PYTHON}'
FunctionEnd

; Server yang masih menyala mengunci filenya sendiri. Peluncur menampilkan alasannya bila menolak.
!macro Tutup
  ${If} ${FileExists} "$INSTDIR\python\pythonw.exe"
    DetailPrint "Menutup ${NAMA} yang masih terbuka"
    ExecWait '${PYTHON} --tutup' $0
    ${If} $0 <> 0
      SetErrorLevel 2
      Abort "${NAMA} masih bekerja. Tunggu sampai selesai, lalu ulangi."
    ${EndIf}
  ${EndIf}
!macroend

; Hanya folder yang dibuat installer ini. Data pengguna ada di tempat lain.
!macro HapusFile
  ; Antivirus atau proses yang baru berhenti bisa menahan filenya sebentar.
  ${For} $1 1 20
    RMDir /r "$INSTDIR\python"
    ${IfNot} ${FileExists} "$INSTDIR\python\*.*"
      ${Break}
    ${EndIf}
    Sleep 500
  ${Next}
  RMDir /r "$INSTDIR\backend"
  RMDir /r "$INSTDIR\frontend"
  Delete "$INSTDIR\ikon.ico"
!macroend

Section "Pasang"
  SetShellVarContext current
  ; Uninstall.exe menandakan folder ini memang milik AnotasiYOLO.
  ${If} ${FileExists} "$INSTDIR\Uninstall.exe"
    !insertmacro Tutup
    !insertmacro HapusFile
  ${EndIf}
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  File /r "${SUMBER}/*"
  CreateShortcut "$SMPROGRAMS\${NAMA}.lnk" "$INSTDIR\python\pythonw.exe" "-I -B -m app.peluncur" "$INSTDIR\ikon.ico"
  CreateShortcut "$DESKTOP\${NAMA}.lnk" "$INSTDIR\python\pythonw.exe" "-I -B -m app.peluncur" "$INSTDIR\ikon.ico"
  WriteRegStr HKCU "Software\${NAMA}" "Folder" "$INSTDIR"
  WriteRegStr HKCU "${KUNCI}" "DisplayName" "${NAMA}"
  WriteRegStr HKCU "${KUNCI}" "DisplayVersion" "${VERSI}"
  WriteRegStr HKCU "${KUNCI}" "DisplayIcon" "$INSTDIR\ikon.ico"
  WriteRegStr HKCU "${KUNCI}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KUNCI}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KUNCI}" "EstimatedSize" ${UKURAN}
  WriteRegDWORD HKCU "${KUNCI}" "NoModify" 1
  WriteRegDWORD HKCU "${KUNCI}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  !insertmacro Tutup
  !insertmacro HapusFile
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${NAMA}.lnk"
  Delete "$DESKTOP\${NAMA}.lnk"
  DeleteRegKey HKCU "${KUNCI}"
  DeleteRegKey HKCU "Software\${NAMA}"
SectionEnd
