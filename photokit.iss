[Setup]
AppName=PhotoKit
AppVersion=1.0
AppPublisher=sharmadghr
DefaultDirName={autopf}\PhotoKit
DefaultGroupName=PhotoKit
OutputDir=installer
OutputBaseFilename=PhotoKit_Setup
Compression=lzma2/fast
SolidCompression=no
DiskSpanning=no
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
[Files]
Source: "dist\PhotoKit\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{group}\PhotoKit"; Filename: "{app}\PhotoKit.exe"
Name: "{autodesktop}\PhotoKit"; Filename: "{app}\PhotoKit.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Run]
Filename: "{app}\PhotoKit.exe"; Description: "Launch PhotoKit"; Flags: nowait postinstall skipifsilent
