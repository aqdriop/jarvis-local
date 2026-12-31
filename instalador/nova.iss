; Instalador de Nova AI. Antes: python scripts\construir_exe.py
; Se instala por usuario (sin permisos de administrador), en una carpeta donde
; Nova puede guardar config.json, datos e imágenes.

[Setup]
AppId={{7C0B1B9E-5B1E-4F3A-9E2B-6A1D4C2F8E31}
AppName=Nova AI
AppVersion=1.1.0
DefaultDirName={localappdata}\Programs\Nova AI
DefaultGroupName=Nova AI
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=NovaAI-Instalar
SetupIconFile=..\build\nova.ico
UninstallDisplayIcon={app}\NovaAI.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
AppMutex=NovaAI-instancia

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[Files]
Source: "..\dist\NovaAI\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Nova AI"; Filename: "{app}\NovaAI.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\Nova AI - Diagnóstico"; Filename: "{app}\NovaAI.exe"; Parameters: "--diagnostico"; WorkingDir: "{app}"
Name: "{autodesktop}\Nova AI"; Filename: "{app}\NovaAI.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
; «Iniciar con Windows» lo activa Nova; al desinstalar se quita.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "NovaAI"; ValueType: none; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\NovaAI.exe"; Description: "{cm:LaunchProgram,Nova AI}"; Flags: nowait postinstall skipifsilent

[Code]
// Al desinstalar se pregunta si se borran también los datos. Por defecto se conservan.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    if MsgBox('¿Borrar también tu configuración, historial, chats, memoria, macros e imágenes de Nova AI?' + #13#10 + #13#10 +
              'Si pulsas No, se conservan para la próxima instalación.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(ExpandConstant('{app}\datos'), True, True, True);
      DelTree(ExpandConstant('{app}\imagenes'), True, True, True);
      DeleteFile(ExpandConstant('{app}\config.json'));
      RemoveDir(ExpandConstant('{app}'));
    end;
end;
