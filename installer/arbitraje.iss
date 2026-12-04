; Script de Inno Setup para Monitor de Arbitraje
; Compilar con: iscc /DMyAppVersion=1.2.0 installer\arbitraje.iss

#ifndef MyAppVersion
  #define MyAppVersion "1.2.0"
#endif

#define MyAppName "Monitor de Arbitraje"
#define MyAppPublisher "raikot365"
#define MyAppURL "https://github.com/raikot365/arbitraje"
#define MyAppExeName "arbitraje.exe"

[Setup]
; AppId fijo para que las actualizaciones sobrescriban la instalación previa limpiamente
AppId={{8E3C9F4B-7D1A-4E62-9B85-3A2C1F5E8D40}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Instalación por usuario por defecto (sin requerir UAC), permite elegir para todos los usuarios si se desea
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=MonitorDeArbitraje-Setup-{#MyAppVersion}
SetupIconFile=..\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Cierra la app automáticamente durante una actualización silenciosa y la relanza al terminar
CloseApplications=force
RestartApplications=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Empaqueta el directorio completo generado por PyInstaller (--onedir)
Source: "..\dist\arbitraje\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; En instalación interactiva ofrece ejecutar al finalizar
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
; En actualización silenciosa lanzada desde la app, relanza automáticamente la nueva versión
Filename: "{app}\{#MyAppExeName}"; Flags: nowait postinstall skipifnotsilent
