param(
    [ValidateSet('Install','Status','Repair','Start','Stop','Uninstall','Rollback','RestorePhase1','Launch')]
    [string]$Action = 'Status',
    [string]$MusicRoot,
    [string]$BuildCache = (Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/build-cache'),
    [string]$Phase1Snapshot,
    [string]$PreviewSpotifyVersion,
    [hashtable]$Downloader,
    [string]$MarketplaceSource,
    [string]$MarketplacePalette,
    [ValidateSet('Preserve','StarryNight','Original','Marketplace')][string]$Appearance = 'Preserve',
    [switch]$NoStartup,
    [switch]$Packaged
)
$ErrorActionPreference = 'Stop'
$base = Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi'
$bin = Join-Path $base 'bin'
$binary = Join-Path $bin 'LocalHiFi.exe'
$config = Join-Path $base 'config.json'
. (Join-Path $PSScriptRoot 'packaging/Host.ps1')
. (Join-Path $PSScriptRoot 'packaging/Dependencies.ps1')
. (Join-Path $PSScriptRoot 'packaging/Marketplace.ps1')
. (Join-Path $PSScriptRoot 'packaging/Runtime.ps1')
$compatibility = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'compatibility.json') -Raw | ConvertFrom-Json
$hostFile = Find-SpotifyDesktop
$spotify = if ($hostFile) { $hostFile.Directory.FullName } else { Join-Path $env:APPDATA 'Spotify' }
$spotifyExe = Join-Path $spotify 'Spotify.exe'
$spotifyApps = Join-Path $spotify 'Apps'
$spicetifyBase = Get-SpotLabsSpicetifyDirectory
$customApp = Join-Path $spicetifyBase 'CustomApps/local-hifi'
$spicetify = Join-Path $base 'spicetify/spicetify.exe'
$supportedSpotifyVersions = $compatibility.supportedSpotify
$packagedStartMenuLink = Join-Path ([Environment]::GetFolderPath('Programs')) 'SpotLabs.lnk'
$startMenuLink = Join-Path ([Environment]::GetFolderPath('Programs')) 'Spotify Local HiFi.lnk'
$utf8 = [Text.UTF8Encoding]::new($false)

function Invoke-Spicetify([string[]]$Arguments) {
    if ($Arguments -notcontains 'apply') {
        & $spicetify @Arguments
        if ($LASTEXITCODE) { throw "Spicetify command failed with exit code $LASTEXITCODE." }
        return
    }
    $apply = & {
        $ErrorActionPreference = 'Continue'
        $output = & $spicetify @Arguments 2>&1 | ForEach-Object { [string]$_ }
        @{Output=$output; ExitCode=$LASTEXITCODE}
    }
    if ($apply.ExitCode -ne 0 -or ($apply.Output -join [Environment]::NewLine) -match 'Spotify version mismatch|Cannot find symbol for Custom app') {
        throw 'Spicetify could not register custom apps with this Spotify build. Setup cannot safely apply SpotLabs.'
    }
    $apply.Output | Write-Host
}

function Set-LaunchShortcut([switch]$Remove) {
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($startMenuLink)
    if ((Test-Path -LiteralPath $startMenuLink) -and
        ($shortcut.TargetPath -ne $spicetify -or $shortcut.Arguments -ne 'auto')) {
        Write-Warning "An existing shortcut already uses $startMenuLink."
        return
    }
    if ($Remove) {
        if (Test-Path -LiteralPath $startMenuLink) { Remove-Item -LiteralPath $startMenuLink }
        return
    }
    $shortcut.TargetPath = $spicetify
    $shortcut.Arguments = 'auto'
    $shortcut.WorkingDirectory = Split-Path $spicetify -Parent
    $shortcut.IconLocation = "$spotifyExe,0"
    $shortcut.Description = 'Open Spotify with Local HiFi and reapply customizations after compatible updates.'
    $shortcut.WindowStyle = 7
    $shortcut.Save()
}

