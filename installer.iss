[Setup]
AppName=Auto Director
AppVersion=1.0
; installs for the current user: no admin needed, and settings can be saved
PrivilegesRequired=lowest
DefaultDirName={autopf}\Auto Director
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
; shows the instructions when installing finishes
InfoAfterFile=README.md
CloseApplications=yes
OutputDir=.
OutputBaseFilename=Auto Director Setup
UninstallDisplayIcon={app}\Auto Director.exe

[Files]
Source: "Auto Director.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "Flower and Flame.exe"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

Source: "THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Auto Director"; Filename: "{app}\Auto Director.exe"
Name: "{autodesktop}\Auto Director"; Filename: "{app}\Auto Director.exe"
Name: "{autoprograms}\Flower and Flame"; Filename: "{app}\Flower and Flame.exe"; Check: HasPodcast
Name: "{autodesktop}\Flower and Flame"; Filename: "{app}\Flower and Flame.exe"; Check: HasPodcast

[Run]
Filename: "{app}\Auto Director.exe"; Description: "Open Auto Director"; Flags: nowait postinstall skipifsilent

[Code]
function HasPodcast: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\Flower and Flame.exe'));
end;
