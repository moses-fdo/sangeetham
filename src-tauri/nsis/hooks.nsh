; Sangeetham NSIS installer/uninstaller hooks
; Ensures running backend/app processes are stopped before uninstall
; and offers an optional prompt to remove local songs, playlists, and settings.

!macro NSIS_HOOK_POSTINSTALL
  nsExec::ExecToStack 'netsh advfirewall firewall delete rule name="Sangeetham Remote Control"'
  Pop $0
  Pop $1
  nsExec::ExecToStack 'netsh advfirewall firewall add rule name="Sangeetham Remote Control" dir=in action=allow program="$INSTDIR\sangeetham-backend.exe" enable=yes profile=private,domain protocol=TCP localport=8000'
  Pop $0
  Pop $1
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  nsExec::ExecToStack 'netsh advfirewall firewall delete rule name="Sangeetham Remote Control"'
  Pop $0
  Pop $1
  nsExec::ExecToStack 'taskkill /IM "Sangeetham.exe" /F /T'
  Pop $0
  Pop $1
  nsExec::ExecToStack 'taskkill /IM "ncc-backend.exe" /F /T'
  Pop $0
  Pop $1
  nsExec::ExecToStack 'taskkill /IM "ncc-backend-x86_64-pc-windows-msvc.exe" /F /T'
  Pop $0
  Pop $1
  nsExec::ExecToStack 'taskkill /IM "sangeetham-backend-x86_64-pc-windows-msvc.exe" /F /T'
  Pop $0
  Pop $1
  nsExec::ExecToStack 'taskkill /IM "sangeetham-backend.exe" /F /T'
  Pop $0
  Pop $1
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Do you also want to delete your local Sangeetham songs, playlists, and settings?" /SD IDNO IDNO skip_data_delete
    RMDir /r "$LOCALAPPDATA\Sangeetham"
    RMDir /r "$APPDATA\com.sangeetham.desktop"
  skip_data_delete:
!macroend
