; ============================================================
; 智能文案工作台 - Inno Setup 安装程序配置
; 版本: 2.4.0
; 用法: 从项目根目录运行 ISCC desktop\setup.iss
; ============================================================

#define MyAppName "智能文案工作台"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "CopywritingWorkstation"
#define MyAppExeName "智能文案工作台.exe"
#define MyAppCopyright "Copyright 2025"
#define MyAppDescription "全场景智能产品文案创作工作台"

; 项目根目录（.iss 在 desktop/ 子目录下，所以根目录是上级目录）
#define ProjectRoot ".."

[Setup]
; 应用基本信息
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com/copywriting-workstation
AppSupportURL=https://github.com/copywriting-workstation
AppCopyright={#MyAppCopyright}

; 安装目录
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}

; 输出配置（相对于 .iss 文件所在目录）
OutputDir=installer_output
OutputBaseFilename=智能文案工作台_v{#MyAppVersion}_Setup
SetupIconFile={#ProjectRoot}\desktop\app_icon.ico
Compression=lzma2/ultra64
SolidCompression=yes

; 权限与兼容性
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; 界面配置
WizardStyle=modern
WizardSizePercent=100
UninstallDisplayIcon={app}\{#MyAppExeName}

; 许可协议（可选，如果有的话）
; LicenseFile={#ProjectRoot}\LICENSE.txt

; 安装完成后不重启
RestartIfNeededByRun=no

; 允许在已安装时修改/修复
UsePreviousAppDir=yes
UsePreviousGroup=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加选项:"
Name: "startmenuicon"; Description: "创建开始菜单快捷方式"; GroupDescription: "附加选项:"

[Files]
; 复制 PyInstaller 打包后的整个目录
Source: "{#ProjectRoot}\dist\智能文案工作台\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; 桌面快捷方式
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\desktop\app_icon.ico"

; 开始菜单
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\desktop\app_icon.ico"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"

[Run]
; 安装完成后可选启动
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载时清理用户数据目录（可选）
Type: filesandordirs; Name: "{userappdata}\CopywritingWorkstation"

[Code]
// 卸载前确认是否删除用户数据
function InitializeUninstall(): Boolean;
var
  DataDir: string;
begin
  Result := True;
  DataDir := ExpandConstant('{userappdata}\CopywritingWorkstation');
  
  if DirExists(DataDir) then
  begin
    if MsgBox('是否同时删除用户数据（配置文件、上传文件、输出文件）？', mbConfirmation, MB_YESNO) = IDYES then
    begin
      DelTree(DataDir, True, True, True);
    end;
  end;
end;

// 卸载时关闭运行中的程序
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  RetCode: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // 尝试关闭可能还在运行的服务
    Exec('taskkill', '/f /im "智能文案工作台.exe"', '', SW_HIDE, ewWaitUntilTerminated, RetCode);
  end;
end;