function Current-Backend {
    Get-Process -Name 'LocalHiFi' -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $binary }
}

function Stop-Local {
    Get-OwnedSpotLabsTasks $binary | Stop-ScheduledTask -ErrorAction SilentlyContinue
    $running = Current-Backend
    if ($running) {
        $running | Stop-Process
        $running | Wait-Process -Timeout 8 -ErrorAction SilentlyContinue
    }
}

function Start-Local {
    $running = Current-Backend | Select-Object -First 1
    if (!$running) {
        Test-SpotLabsRuntime $bin
        Write-Host 'Starting the audio backend directly in the current Windows account.'
        try { $running = Start-Process -FilePath $binary -WorkingDirectory $bin -WindowStyle Hidden -PassThru }
        catch { throw "Windows could not launch LocalHiFi.exe. $($_.Exception.Message)" }
    }
    $null = Wait-SpotLabsHealth $running $base $compatibility.backendVersion $compatibility.backendProtocol
}

function Register-Startup {
    $name = $spotLabsRunNames[0]
    $entry = Get-ItemProperty -LiteralPath $spotLabsRunKey -Name $name -ErrorAction SilentlyContinue
    if ($entry -and ([string]$entry.$name).Trim('"') -ne $binary) {
        throw 'An unrelated sign-in entry already uses the SpotLabs.LocalAudio name.'
    }
    if (!(Test-Path -LiteralPath $spotLabsRunKey)) { New-Item -Path $spotLabsRunKey -Force | Out-Null }
    New-ItemProperty -LiteralPath $spotLabsRunKey -Name $name -Value ('"' + $binary + '"') -PropertyType String -Force | Out-Null
    Remove-OwnedSpotLabsRunEntries $binary $spotLabsLegacyTaskNames
    Get-OwnedSpotLabsTasks $binary | Unregister-ScheduledTask -Confirm:$false -ErrorAction Continue
}

function Confirm-Host {
    return Test-SpotifyDesktop $hostFile $compatibility (Get-SpotLabsPreviewVersion)
}

function Get-SpotLabsPreviewVersion {
    if ($Action -eq 'Install') { return $PreviewSpotifyVersion }
    if (Test-Path -LiteralPath $config) {
        try { return (Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json).PreviewSpotifyVersion }
        catch { return '' }
    }
}

function Restore-BackupResources([string]$Version, [switch]$AuxiliaryOnly) {
    $backup = Join-Path $base "backup/spotify-$Version-original"
    $manifest = Join-Path $backup 'hashes.json'
    if (!(Test-Path -LiteralPath $manifest)) { return }
    $entries = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    foreach ($entry in $entries) {
        if ($entry.Name -notin 'xpui.spa','login.spa','native-licenses.html') { continue }
        if ($AuxiliaryOnly -and $entry.Name -ne 'native-licenses.html') { continue }
        $source = Join-Path $backup ('Apps/' + $entry.Name)
        if ((Get-SpotLabsHash $source) -ne $entry.Hash) { throw "Backup integrity check failed for $($entry.Name)." }
        $target = Join-Path $spotifyApps $entry.Name
        if (!(Test-Path -LiteralPath $target) -or (Get-SpotLabsHash $target) -ne $entry.Hash) {
            Copy-Item -LiteralPath $source -Destination $target -Force
        }
    }
}

