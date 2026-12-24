; HexVox — Inno Setup script
; Build the payload first:  powershell -ExecutionPolicy Bypass -File scripts\build.ps1
; Compile:  ISCC.exe installer\hexvox.iss

#define MyAppName "HexVox"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "local"
#define MyAppExeName "HexVox.exe"

[Setup]
AppId={{7E1A0C5D-6B2F-4C1E-9D3A-1B0A9F8E7D6C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=output
OutputBaseFilename=HexVox-Setup-{#MyAppVersion}
SetupIconFile=..\resources\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
CloseApplications=yes

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "Автозапуск при входе в Windows"; Flags: unchecked

[Files]
Source: "payload\app\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; GigaAM models -> %APPDATA%\hexvox\models (kept on uninstall; app re-downloads if missing)
Source: "payload\models\gigaam-multilingual\*"; DestDir: "{userappdata}\hexvox\models\gigaam-multilingual"; Flags: ignoreversion uninsneveruninstall skipifsourcedoesntexist; Components: models_multi
Source: "payload\models\gigaam-v3-ru\*"; DestDir: "{userappdata}\hexvox\models\gigaam-v3-ru"; Flags: ignoreversion uninsneveruninstall skipifsourcedoesntexist; Components: models_v3
; Punctuation models (ModernBERT int8 ONNX) -> %APPDATA%\hexvox\models\punct-*
Source: "payload\models\punct-mmbert-small\*"; DestDir: "{userappdata}\hexvox\models\punct-mmbert-small"; Flags: recursesubdirs createallsubdirs ignoreversion uninsneveruninstall skipifsourcedoesntexist; Components: punct_small
Source: "payload\models\punct-mmbert-base\*"; DestDir: "{userappdata}\hexvox\models\punct-mmbert-base"; Flags: recursesubdirs createallsubdirs ignoreversion uninsneveruninstall skipifsourcedoesntexist; Components: punct_base

[Components]
Name: "main"; Description: "HexVox (ядро приложения)"; Flags: fixed
Name: "models_multi"; Description: "Модель GigaAM Multilingual (RU + английские термины)"; Flags: checkablealone
Name: "models_v3"; Description: "Модель GigaAM v3 (только русский, точнее для RU)"; Flags: checkablealone
Name: "punct_small"; Description: "Пунктуация «Баланс» (small, ~300 MB, рекомендуемый уровень)"; Flags: checkablealone
Name: "punct_base"; Description: "Пунктуация «Максимум» (base, ~500 MB, точнее, но крупнее)"; Flags: checkablealone

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Настройки {#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--settings"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; optional autostart (the in-app checkbox manages the same value)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "HexVox"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

; Если модели не были включены в установщик, приложение скачает их само
; (двойной клик по трею -> СКАЧАТЬ МОДЕЛЬ).
