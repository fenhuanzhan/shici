#ifndef MyAppVersion
  #define MyAppVersion "1.5.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\拾词"
#endif
#ifndef RepoRoot
  #define RepoRoot ".."
#endif
#ifndef OutputDir
  #define OutputDir "..\release"
#endif
#ifndef OutputBaseFilename
  #define OutputBaseFilename "Shici-v1.5.0-windows-x64-setup"
#endif

[Setup]
AppId={{8F6C2B1E-4D7A-4A59-9F18-6E9C3A2D1B45}
AppName=拾词 (Shici)
AppVersion={#MyAppVersion}
AppVerName=拾词 {#MyAppVersion}
AppPublisher=Shici Contributors
AppPublisherURL=https://github.com/fenhuanzhan/shici
AppSupportURL=https://github.com/fenhuanzhan/shici/issues
DefaultDirName={autopf}\Shici
DefaultGroupName=拾词
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
CloseApplicationsFilter=拾词.exe
LicenseFile={#RepoRoot}\LICENSE
SetupIconFile={#RepoRoot}\assets\logo.ico
UninstallDisplayIcon={app}\拾词.exe
UninstallDisplayName=拾词 (Shici)
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseFilename}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式 (Create a desktop shortcut)"; GroupDescription: "附加选项 (Additional tasks):"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\拾词\拾词"; Filename: "{app}\拾词.exe"
Name: "{autoprograms}\拾词\卸载 拾词"; Filename: "{uninstallexe}"
Name: "{autodesktop}\拾词"; Filename: "{app}\拾词.exe"; Tasks: desktopicon

[Registry]
; 仅在卸载时清理开机自启项；安装时不强制开启自启，也不删除 %APPDATA%\Shici 用户词库
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Shici"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\拾词.exe"; Description: "立即启动拾词 (Launch Shici)"; Flags: nowait postinstall skipifsilent