function Set-Client([string]$ClientRoot = (Join-Path $PSScriptRoot 'client'), [switch]$NoRestart) {
    $version = Confirm-Host
    $backup = Join-Path $base "backup/spotify-$version-original"
    if (!(Test-Path -LiteralPath (Join-Path $backup 'Apps/xpui.spa'))) {
        if (!(Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui.spa'))) { throw 'A clean Spotify backup is needed before modifying an existing patch.' }
        New-Item -ItemType Directory -Force $backup | Out-Null
        Copy-Item -LiteralPath $spotifyApps -Destination $backup -Recurse
        $ini = Join-Path $spicetifyBase 'config-xpui.ini'
        if (Test-Path -LiteralPath $ini) { Copy-Item -LiteralPath $ini -Destination (Join-Path $backup 'spicetify-config.ini') }
        $hashes = Get-ChildItem -LiteralPath (Join-Path $backup 'Apps') -File |
            ForEach-Object { [pscustomobject]@{Hash=(Get-SpotLabsHash $_.FullName); Name=$_.Name} } | ConvertTo-Json
        [IO.File]::WriteAllText((Join-Path $backup 'hashes.json'),$hashes,$utf8)
    }
    New-Item -ItemType Directory -Force $customApp | Out-Null
    $client = $ClientRoot
    Copy-Item -LiteralPath (Join-Path $client 'manifest.json'),(Join-Path $client 'index.js'),(Join-Path $client 'style.css') -Destination $customApp -Force
    $settings = Get-Content -Raw -Encoding UTF8 -LiteralPath $config | ConvertFrom-Json
    $boot = [IO.File]::ReadAllText((Join-Path $client 'boot.js')).Replace('__BRIDGE_PORT__',[string]$settings.Port).Replace('__BRIDGE_TOKEN__',$settings.Token)
    $support = Get-SpotifyCompatibility $hostFile $compatibility (Get-SpotLabsPreviewVersion)
    $buildInfo = Join-Path $PSScriptRoot 'build-info.json'
    $build = if (Test-Path -LiteralPath $buildInfo -PathType Leaf) {
        $revision = (Get-Content -LiteralPath $buildInfo -Raw | ConvertFrom-Json).sourceRevision
        if ($revision -cmatch '^[a-f0-9]{40}$') { $revision.Substring(0, 12) }
    }
    $installation = [ordered]@{
        release = $compatibility.release
        preview = $compatibility.releaseVerified -ne $true
        platform = 'Windows x64'
        build = $build
        spotify = $version
        approvedSpotify = [string]$support.Approved
        spotifySupport = $support.Message
        spotifyType = Get-SpotifyInstallType $hostFile
        spicetify = ((& $spicetify -v) -join '').Trim()
        marketplace = if ($MarketplaceSource) { $compatibility.marketplace }
    } | ConvertTo-Json -Compress
    $boot = $boot.Replace('/* SpotLabs installation metadata */ null', $installation)
    if (Test-Path -LiteralPath (Join-Path $client 'shell.js')) {
        $shell = [IO.File]::ReadAllText((Join-Path $client 'shell.js'))
        $layout = Join-Path $client 'starry-night.css'
        if (Test-Path -LiteralPath $layout) {
            $css = ConvertTo-Json -InputObject ([IO.File]::ReadAllText($layout)) -Compress
            $shell = $shell.Replace('"__STARRY_NIGHT_LAYOUT__"', $css)
        }
        $boot += [Environment]::NewLine + $shell
    }
    [IO.File]::WriteAllText((Join-Path $customApp 'boot.js'),$boot,$utf8)
    if (!(Test-Path -LiteralPath (Join-Path $spicetifyBase 'config-xpui.ini'))) {
        Invoke-Spicetify @('config','disable_sentry','0','disable_ui_logging','0','remove_rtl_rule','0','home_config','0','experimental_features','0','replace_colors','0','inject_css','0','inject_theme_js','0')
    }
    Invoke-Spicetify @('config','spotify_path',$spotify)
    if ($MarketplaceSource) {
        Copy-SpotLabsMarketplace $MarketplaceSource $spicetifyBase $MarketplacePalette
        Invoke-Spicetify @('config','custom_apps','marketplace')
    }
    if ($Appearance -ne 'Preserve') {
        if ($Appearance -eq 'StarryNight') {
            $preset = Join-Path $spicetifyBase 'Themes/SpotLabs-StarryNight'
            $null = New-Item -ItemType Directory -Path $preset -Force
            Copy-Item -LiteralPath (Join-Path $BuildCache 'starrynight/color.ini'),(Join-Path $BuildCache 'starrynight/theme.js'),(Join-Path $BuildCache 'starrynight/user.css') -Destination $preset -Force
            Invoke-Spicetify @('config','current_theme','SpotLabs-StarryNight','color_scheme','Base','inject_css','1','replace_colors','1','inject_theme_js','1')
        } elseif ($Appearance -eq 'Marketplace') {
            Confirm-SpotLabsMarketplace (Join-Path $spicetifyBase 'CustomApps/marketplace')
            if (!(Test-Path -LiteralPath (Join-Path $spicetifyBase 'Themes/marketplace/color.ini') -PathType Leaf)) {
                throw 'The Spicetify Marketplace theme palette is missing.'
            }
            Invoke-Spicetify @('config','current_theme','marketplace','color_scheme','clear-','inject_css','1','replace_colors','1','inject_theme_js','0')
        } else {
            # The CLI treats a value ending in '-' as a clear operation.
            Invoke-Spicetify @('config','current_theme','clear-','color_scheme','clear-')
        }
    }
    Invoke-Spicetify @('config','custom_apps','local-hifi')
    $conflictPython = Join-Path $base 'download-manager/bin/python/python.exe'
    $conflictTool = Join-Path $base 'extension-conflicts.py'
    $conflictCatalog = Join-Path $base 'extension-conflicts-catalog.json'
    foreach ($file in $conflictPython,$conflictTool,$conflictCatalog) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw 'The installed Spicetify compatibility tool is incomplete. Repair SpotLabs from its setup package.' }
    }
    & $conflictPython -I -B $conflictTool reconcile --config (Join-Path $spicetifyBase 'config-xpui.ini') `
        --profile-root $spicetifyBase --backup-root (Join-Path $base 'extension-conflict-backups') `
        --report (Join-Path $base 'extension-conflicts.json') --catalog $conflictCatalog
    if ($LASTEXITCODE) { throw 'The Spicetify compatibility audit could not be safely completed.' }
    if (Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui.spa')) {
        Invoke-Spicetify @('-n','backup','apply')
    } else {
        Invoke-Spicetify @('-n','apply')
    }
    Restore-BackupResources -Version $version -AuxiliaryOnly
    if (!(Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui/spicetify-routes-local-hifi.js'))) { throw 'Spicetify did not publish the Local Music route.' }
    if ($MarketplaceSource -and (!(Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui/spicetify-routes-marketplace.js') -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui/extensions/marketplace/extension.js') -PathType Leaf))) {
        throw 'Spicetify did not publish the Marketplace route and extension.'
    }
    if (!$Packaged -and !$NoRestart) { Invoke-Spicetify @('restart') }
}

switch ($Action) {
    'Install' {
        $version = Confirm-Host
        if ($PreviewSpotifyVersion -and !$Packaged) {
            throw 'Use packaging/Install-SpotLabs.ps1 to install the preview with rollback protection.'
        }
        $previousSettings = $null
        if (Test-Path -LiteralPath $config) {
            try { $previousSettings = Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json }
            catch { Write-Warning 'The previous backend configuration could not be read.' }
        }
        if (!$MusicRoot) {
            $MusicRoot = $previousSettings.Root
            if (!$MusicRoot) { $MusicRoot = Join-Path ([Environment]::GetFolderPath('MyMusic')) 'Spotify' }
        }
        if (!(Test-Path -LiteralPath $MusicRoot)) { $null = New-Item -ItemType Directory -Path $MusicRoot -Force }
        $MusicRoot = (Resolve-Path -LiteralPath $MusicRoot).Path
        $musicDir = Get-Item -LiteralPath $MusicRoot
        if (!$musicDir.PSIsContainer -or ($musicDir.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'The music root must be an ordinary directory.' }
        $BuildCache = (Resolve-Path -LiteralPath $BuildCache).Path
        $bundle = Join-Path $BuildCache 'bundle'
        $spSource = Join-Path $BuildCache 'spicetify-runtime'
        Test-SpotLabsRuntime $bundle
        if (!(Test-Path -LiteralPath (Join-Path $spSource 'spicetify.exe'))) { throw 'The Spicetify release is missing from the build bundle.' }
        Stop-Local
        New-Item -ItemType Directory -Force -Path $bin, (Split-Path $spicetify -Parent) | Out-Null
        Copy-Item -Path (Join-Path $bundle '*') -Destination $bin -Force
        Copy-Item -Path (Join-Path $spSource '*') -Destination (Split-Path $spicetify -Parent) -Recurse -Force
        $token = $previousSettings.Token
        if ($token -cnotmatch '^[a-fA-F0-9]{64}$') {
            $bytes = New-Object byte[] 32
            $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
            try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
            $token = [BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
        }
        $settings = [ordered]@{ Root = $MusicRoot; Port = 0; Token = $token }
        if ((Get-SpotifyCompatibility $hostFile $compatibility $PreviewSpotifyVersion).State -eq 'preview-enabled') {
            $settings.PreviewSpotifyVersion = $version
        }
        if ($Downloader) { $settings.Downloader = $Downloader }
        elseif ($previousSettings.Downloader) { $settings.Downloader = $previousSettings.Downloader }
        [IO.File]::WriteAllText($config, ($settings | ConvertTo-Json -Compress), $utf8)
        Start-Local
        Set-Client
        if (!$NoStartup) { Register-Startup }
        if (!$Packaged) { Set-LaunchShortcut }
        Write-Host 'Authenticated backend verified.'
    }
    'Status' {
        $running = Current-Backend | Select-Object -First 1
        $support = Get-SpotifyCompatibility $hostFile $compatibility (Get-SpotLabsPreviewVersion)
        $signature = if ($hostFile) {
            try { Confirm-SpotifySignature $hostFile; 'Valid Spotify AB x64 executable' }
            catch { $_.Exception.Message }
        }
        [pscustomobject]@{
            Spotify = $(if(Test-Path -LiteralPath $spotifyExe){ (Get-Item -LiteralPath $spotifyExe).VersionInfo.ProductVersion })
            SpotifyInstallType = Get-SpotifyInstallType $hostFile
            SpotifySignature = $signature
            LatestApprovedSpotify = $support.Approved
            Spicetify = $(if(Test-Path -LiteralPath $spicetify){ & $spicetify -v })
            Client = Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui/spicetify-routes-local-hifi.js')
            StartMenuShortcut = (Test-Path -LiteralPath $packagedStartMenuLink) -or (Test-Path -LiteralPath $startMenuLink)
            Compatibility = $support.Message
            BackendPid = $running.Id
            Startup = [bool](Get-ItemProperty -LiteralPath $spotLabsRunKey -Name $spotLabsRunNames[0] -ErrorAction SilentlyContinue)
            Music = $(if(Test-Path -LiteralPath $config){ (Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json).Root })
        } | Format-List
        if ($running) {
            (Read-SpotLabsHealth $config $running.Id $compatibility.backendVersion $compatibility.backendProtocol).Health
        }
    }
    'Start' { Start-Local }
    'Stop' { Stop-Local }
    'Launch' {
        Confirm-SpotifySignature $hostFile
        $support = Get-SpotifyCompatibility $hostFile $compatibility (Get-SpotLabsPreviewVersion)
        if (!$support.Supported) {
            Write-Warning $support.Message
            Start-Process -FilePath $spotifyExe
            break
        }
        Start-Local
        $route = Join-Path $spotifyApps 'xpui/spicetify-routes-local-hifi.js'
        if ((Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui.spa')) -or !(Test-Path -LiteralPath $route)) {
            if (Get-Process -Name Spotify -ErrorAction SilentlyContinue | Where-Object Path -eq $spotifyExe) {
                throw 'Close Spotify Desktop before reopening SpotLabs to repair its integration.'
            }
            Set-Client -NoRestart
        }
        Start-Process -FilePath $spotifyExe
    }
    'Repair' { $null = Confirm-Host; Start-Local; Set-Client; if (!$Packaged) { Set-LaunchShortcut } }
    'RestorePhase1' {
        $null = Confirm-Host
        if (!$Phase1Snapshot) {
            $workspace = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
            $Phase1Snapshot = Join-Path $workspace 'work/phase2/phase1'
        }
        $oldBackend = Join-Path $Phase1Snapshot 'LocalHiFi.exe'
        $oldClient = Join-Path $Phase1Snapshot 'client'
        $inventory = Get-Content -Raw -LiteralPath (Join-Path $Phase1Snapshot 'hashes.json') | ConvertFrom-Json
        foreach ($item in $inventory) {
            $file = Join-Path $Phase1Snapshot $item.Name
            if ((Get-FileHash -LiteralPath $file).Hash -ne $item.Hash) { throw "Phase 1 snapshot digest mismatch for $($item.Name)." }
        }
        Stop-Local
        Copy-Item -LiteralPath $oldBackend -Destination $binary -Force
        Start-Process -FilePath $binary -WorkingDirectory $bin -WindowStyle Hidden
        Set-Client $oldClient
    }
    { $_ -in 'Uninstall','Rollback' } {
        if (!$Packaged) { Set-LaunchShortcut -Remove }
        Stop-Local
        Get-OwnedSpotLabsTasks $binary | Unregister-ScheduledTask -Confirm:$false
        Remove-OwnedSpotLabsRunEntries $binary $spotLabsRunNames
        if (Test-Path -LiteralPath $spicetify) {
            Invoke-Spicetify @('config','custom_apps','local-hifi-')
            if (!(Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui.spa'))) {
                $remaining = & $spicetify config custom_apps
                $extensions = & $spicetify config extensions
                $theme = & $spicetify config current_theme
                if ($remaining -or $extensions -or $theme) { Invoke-Spicetify @('-n','apply') }
                else {
                    Invoke-Spicetify @('-n','restore')
                    $version = (Get-Item -LiteralPath $spotifyExe).VersionInfo.ProductVersion
                    if ($version -in $supportedSpotifyVersions -or $version -ceq (Get-SpotLabsPreviewVersion)) {
                        Restore-BackupResources -Version $version
                    }
                }
            }
            if (!$Packaged) { Invoke-Spicetify @('restart') }
        }
        $resolved = [IO.Path]::GetFullPath($customApp)
        $expected = [IO.Path]::GetFullPath((Join-Path (Get-SpotLabsSpicetifyDirectory) 'CustomApps/local-hifi'))
        if ($resolved -eq $expected) {
            foreach ($name in 'boot.js','index.js','style.css','manifest.json') {
                Remove-Item -LiteralPath (Join-Path $resolved $name) -ErrorAction SilentlyContinue
            }
            if ((Test-Path -LiteralPath $resolved) -and !(Get-ChildItem -LiteralPath $resolved -Force)) { Remove-Item -LiteralPath $resolved }
        }
        if ($Action -eq 'Uninstall') {
            foreach ($name in 'bin','spicetify') {
                $target = Join-Path $base $name
                if (!(Test-Path -LiteralPath $target)) { continue }
                $actual = Get-Item -LiteralPath $target
                if ($actual.FullName -ne [IO.Path]::GetFullPath($target) -or ($actual.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Unexpected runtime directory $target." }
                Remove-Item -LiteralPath $actual.FullName -Recurse -Force
            }
        }
        Write-Host "Integration removed. Local settings and backups are retained at $base."
    }
}
