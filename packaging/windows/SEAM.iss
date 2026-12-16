#define MyAppName "SEAM"
#define MyAppVersion "5.2.0"
#define MyAppPublisher "KAI"
#define MyAppExeName "SEAM.exe"

#ifndef SourceDir
  #define SourceDir "..\..\dist\SEAM"
#endif

[Setup]
AppId={{70D6B682-A69B-4CBE-9BF2-1CEB2C046AE4}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\SEAM
DefaultGroupName=SEAM
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\release
OutputBaseFilename=SEAM_v{#MyAppVersion}_Windows_x64_Setup
SetupIconFile=..\..\src\kai_bridge_inspection\qml\assets\KAI.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ChangesAssociations=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "launchstartup"; Description: "Start SEAM when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\SEAM"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\SEAM"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{userstartup}\SEAM"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: launchstartup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch SEAM"; Flags: nowait postinstall skipifsilent
