; Inno Setup script (https://jrsoftware.org/isinfo.php). Run build.bat first, then Compile this.
; Produces installer_output\FocusCamAI-Setup.exe
[Setup]
AppName=FocusCam AI
AppVersion=1.0
AppPublisher=FocusCam
DefaultDirName={autopf}\FocusCam AI
DefaultGroupName=FocusCam AI
OutputDir=installer_output
OutputBaseFilename=FocusCamAI-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\FocusCamAI.exe
; After you buy a code-signing certificate, add e.g.:
; SignTool=signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a $f

[Files]
Source: "dist\FocusCamAI\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\FocusCam AI"; Filename: "{app}\FocusCamAI.exe"
Name: "{autodesktop}\FocusCam AI"; Filename: "{app}\FocusCamAI.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\FocusCamAI.exe"; Description: "Launch FocusCam AI"; Flags: nowait postinstall skipifsilent
