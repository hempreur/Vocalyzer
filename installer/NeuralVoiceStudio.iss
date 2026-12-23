; Installateur Windows (Inno Setup 6, gratuit) : iscc installer\NeuralVoiceStudio.iss
; Embarque le code (quelques centaines de Ko) puis lance scripts\installer.ps1,
; qui telecharge Python, PyTorch et les modeles depuis leurs sources officielles.
#define Nom "Neural Voice Studio AI"
#define Version "0.2.0"
[Setup]
AppId={{7B2B0C1E-6E0B-4C57-9E0C-6D1E7F2A9C41}
AppName={#Nom}
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\NeuralVoiceStudio
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=NeuralVoiceStudio-Installation-{#Version}
Compression=lzma2
SolidCompression=yes
ExtraDiskSpaceRequired=11000000000
LicenseFile=..\LICENSE
SetupIconFile=..\vocalyzer\ui\images\icone.ico
UninstallDisplayIcon={app}\NeuralVoiceStudio.exe
[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
[Files]
Source: "..\vocalyzer\*"; DestDir: "{app}\vocalyzer"; Flags: recursesubdirs ignoreversion; Excludes: "__pycache__,*.pyc"
Source: "..\scripts\*"; DestDir: "{app}\scripts"; Flags: ignoreversion
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: recursesubdirs ignoreversion
Source: "..\NeuralVoiceStudio.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\*.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENCES_TIERCES.md"; DestDir: "{app}"; Flags: ignoreversion
[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\installer.ps1"""; StatusMsg: "Installation des composants (plusieurs Go)..."; Flags: waituntilterminated
Filename: "{app}\NeuralVoiceStudio.exe"; WorkingDir: "{app}"; Description: "Lancer {#Nom}"; Flags: postinstall nowait skipifsilent; Check: Pret
[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\desinstaller.ps1"" -Auto"; Flags: runhidden waituntilterminated; RunOnceId: "nettoyage"
[UninstallDelete]
Type: files; Name: "{app}\installation.log"
Type: filesandordirs; Name: "{app}\vocalyzer"
[Code]
function Pret: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\.venv\Scripts\pythonw.exe'));
end;
