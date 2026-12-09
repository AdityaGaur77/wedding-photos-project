; Inno Setup 6 script. Built by scripts\build_windows.ps1 after PyInstaller.
[Setup]
AppName=ShaadiLens
AppVersion=1.2.0
AppPublisher=ShaadiLens
DefaultDirName={autopf}\ShaadiLens
DefaultGroupName=ShaadiLens
OutputDir=..\dist
OutputBaseFilename=ShaadiLens-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\ShaadiLens.exe
SetupIconFile=shaadilens.ico

[Files]
Source: "..\dist\ShaadiLens\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\ShaadiLens"; Filename: "{app}\ShaadiLens.exe"
Name: "{autodesktop}\ShaadiLens"; Filename: "{app}\ShaadiLens.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\ShaadiLens.exe"; Description: "Open ShaadiLens"; Flags: nowait postinstall skipifsilent

; Weddings live in %LOCALAPPDATA%\ShaadiLens\data and are kept on uninstall.
