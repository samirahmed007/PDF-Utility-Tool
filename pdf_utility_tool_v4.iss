; ============================================================================
; PDF Utility Tool Installer Script
; Target: PyInstaller --onedir output (v6+)
; Structure: ./dist/pdf_utility_tool/{exe + _internal/}
; ============================================================================

#define MyAppName "PDF Utility Tool"
#define MyAppVersion "4.2.0"
#define MyAppPublisher "Samir Uddin Ahmed"
#define MyAppExeName "pdf_utility_tool.exe"
#define ProjectRoot "."

[Setup]
; Unique AppId (generate your own via Tools > Generate GUID in Inno Setup Compiler)
AppId={{8F3A9C1D-5E2B-4A8F-9C3D-1E2F3A4B5C6D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#ProjectRoot}\install_setup
OutputBaseFilename=PDF_Utility_Tool_v{#MyAppVersion}_Setup
SetupIconFile={#ProjectRoot}\utility_files\pdf_utility_tool.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
RestartIfNeededByRun=yes
UsePreviousAppDir=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; 1. Copy the main executable
Source: "{#ProjectRoot}\dist\pdf_utility_tool\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
; 2. Copy ALL dependencies (_internal folder, DLLs, etc.) recursively
Source: "{#ProjectRoot}\dist\pdf_utility_tool\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 3. Bundle Tesseract Installer (Place tesseract_installer.exe in ./tools/)
Source: "{#ProjectRoot}\tools\tesseract_installer.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Install Tesseract OCR silently (only if not already installed) - ALL PARAMETERS MUST BE ON ONE LINE
Filename: "{tmp}\tesseract_installer.exe"; Parameters: "/VERYSILENT /NORESTART /LANG=english /COMPONENTS=""main,tessdata,tessdata_eng"" /DIR=""{pf64}\Tesseract-OCR"""; StatusMsg: "Installing required Tesseract-OCR engine (this may take a moment)..."; Flags: waituntilterminated; Check: TesseractNeedsInstall

; Launch the application after installation - ALL PARAMETERS MUST BE ON ONE LINE
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  g_TesseractNeedsInstall: Boolean;

function TesseractNeedsInstall(): Boolean;
begin
  Result := g_TesseractNeedsInstall;
end;

function IsTesseractInstalled(): Boolean;
begin
  // Check Registry
  if RegKeyExists(HKEY_LOCAL_MACHINE, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Tesseract OCR_is1') or
     RegKeyExists(HKEY_CURRENT_USER, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Tesseract OCR_is1') then
  begin
    Log('Tesseract found via Registry key. Installation will be skipped.');
    Result := True;
    Exit;
  end;
  // Check default installation paths
  if FileExists(ExpandConstant('{pf64}\Tesseract-OCR\tesseract.exe')) or
     FileExists(ExpandConstant('{pf32}\Tesseract-OCR\tesseract.exe')) then
  begin
    Log('Tesseract.exe found in default location. Installation will be skipped.');
    Result := True;
    Exit;
  end;
  Log('Tesseract not found. Scheduling for installation.');
  Result := False;
end;

function InitializeSetup(): Boolean;
begin
  if IsTesseractInstalled() then
    g_TesseractNeedsInstall := False
  else
    g_TesseractNeedsInstall := True;
  Result := True;
end;

function IsWin7(): Boolean;
var
  Version: TWindowsVersion;
begin
  GetWindowsVersionEx(Version);
  Result := (Version.Major = 6) and (Version.Minor = 1);
end;

function NeedRestart(): Boolean;
begin
  Result := RegKeyExists(HKEY_LOCAL_MACHINE, 'SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ErrorCode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    if NeedRestart() then
    begin
      if MsgBox('A system restart is required to complete the installation. Would you like to restart now?', mbConfirmation, MB_YESNO) = IDYES then
      begin
        WizardForm.TasksList.Checked[0] := False;
        Exec('shutdown.exe', '/r /t 0', '', SW_HIDE, ewNoWait, ErrorCode);
        WizardForm.Close;
      end;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  AppConfigPath: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    // Optional: Clean up AppData cache if your app creates one
    AppConfigPath := ExpandConstant('{localappdata}\PdfUtilityTool');
    if DirExists(AppConfigPath) then
    begin
      Log('Removing user cache: ' + AppConfigPath);
      DelTree(AppConfigPath, True, True, True);
    end;
  end;
end;