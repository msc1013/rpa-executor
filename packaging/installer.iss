; RPA执行器 Inno Setup 安装脚本
; 按用户安装（免管理员）：默认 {localappdata}\Programs\RPA执行器
; 数据统一写入 {app}\data，卸载时一并删除（卸载即失效激活）

#define MyAppName "RPA执行器"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "RPA执行器"
#define MyAppExeName "RPA执行器.exe"

[Setup]
AppId={{8E3F1C2A-7B5D-4E9F-A1C3-6D2B9E4F7A10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\RPA执行器
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=output\installer
OutputBaseFilename=RPA执行器-Setup-{#MyAppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/fast
SolidCompression=no
LZMAUseSeparateProcess=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[InstallDelete]
; 更新安装前先删除旧前端产物，避免旧 hash 资源残留
Type: filesandordirs; Name: "{app}\resources\web"

[Files]
Source: "output\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\data"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\resources"
Type: filesandordirs; Name: "{app}\webview"
Type: filesandordirs; Name: "{app}\tools"

[Code]
// 卸载前尽量结束正在运行的执行器进程，避免文件占用导致残留
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    Exec('taskkill.exe', '/F /IM "RPA执行器.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  end;
end;