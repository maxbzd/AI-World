; Independent, per-user candidate. Build only with scripts/windows188/build.py.
#define Ver GetEnv("AIWORLD_VERSION")
#define Stage GetEnv("LAB188_STAGE")
#define Out GetEnv("LAB188_OUT")
#if (Ver == "") || (Stage == "") || (Out == "")
#error Missing isolated build parameters
#endif
[Setup]
AppId={{CA937DA2-163E-44D5-A008-3FC580B2BA67}
AppName=AI World Lab 188
AppVersion={#Ver}
VersionInfoVersion={#Ver}
DefaultDirName={localappdata}\Programs\AI World Lab 188
DefaultGroupName=AI World Lab 188
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
OutputDir={#Out}
OutputBaseFilename=AIWorld-Lab188-Setup
SetupIconFile=..\app\assets\icon.ico
UninstallDisplayIcon={app}\AIWorld-Lab188.exe
CloseApplications=no
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
[INI]
Filename: "{app}\Lab188Identity.ini"; Section: "identity"; Key: "app"; String: "AIWorld-Lab188-CA937DA2"; Flags: uninsdeleteentry uninsdeletesectionifempty
[Icons]
Name: "{userprograms}\AI World Lab 188"; Filename: "{app}\AIWorld-Lab188.exe"
[UninstallDelete]
Type: files; Name: "{app}\Lab188Identity.ini"
[Code]
function GetFileAttributesW(path: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function IsReparsePoint(path: String): Boolean;
begin
  Result := DirExists(path) and ((GetFileAttributesW(path) and $400) <> 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var dest, fixedDir: String;
begin
  dest := ExpandFileName(WizardDirValue);
  fixedDir := ExpandFileName(ExpandConstant('{localappdata}\Programs\AI World Lab 188'));
  Result := '';
  if CompareText(dest, fixedDir) <> 0 then
    Result := 'Lab 188 only installs in its own fixed directory.'
  else if IsReparsePoint(dest) or IsReparsePoint(ExtractFileDir(dest)) then
    Result := 'Lab 188 refuses a redirected application directory.'
  else if DirExists(dest) and
    ((GetIniString('identity', 'app', '', dest + '\Lab188Identity.ini') <> 'AIWorld-Lab188-CA937DA2') or
     (not FileExists(dest + '\unins000.exe'))) then
    Result := 'Lab 188 refuses an unmanaged existing directory.';
end;
