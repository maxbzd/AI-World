; Установщик AI World (Inno Setup 6). Собирается в CI: iscc installer\AIWorld.iss
#define AppVer GetEnv("AIWORLD_VERSION")
#if AppVer == ""
  #define AppVer "0.2.0"
#endif

#define Preview GetEnv("AIWORLD_PREVIEW")
#if Preview == "1"
  #define Product "AI World Preview"
  #define FirstPort 8877
  #define LastPort 8887
#else
  #define Product "AI World"
  #define FirstPort 8787
  #define LastPort 8797
#endif

[Setup]
; Постоянный идентификатор: новая версия ставится поверх старой, как обновление.
#if Preview == "1"
AppId={{15969C8A-E201-4F60-9D99-00982B284075}
#else
AppId={{B6B4F7E2-5C3A-4F5D-9A0E-1A1D4E3C7A21}
#endif
AppName={#Product}
AppVersion={#AppVer}
VersionInfoVersion={#AppVer}
AppPublisher=AI World
AppPublisherURL=https://github.com/maxbzd/ai-world
DefaultDirName={autopf}\{#Product}
DefaultGroupName={#Product}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=AIWorld-Setup
SetupIconFile=..\app\assets\icon.ico
UninstallDisplayIcon={app}\AIWorld.exe
UninstallDisplayName={#Product}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
UsePreviousAppDir=yes

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\stage\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Product}"; Filename: "{app}\AIWorld.exe"
Name: "{autodesktop}\{#Product}"; Filename: "{app}\AIWorld.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AIWorld.exe"; Description: "Запустить AI World"; Flags: nowait postinstall skipifsilent

#if Preview != "1"
[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM AIWorld.exe"; Flags: runhidden skipifdoesntexist; RunOnceId: "StopAIWorld"

#endif

[Code]
// Перед установкой и удалением просим запущенную программу аккуратно закрыться
// (она сохранит миры), и только потом, если не вышло, завершаем её.
procedure AskRunningAppToQuit();
var
  port, code: Integer;
begin
  for port := {#FirstPort} to {#LastPort} do
    Exec(ExpandConstant('{sys}\curl.exe'),
      '-s -m 3 -X POST -H "X-AIWorld: 1" -H "Content-Type: application/json" -d "{\"force\":true}" http://127.0.0.1:' + IntToStr(port) + '/app/api/quit',
      '', SW_HIDE, ewWaitUntilTerminated, code);
  Sleep(900);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  code: Integer;
begin
  AskRunningAppToQuit();
#if Preview != "1"
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM AIWorld.exe', '', SW_HIDE, ewWaitUntilTerminated, code);
#endif
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  AskRunningAppToQuit();
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  dataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    dataDir := ExpandConstant('{userappdata}\{#Product}');
    if DirExists(dataDir) and (not UninstallSilent()) then
    begin
      if MsgBox('Удалить также ваши миры, настройки и выгрузки?' + #13#10 + #13#10 + dataDir + #13#10 + #13#10 +
                'Нажмите «Нет», если планируете установить программу снова: всё сохранится.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(dataDir, True, True, True);
    end;
  end;
end;
