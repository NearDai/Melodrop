; ตัวติดตั้ง Melodrop (สร้างจาก build_setup.py ซึ่งส่งค่า Staging / OutDir / Icon มาให้)
#define AppName "Melodrop"
#define AppVersion "1.2.1"

[Setup]
AppId={{6B3F2A8E-4C1D-4E7A-9B2F-8D5E1C7A3F90}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppName}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; ติดตั้งให้ผู้ใช้คนเดียว ไม่ต้องใช้สิทธิ์แอดมิน และโปรแกรมเขียนไฟล์ในโฟลเดอร์ตัวเองได้ (ตั้งค่า โมเดล ชุด AI เพิ่ม)
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutDir}
OutputBaseFilename=Melodrop-Setup
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\Melodrop.exe
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#Staging}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\Melodrop.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Melodrop.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Melodrop.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; ลบของที่โปรแกรมสร้างทีหลังด้วย (ชุด AI เพิ่ม โมเดลที่โหลด การตั้งค่า) ไฟล์เพลงที่บันทึกไว้ใน Downloads ไม่ถูกลบ
Type: filesandordirs; Name: "{app}"
