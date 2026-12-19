; Inno Setup script - optional Windows installer around the portable folder.
#define AppVersion GetEnv("APP_VERSION")
#if AppVersion == ""
  #define AppVersion "0.2.1"
#endif

[Setup]
AppName=MapsMonitoring Pro
AppVersion={#AppVersion}
AppPublisher=MapsMonitoring Pro
DefaultDirName={localappdata}\Programs\MapsMonitoringPro
DefaultGroupName=MapsMonitoring Pro
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=MapsMonitoringPro-{#AppVersion}-setup
SetupIconFile=icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "..\dist\MapsMonitoringPro\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\MapsMonitoring Pro"; Filename: "{app}\MapsMonitoringPro.exe"
Name: "{userdesktop}\MapsMonitoring Pro"; Filename: "{app}\MapsMonitoringPro.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Run]
Filename: "{app}\MapsMonitoringPro.exe"; Description: "Launch MapsMonitoring Pro"; Flags: nowait postinstall skipifsilent
