param(
    [ValidateSet('Install','Remove','Launch','Check','PrepareSpotify')][string]$Action = 'Install',
    [string]$MusicRoot,
    [string]$DownloadRoot,
    [switch]$NoStartup,
    [string]$PreviewSpotifyVersion,
    [string]$SpotifyInstaller,
    [switch]$ConfirmSpotifyChange,
    [ValidateSet('Preserve','StarryNight','Original','Marketplace')][string]$Appearance = 'Preserve',
    [string]$Result
)

$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -eq 'Desktop') { $env:PSModulePath = Join-Path $PSHOME 'Modules' }
$runtime = Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi'
$installed = Join-Path $env:LOCALAPPDATA 'SpotLabs'
$source = Split-Path $PSScriptRoot -Parent
$manage = Join-Path $source 'Manage.ps1'
. (Join-Path $PSScriptRoot 'Host.ps1')
. (Join-Path $PSScriptRoot 'Dependencies.ps1')
. (Join-Path $PSScriptRoot 'Marketplace.ps1')
. (Join-Path $PSScriptRoot 'Runtime.ps1')
. (Join-Path $PSScriptRoot 'Downloader.ps1')
$spicetifyConfig = Get-SpotLabsSpicetifyDirectory
$compatibility = Get-Content -LiteralPath (Join-Path $source 'compatibility.json') -Raw | ConvertFrom-Json
$spotify = Find-SpotifyDesktop
$utf8 = New-Object Text.UTF8Encoding($false)

function Set-Result([string]$Message) {
    if ($Result) { [IO.File]::WriteAllText($Result, $Message, $utf8) }
}

if ($Action -eq 'Check') {
    try {
        if (![Environment]::Is64BitProcess) { throw 'SpotLabs requires a 64-bit Windows PowerShell process.' }
        Confirm-SpotifySignature $spotify
        $support = Get-SpotifyCompatibility $spotify $compatibility $PreviewSpotifyVersion
        if (([IO.DriveInfo]::new([IO.Path]::GetPathRoot($env:LOCALAPPDATA))).AvailableFreeSpace -lt 1GB) {
            throw 'Allow at least 1 GB of free space for the runtime and recovery resources.'
        }
        Set-Result $support.Message
        if ($support.State -eq 'preview-available') { exit 2 }
        if ($support.Supported) { exit 0 }
        exit 1
    } catch { Set-Result $_.Exception.Message; exit 1 }
}

if ($Action -eq 'PrepareSpotify') {
    try {
        if (!$ConfirmSpotifyChange) { throw 'An explicit confirmation is required before changing Spotify.' }
        & (Join-Path $PSScriptRoot 'Manage-Spotify.ps1') -Action Install -Installer $SpotifyInstaller -Consent
        Set-Result 'Compatible genuine Spotify is ready. Confirm the system check to continue setup.'
        exit 0
    } catch { Set-Result $_.Exception.Message; exit 1 }
}

if ($Action -eq 'Remove') {
    if (Test-Path -LiteralPath (Join-Path $env:APPDATA 'SpotLabs-Spotify-Recovery/update-lock.json')) {
        & (Join-Path $PSScriptRoot 'Manage-Spotify.ps1') Unlock -Consent | Out-Null
    }
    # Restore the original appearance selection without disturbing other preferences.
    $appearanceState = Join-Path $installed 'appearance-previous.json'
    $sp = Join-Path $runtime 'spicetify/spicetify.exe'
    if ((Test-Path -LiteralPath $appearanceState) -and (Test-Path -LiteralPath $sp)) {
        $settings = Get-Content -Raw -LiteralPath $appearanceState | ConvertFrom-Json
        $currentTheme = ((& $sp config current_theme) -join '').Trim()
        $applied = $settings.PSObject.Properties['spotlabs_applied_theme']
        if (($applied -and $currentTheme -eq [string]$applied.Value) -or (!$applied -and $currentTheme -in 'SpotLabs-StarryNight','')) {
            foreach ($property in $settings.PSObject.Properties) {
                if ($property.Name -eq 'spotlabs_applied_theme') { continue }
                if ($property.Name -eq 'marketplace') {
                    if ($property.Value) { & $sp config custom_apps marketplace }
                } else {
                    $value = [string]$property.Value
                    if (!$value -and $property.Name -in 'current_theme','color_scheme') { $value = 'clear-' }
                    & $sp config $property.Name $value
                }
                if ($LASTEXITCODE) { throw 'Spicetify appearance restoration failed.' }
            }
        }
    }
    & $manage Rollback -Packaged
    if (Test-Path -LiteralPath $appearanceState) { Remove-Item -LiteralPath $appearanceState }
    return
}
if ($Action -eq 'Launch') {
    try { & $manage Launch } catch {
        try { Confirm-SpotifySignature $spotify; Start-Process -FilePath $spotify.FullName } catch {}
        Add-Type -AssemblyName System.Windows.Forms
        [Windows.Forms.MessageBox]::Show($_.Exception.Message, 'SpotLabs') | Out-Null
    }
    return
}

$ownerSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$lock = [Threading.Mutex]::new($false, "Global\SpotLabsInstaller-$ownerSid")
$acquired = $false
$snapshots = @()
$started = $false
$oldBackendRunning = $false
$wasSpotifyOpen = $false
$backend = Join-Path $runtime 'bin/LocalHiFi.exe'
$logPath = Join-Path $runtime 'installer.log'
$transcript = $false
$previousTasks = @{}
$previousRun = @{}
$stamp = [guid]::NewGuid().ToString('N')
try {
    try { $acquired = $lock.WaitOne(0) } catch [Threading.AbandonedMutexException] { $acquired = $true }
    if (!$acquired) { throw 'Another SpotLabs installation is running.' }
    $Cache = (New-Item -ItemType Directory -Path (Join-Path $runtime 'downloads') -Force).FullName
    $null = Start-Transcript -LiteralPath $logPath -Append
    $transcript = $true
    $version = Test-SpotifyDesktop $spotify $compatibility $PreviewSpotifyVersion
    $preview = (Get-SpotifyCompatibility $spotify $compatibility $PreviewSpotifyVersion).State -eq 'preview-enabled'
    Write-Host "SpotLabs $($compatibility.release) on Windows $([Environment]::OSVersion.Version), Spotify $version, backend protocol $($compatibility.backendProtocol)."
    $bundle = Join-Path $Cache 'bundle'
    $spRuntime = Join-Path $Cache 'spicetify-runtime'
    $locked = Get-Content -LiteralPath (Join-Path $source 'dependencies.json') -Raw | ConvertFrom-Json
    Write-Host 'Preparing verified runtime dependencies.'
    Copy-NativeRuntime
    Copy-Item -LiteralPath (Join-Path $source 'bin/LocalHiFi.exe') -Destination $bundle -Force
    Test-SpotLabsRuntime $bundle
    Write-Host 'Verified Windows x64 executable and DLL headers.'
    $marketplace = Join-Path $spicetifyConfig 'CustomApps/marketplace'
    $marketplaceSource = $marketplace
    if (!(Test-SpotLabsMarketplace $marketplace)) {
        $marketplaceSource = Join-Path (Get-BuildInput 'marketplace' 'marketplace-dist/manifest.json') 'marketplace-dist'
    }
    Confirm-SpotLabsMarketplace $marketplaceSource
    $marketplaceTheme = Join-Path $spicetifyConfig 'Themes/marketplace'
    $marketplacePalette = $null
    if (!(Test-Path -LiteralPath $marketplaceTheme)) {
        $marketplacePalette = Join-Path $Cache 'marketplace-color.ini'
        Get-PinnedFile $locked.marketplacePalette.url $locked.marketplacePalette.sha256 $marketplacePalette
    }
    if ($preview) {
        . (Join-Path $PSScriptRoot 'Preview.ps1')
        $evidence = Test-SpotLabsPreview -Spicetify (Join-Path $spRuntime 'spicetify.exe') -SpotifyDirectory $spotify.DirectoryName -Client (Join-Path $source 'client') -BackupRoot (Join-Path $runtime "backup/spotify-$version-original") -MarketplaceSource $marketplaceSource
        if ($evidence.spotifyVersion -cne $version -or $evidence.spicetify -cne $compatibility.spicetify) {
            throw 'The installed versions changed during the isolated preview check.'
        }
        Write-Host 'The isolated Spotify check registered both SpotLabs and Marketplace.'
    }
    if ($Appearance -eq 'StarryNight') {
        $theme = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'appearance.json') -Raw | ConvertFrom-Json
        $preset = (New-Item -ItemType Directory -Force (Join-Path $Cache 'starrynight')).FullName
        foreach ($entry in $theme.files.PSObject.Properties) {
            Get-PinnedFile "https://raw.githubusercontent.com/spicetify/spicetify-themes/$($theme.revision)/StarryNight/$($entry.Name)" $entry.Value (Join-Path $preset $entry.Name)
        }
    }
    Write-Host 'Backing up Spotify resources and existing integration.'
    $backup = (New-Item -ItemType Directory -Force (Join-Path $runtime "backup/setup-$stamp")).FullName
    $paths = [ordered]@{
        apps = (Join-Path $spotify.Directory 'Apps')
        spicetifyConfig = (Join-Path $spicetifyConfig 'config-xpui.ini')
        spicetifyBackup = (Join-Path $spicetifyConfig 'Backup')
        spicetifyExtracted = (Join-Path $spicetifyConfig 'Extracted')
        localApp = (Join-Path $spicetifyConfig 'CustomApps/local-hifi')
        preset = (Join-Path $spicetifyConfig 'Themes/SpotLabs-StarryNight')
        native = (Join-Path $runtime 'bin')
        cli = (Join-Path $runtime 'spicetify')
        settings = (Join-Path $runtime 'config.json')
        downloaderCode = (Join-Path $runtime 'downloader-app')
        libraryRoots = (Join-Path $runtime 'library-roots.json')
        conflictTool = (Join-Path $runtime 'extension-conflicts.py')
        conflictCatalog = (Join-Path $runtime 'extension-conflicts-catalog.json')
        conflictReport = (Join-Path $runtime 'extension-conflicts.json')
        conflictBackups = (Join-Path $runtime 'extension-conflict-backups')
    }
    if ($marketplaceSource -ne $marketplace) { $paths.marketplace = $marketplace }
    if ($marketplacePalette) { $paths.marketplaceTheme = $marketplaceTheme }
    $oldBackendRunning = @(Get-Process LocalHiFi -ErrorAction SilentlyContinue | Where-Object Path -eq $backend).Count -gt 0
    $spotifyProcesses = @(Get-Process Spotify -ErrorAction SilentlyContinue | Where-Object Path -eq $spotify.FullName)
    $wasSpotifyOpen = $spotifyProcesses.Count -gt 0
    foreach ($task in Get-OwnedSpotLabsTasks $backend) {
        $previousTasks[$task.TaskName] = Export-ScheduledTask -TaskName $task.TaskName -TaskPath $task.TaskPath
    }
    if (!$NoStartup) {
        foreach ($name in $spotLabsRunNames) {
            $entry = Get-ItemProperty -LiteralPath $spotLabsRunKey -Name $name -ErrorAction SilentlyContinue
            if ($entry) { $previousRun[$name] = $entry.$name }
        }
    }
    foreach ($entry in $paths.GetEnumerator()) {
        $target = Join-Path $backup $entry.Key
        if (Test-Path -LiteralPath $entry.Value) {
            Copy-Item -LiteralPath $entry.Value -Destination $target -Recurse -Force
        }
        $snapshots += [pscustomobject]@{Path=$entry.Value; Backup=$target}
    }
    $null = New-Item -ItemType Directory -Force $installed
    $appearanceState = Join-Path $installed 'appearance-previous.json'
    $previous = $null
    if ($Appearance -ne 'Preserve' -and !(Test-Path -LiteralPath $appearanceState)) {
        $previous = [ordered]@{current_theme='';color_scheme='';inject_css='0';replace_colors='0';inject_theme_js='0';marketplace=$false}
        if (Test-Path -LiteralPath $paths.spicetifyConfig) {
            foreach ($line in Get-Content -LiteralPath $paths.spicetifyConfig) {
                if ($line -notmatch '^\s*(\w+)\s*=\s*(.*)$') { continue }
                if ($previous.Contains($Matches[1])) { $previous[$Matches[1]] = $Matches[2].Trim() }
                if ($Matches[1] -eq 'custom_apps') { $previous.marketplace = ($Matches[2] -split '\|') -contains 'marketplace' }
            }
        }
        $previous = [pscustomobject]$previous
    } elseif ($Appearance -ne 'Preserve') {
        $previous = Get-Content -LiteralPath $appearanceState -Raw | ConvertFrom-Json
    }
    if ($previous) {
        $appliedTheme = switch ($Appearance) {
            StarryNight { 'SpotLabs-StarryNight' }
            Marketplace { 'marketplace' }
            Original { '' }
        }
        $previous | Add-Member -NotePropertyName spotlabs_applied_theme -NotePropertyValue $appliedTheme -Force
    }
    $downloaderData = Join-Path $runtime 'download-manager'
    $downloaderSaves = Join-Path ([Environment]::GetFolderPath('MyMusic')) 'SpotLabs Downloads'
    if (Test-Path -LiteralPath $paths.settings) {
        $old = Get-Content -LiteralPath $paths.settings -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($old.Downloader.Saves -and [IO.Path]::IsPathRooted($old.Downloader.Saves)) { $downloaderSaves = $old.Downloader.Saves }
    }
    if ($DownloadRoot) { $downloaderSaves = $DownloadRoot }
    if (![IO.Path]::IsPathRooted($downloaderSaves)) { throw 'Choose an absolute downloads folder.' }
    $downloaderSaves = [IO.Path]::GetFullPath($downloaderSaves)
    $runtimePrefix = $runtime.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    if ($downloaderSaves -eq $runtime -or $downloaderSaves.StartsWith($runtimePrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose a downloads folder outside the SpotLabs runtime.'
    }
    Initialize-SpotLabsDownloader $Cache $downloaderData $bundle
    $null = New-Item -ItemType Directory -Path $downloaderSaves -Force
    if ((Get-Item -LiteralPath $downloaderSaves).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Choose an ordinary folder for downloads.'
    }
    $downloader = @{
        Python = (Join-Path $downloaderData 'bin/python/python.exe')
        Worker = (Join-Path $paths.downloaderCode 'scripts/worker.py')
        Data = $downloaderData
        Saves = $downloaderSaves
    }
    $current = Get-Item -LiteralPath $spotify.FullName
    if ((Test-SpotifyDesktop $current $compatibility $PreviewSpotifyVersion) -cne $version) {
        throw 'Spotify changed during preparation. Run the installer again.'
    }
    $started = $true
    $null = New-Item -ItemType Directory -Path $paths.downloaderCode -Force
    Copy-Item -LiteralPath (Join-Path $source 'downloader/scripts') -Destination $paths.downloaderCode -Recurse -Force
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'extension-conflicts.py') -Destination $paths.conflictTool -Force
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'extension-conflicts-catalog.json') -Destination $paths.conflictCatalog -Force
    if ($spotifyProcesses) { $spotifyProcesses | Stop-Process -ErrorAction Stop; $spotifyProcesses | Wait-Process -Timeout 8 -ErrorAction SilentlyContinue }
    Write-Host 'Installing SpotLabs and validating the backend and client integration.'
    & $manage Install -BuildCache $Cache -MusicRoot $MusicRoot -Appearance $Appearance -Packaged -Downloader $downloader -PreviewSpotifyVersion $PreviewSpotifyVersion -NoStartup:$NoStartup -MarketplaceSource $marketplaceSource -MarketplacePalette $marketplacePalette
    if ($previous) { [IO.File]::WriteAllText($appearanceState, ($previous | ConvertTo-Json), $utf8) }
    Set-Result "SpotLabs $($compatibility.release) installed on Spotify $version. Backend and route checks passed."
} catch {
    $reason = $_.Exception.Message
    if ($started) {
        try {
            Write-Host 'Restoring the previous Spotify resources and SpotLabs settings.'
            & $manage Stop
            foreach ($entry in $snapshots) {
                if (Test-Path -LiteralPath $entry.Path) {
                    Move-Item -LiteralPath $entry.Path -Destination "$($entry.Path).spotlabs-failed-$stamp"
                }
                if (Test-Path -LiteralPath $entry.Backup) {
                    Copy-Item -LiteralPath $entry.Backup -Destination $entry.Path -Recurse -Force
                }
            }
            foreach ($name in $previousTasks.Keys) {
                if (!(Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue)) {
                    Register-ScheduledTask -TaskName $name -TaskPath '\' -Xml $previousTasks[$name] | Out-Null
                }
            }
            if (!$NoStartup) {
                foreach ($name in $spotLabsRunNames) {
                    if ($previousRun.ContainsKey($name)) {
                        New-ItemProperty -LiteralPath $spotLabsRunKey -Name $name -Value $previousRun[$name] -PropertyType String -Force | Out-Null
                    } else {
                        Remove-OwnedSpotLabsRunEntries $backend @($name)
                    }
                }
            }
            if ($oldBackendRunning) { Start-Process -FilePath $backend -WorkingDirectory (Split-Path $backend -Parent) -WindowStyle Hidden }
            if ($wasSpotifyOpen) { Start-Process -FilePath $spotify.FullName }
        } catch { $reason += "`r`nRecovery requires the saved snapshot at $backup. $($_.Exception.Message)" }
    }
    if ($transcript) { $reason += [Environment]::NewLine + "Installer log: $logPath" }
    Set-Result $reason
    Write-Error $reason -ErrorAction Continue
    exit 1
} finally {
    if ($transcript) { $null = Stop-Transcript }
    if ($acquired) { $lock.ReleaseMutex() }
    $lock.Dispose()
}
