#ifndef Payload
  #error Supply the prepared payload directory.
#endif
#ifndef PreviewSpotifyVersion
  #define PreviewSpotifyVersion ""
#endif

[Setup]
AppId={{58698A23-59F0-4A1C-B2CB-F127FA47B5BE}
AppName=SpotLabs
AppVersion={#ProductVersion}
AppVerName=SpotLabs {#ProductVersion}
AppPublisher=SpotLabs
AppComments=Beyond streaming.
VersionInfoVersion={#WindowsVersion}
VersionInfoProductName=SpotLabs
VersionInfoDescription=SpotLabs {#ProductVersion} Setup
DefaultDirName={localappdata}\SpotLabs
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputPath}
OutputBaseFilename=SpotLabs-{#ProductVersion}
SetupIconFile={#Artwork}\spotlabs.ico
WizardImageFile={#Artwork}\wizard.bmp
WizardSmallImageFile={#Artwork}\header.bmp
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\assets\spotlabs.ico
SetupLogging=yes
CloseApplications=no

[Files]
Source: "{#PayloadZip}"; DestDir: "{tmp}"; Flags: dontcopy
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\SpotLabs"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\packaging\Start-SpotLabs.vbs"""; IconFilename: "{app}\assets\spotlabs.ico"; Comment: "Open Spotify with SpotLabs"

[Run]
Filename: "{sys}\wscript.exe"; Parameters: """{app}\packaging\Start-SpotLabs.vbs"""; Description: "Open SpotLabs"; Flags: postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File ""{app}\packaging\Install-SpotLabs.ps1"" -Action Remove"; Flags: runhidden; RunOnceId: "RemoveSpotLabs"

[Code]
var
  CheckPage: TOutputMsgWizardPage;
  PreviewConsent: TNewCheckBox;
  PrepareSpotify: TNewButton;
  SpotifyInstaller: String;
  PreviewAvailable: Boolean;
  CheckPassed: Boolean;
  MusicPage: TInputDirWizardPage;
  DownloadPage: TInputDirWizardPage;
  AppearancePage: TInputOptionWizardPage;
  ExistingPage: TInputOptionWizardPage;
  Staged: Boolean;

function PowerShell: String;
begin
  Result := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
end;

function ExistingInstall: Boolean;
begin
  Result := FileExists(ExpandConstant('{localappdata}\SpotLabs\packaging\Install-SpotLabs.ps1'));
end;

function SelectedAppearance: String;
begin
  case AppearancePage.SelectedValueIndex of
    0: Result := 'Preserve';
    1: Result := 'StarryNight';
    3: Result := 'Marketplace';
    else Result := 'Original';
  end;
end;

function StagePayload: Boolean;
var Code: Integer; Folder, Archive, Args: String;
begin
  Result := Staged;
  if Staged then Exit;
  ExtractTemporaryFile('SpotLabs-payload.zip');
  Archive := ExpandConstant('{tmp}\SpotLabs-payload.zip');
  Folder := ExpandConstant('{tmp}\SpotLabs-payload');
  if not ForceDirectories(Folder) then Exit;
  Args := '-xf ' + AddQuotes(Archive) + ' -C ' + AddQuotes(Folder);
  if Exec(ExpandConstant('{sys}\tar.exe'), Args, '', SW_HIDE, ewWaitUntilTerminated, Code) then begin
    Log('Payload extraction exit code: ' + IntToStr(Code));
    if Code = 0 then
      Staged := FileExists(Folder + '\packaging\Install-SpotLabs.ps1');
  end else
    Log('Windows tar.exe could not be launched.');
  Result := Staged;
end;

function PreviewRequested: Boolean;
begin
  Result := ('{#PreviewSpotifyVersion}' <> '') and
    (ExpandConstant('{param:PreviewSpotifyVersion|}') = '{#PreviewSpotifyVersion}');
end;

function InvokeManager(Mode: String; var Status: String): Boolean;
var Code: Integer; Script, StatusFile, Args, MusicRoot, DownloadRoot: String; Raw: AnsiString;
begin
  Result := False;
  Status := 'The bundled installation files could not be opened.';
  if not StagePayload then Exit;
  Script := ExpandConstant('{tmp}\SpotLabs-payload\packaging\Install-SpotLabs.ps1');
  StatusFile := ExpandConstant('{tmp}\spotlabs-result.txt');
  DeleteFile(StatusFile);
  Args := '-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File ' + AddQuotes(Script) +
    ' -Action ' + Mode + ' -Result ' + AddQuotes(StatusFile);
  if Mode = 'PrepareSpotify' then begin
    Args := Args + ' -ConfirmSpotifyChange';
    if SpotifyInstaller <> '' then Args := Args + ' -SpotifyInstaller ' + AddQuotes(SpotifyInstaller);
  end;
  if Mode = 'Install' then begin
    MusicRoot := MusicPage.Values[0];
    if (Length(MusicRoot) > 0) and (MusicRoot[Length(MusicRoot)] = '\') then
      MusicRoot := MusicRoot + '.';
    DownloadRoot := DownloadPage.Values[0];
    if (Length(DownloadRoot) > 0) and (DownloadRoot[Length(DownloadRoot)] = '\') then
      DownloadRoot := DownloadRoot + '.';
    Args := Args + ' -MusicRoot ' + AddQuotes(MusicRoot) +
      ' -DownloadRoot ' + AddQuotes(DownloadRoot) + ' -Appearance ' + SelectedAppearance;
    if PreviewRequested or (PreviewAvailable and PreviewConsent.Checked) then
      Args := Args + ' -PreviewSpotifyVersion ' + AddQuotes('{#PreviewSpotifyVersion}');
  end;
  Log('SpotLabs stage: ' + Mode);
  Status := 'PowerShell could not finish the requested stage.';
  if Exec(PowerShell, Args, '', SW_HIDE, ewWaitUntilTerminated, Code) then begin
    Log('SpotLabs ' + Mode + ' exit code: ' + IntToStr(Code));
    Result := Code = 0;
    if Mode = 'Check' then
      PreviewAvailable := (Code = 2) and ('{#PreviewSpotifyVersion}' <> '');
    if LoadStringFromFile(StatusFile, Raw) then begin
      Status := UTF8Decode(Raw);
      Log(Status);
    end;
  end;
end;

procedure UpdateCheckNavigation(Sender: TObject);
begin
  if WizardForm.CurPageID = CheckPage.ID then
    WizardForm.NextButton.Enabled := CheckPassed or (PreviewAvailable and PreviewConsent.Checked);
end;

procedure RefreshSystemCheck;
var Status: String;
begin
  WizardForm.NextButton.Enabled := False;
  PreviewAvailable := False;
  CheckPassed := InvokeManager('Check', Status);
  CheckPage.MsgLabel.Caption := Status;
  PreviewConsent.Visible := PreviewAvailable;
  PrepareSpotify.Visible := not CheckPassed and not WizardSilent;
  if PreviewAvailable and PreviewRequested then PreviewConsent.Checked := True;
  if not PreviewAvailable then PreviewConsent.Checked := False;
  UpdateCheckNavigation(PreviewConsent);
end;

procedure PrepareSpotifyClick(Sender: TObject);
var Choice: Integer; Status: String;
begin
  Choice := MsgBox('SpotLabs can prepare the approved genuine Spotify build after backing up the per-user installation. Close Spotify first.' + #13#10#13#10 +
    'Choose Yes to try the verified download, or No to select a genuine signed Spotify installer you already have.', mbConfirmation, MB_YESNOCANCEL);
  if Choice = IDCANCEL then Exit;
  SpotifyInstaller := '';
  if (Choice = IDNO) and not GetOpenFileName('Choose the signed Spotify installer', SpotifyInstaller, '',
     'Spotify installer (*.exe)|*.exe', 'exe') then Exit;
  PrepareSpotify.Enabled := False;
  try
    if InvokeManager('PrepareSpotify', Status) then RefreshSystemCheck
    else MsgBox(Status, mbError, MB_OK);
  finally
    PrepareSpotify.Enabled := True;
  end;
end;

procedure InitializeWizard;
var SavedRoot, SavedDownloads, MusicKnownFolder, RequestedAppearance: String;
begin
  ExistingPage := CreateInputOptionPage(wpWelcome, 'SpotLabs is already installed', 'Choose a maintenance option.',
    'The setup file can repair or reconfigure your installation.', True, False);
  ExistingPage.Add('Repair or reconfigure');
  ExistingPage.Add('Open SpotLabs');
  ExistingPage.Add('Uninstall SpotLabs');
  ExistingPage.SelectedValueIndex := 0;
  CheckPage := CreateOutputMsgPage(ExistingPage.ID, 'System check', 'Checking Windows and Spotify Desktop.',
    'Setup will validate the installed Spotify build before proceeding.');
  CheckPage.MsgLabel.AutoSize := False;
  CheckPage.MsgLabel.Width := CheckPage.SurfaceWidth;
  CheckPage.MsgLabel.Height := ScaleY(82);
  CheckPage.MsgLabel.WordWrap := True;
  PreviewConsent := TNewCheckBox.Create(WizardForm);
  PreviewConsent.Parent := CheckPage.Surface;
  PreviewConsent.Left := 0;
  PreviewConsent.Top := ScaleY(96);
  PreviewConsent.Width := CheckPage.SurfaceWidth;
  PreviewConsent.Height := ScaleY(24);
  PreviewConsent.Caption := 'Enable the SpotLabs preview for this Spotify version';
  PreviewConsent.OnClick := @UpdateCheckNavigation;
  PreviewConsent.Visible := False;
  PrepareSpotify := TNewButton.Create(WizardForm);
  PrepareSpotify.Parent := CheckPage.Surface;
  PrepareSpotify.Left := 0;
  PrepareSpotify.Top := ScaleY(133);
  PrepareSpotify.Width := ScaleX(156);
  PrepareSpotify.Height := ScaleY(23);
  PrepareSpotify.Caption := 'Prepare compatible Spotify';
  PrepareSpotify.OnClick := @PrepareSpotifyClick;
  PrepareSpotify.Visible := False;
  MusicPage := CreateInputDirPage(CheckPage.ID, 'Music library', 'Choose your local music folder.',
    'Each immediate subfolder becomes a playlist.', False, '');
  MusicPage.Add('Local music folder');
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders',
    'My Music', MusicKnownFolder) then MusicKnownFolder := ExpandConstant('{%USERPROFILE}\Music');
  SavedRoot := GetPreviousData('MusicRoot', AddBackslash(MusicKnownFolder) + 'Spotify');
  MusicPage.Values[0] := ExpandConstant('{param:MusicRoot|' + SavedRoot + '}');
  DownloadPage := CreateInputDirPage(MusicPage.ID, 'Downloads', 'Choose where SpotLabs saves downloaded music.',
    'Completed audio in this folder is available to the SpotLabs library.', False, '');
  DownloadPage.Add('Downloads folder');
  SavedDownloads := GetPreviousData('DownloadRoot', AddBackslash(MusicKnownFolder) + 'SpotLabs Downloads');
  DownloadPage.Values[0] := ExpandConstant('{param:DownloadRoot|' + SavedDownloads + '}');
  AppearancePage := CreateInputOptionPage(DownloadPage.ID, 'Appearance', 'Choose a Spotify appearance.',
    'The choice applies to your current Windows account.', True, False);
  AppearancePage.Add('Preserve existing customisations');
  AppearancePage.Add('StarryNight with the Base palette');
  AppearancePage.Add('Original Spotify appearance');
  AppearancePage.Add('Spicetify Marketplace themes');
  if ExistingInstall or FileExists(ExpandConstant('{userappdata}\spicetify\config-xpui.ini')) then
    AppearancePage.SelectedValueIndex := 0
  else
    AppearancePage.SelectedValueIndex := 1;
  RequestedAppearance := ExpandConstant('{param:Appearance|}');
  if CompareText(RequestedAppearance, 'Preserve') = 0 then AppearancePage.SelectedValueIndex := 0;
  if CompareText(RequestedAppearance, 'StarryNight') = 0 then AppearancePage.SelectedValueIndex := 1;
  if CompareText(RequestedAppearance, 'Original') = 0 then AppearancePage.SelectedValueIndex := 2;
  if CompareText(RequestedAppearance, 'Marketplace') = 0 then AppearancePage.SelectedValueIndex := 3;
  WizardForm.Caption := 'SpotLabs {#ProductVersion} Setup';
  WizardForm.WelcomeLabel2.Caption :=
    'Beyond streaming.' + #13#10#13#10 +
    'SpotLabs adds local playback, downloads and library tools to Spotify Desktop.' + #13#10#13#10 +
    'This installer is an unofficial integration for compatible Spotify installations.';
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = ExistingPage.ID) and not ExistingInstall;
end;

procedure CurPageChanged(PageID: Integer);
begin
  if PageID = CheckPage.ID then RefreshSystemCheck;
end;

function NextButtonClick(PageID: Integer): Boolean;
var Code: Integer; Removal, Status: String;
begin
  Result := True;
  if PageID = CheckPage.ID then begin
    if WizardSilent then begin
      PreviewAvailable := False;
      CheckPassed := InvokeManager('Check', Status);
      Result := CheckPassed or (PreviewAvailable and PreviewRequested);
    end else
      Result := CheckPassed or (PreviewAvailable and PreviewConsent.Checked);
  end;
  if (PageID = ExistingPage.ID) and (ExistingPage.SelectedValueIndex > 0) then begin
    Result := False;
    if ExistingPage.SelectedValueIndex = 1 then
      Exec(ExpandConstant('{sys}\wscript.exe'),
        AddQuotes(ExpandConstant('{app}\packaging\Start-SpotLabs.vbs')), '', SW_HIDE, ewNoWait, Code)
    else begin
      if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{58698A23-59F0-4A1C-B2CB-F127FA47B5BE}_is1',
        'UninstallString', Removal) then
        ShellExec('open', RemoveQuotes(Removal), '', '', SW_SHOW, ewNoWait, Code);
    end;
  end;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := 'Music folder' + NewLine + Space + MusicPage.Values[0] + NewLine + NewLine +
      'Downloads folder' + NewLine + Space + DownloadPage.Values[0] + NewLine + NewLine +
      'Appearance' + NewLine + Space + SelectedAppearance + NewLine + NewLine +
      'SpotLabs will back up Spotify resources, prepare pinned runtimes, and install for your Windows account.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Status: String;
begin
  WizardForm.PreparingLabel.Caption := 'Backing up Spotify, verifying dependencies, and applying SpotLabs…';
  if InvokeManager('Install', Status) then Result := ''
  else Result := Status;
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'MusicRoot', MusicPage.Values[0]);
  SetPreviousData(PreviousDataKey, 'DownloadRoot', DownloadPage.Values[0]);
end;
