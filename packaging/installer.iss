[Setup]
AppId={{6F1C2B7A-5D3E-4B8A-9C41-0A1B2C3D4E5F}
AppName=CineVault
AppVersion=1.0.0
AppPublisher=CineVault
DefaultDirName={autopf}\CineVault
DefaultGroupName=CineVault
UninstallDisplayIcon={app}\CineVault.exe
SetupIconFile=cinevault.ico
OutputDir=..\dist
OutputBaseFilename=CineVault-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\CineVault\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\CineVault"; Filename: "{app}\CineVault.exe"
Name: "{autodesktop}\CineVault"; Filename: "{app}\CineVault.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CineVault.exe"; Description: "Launch CineVault"; Flags: nowait postinstall skipifsilent
