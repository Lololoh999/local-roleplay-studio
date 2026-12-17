; Optional Inno Setup script for building LocalRoleplayStudioSetup via ISCC
; Run `py build_launcher.py` first so `dist\LocalRoleplayLauncher` exists.

#define MyAppName "Local Roleplay Studio"
#define MyAppVersion "0.9.1"
#define MyAppExeName "LocalRoleplayLauncher.exe"

[Setup]
AppId={{8D6B4F6C-3A14-4C93-9A25-3F1D14D9B091}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\LocalRoleplayStudio
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=LocalRoleplayStudioSetup-Inno
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\LocalRoleplayLauncher\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
