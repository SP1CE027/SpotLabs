param(
    [ValidateSet('Install','Status','Repair','Start','Stop','Uninstall','Rollback','RestorePhase1','Launch')]
    [string]$Action = 'Status',
    [string]$MusicRoot,
    [string]$BuildCache = (Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/build-cache'),
    [string]$Phase1Snapshot,
    [ValidateSet('Preserve','StarryNight','Original')][string]$Appearance = 'Preserve',
    [switch]$Packaged
)
$ErrorActionPreference = 'Stop'
$base = Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi'
$bin = Join-Path $base 'bin'
$binary = Join-Path $bin 'LocalHiFi.exe'
$config = Join-Path $base 'config.json'
. (Join-Path $PSScriptRoot 'packaging/Host.ps1')
. (Join-Path $PSScriptRoot 'packaging/Dependencies.ps1')
$compatibility = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'compatibility.json') -Raw | ConvertFrom-Json
$hostFile = Find-SpotifyDesktop
$spotify = if ($hostFile) { $hostFile.Directory.FullName } else { Join-Path $env:APPDATA 'Spotify' }
$spotifyExe = Join-Path $spotify 'Spotify.exe'
$spotifyApps = Join-Path $spotify 'Apps'
$spicetifyBase = Join-Path $env:APPDATA 'spicetify'
$customApp = Join-Path $spicetifyBase 'CustomApps/local-hifi'
$spicetify = Join-Path $base 'spicetify/spicetify.exe'
$taskName = if (Get-ScheduledTask -TaskName 'SpotifyLocalHiFi' -ErrorAction SilentlyContinue) { 'SpotifyLocalHiFi' } else { 'SpotLabs' }
$supportedSpotifyVersions = $compatibility.supportedSpotify
$startMenuLink = Join-Path ([Environment]::GetFolderPath('Programs')) 'Spotify Local HiFi.lnk'
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$utf8 = [Text.UTF8Encoding]::new($false)

function Invoke-Spicetify([string[]]$Arguments) {
    & $spicetify @Arguments
    if ($LASTEXITCODE) { throw "Spicetify command failed with exit code $LASTEXITCODE." }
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
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    }
    $running = Current-Backend
    if ($running) {
        $running | Stop-Process
        $running | Wait-Process -Timeout 8 -ErrorAction SilentlyContinue
    }
}

function Get-Health {
    Add-Type -AssemblyName System.Net.Http
    $settings = Get-Content -Raw -LiteralPath $config | ConvertFrom-Json
    $transport = [Net.Http.HttpClientHandler]::new()
    $transport.UseProxy = $false
    $client = [Net.Http.HttpClient]::new($transport)
    $client.Timeout = [TimeSpan]::FromSeconds(2)
    $client.DefaultRequestHeaders.Add('Origin','https://xpui.app.spotify.com')
    $client.DefaultRequestHeaders.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $settings.Token)
    try {
        $client.GetStringAsync("http://127.0.0.1:$($settings.Port)/v1/health").GetAwaiter().GetResult()
    } catch {
        Write-Verbose 'The authenticated local health endpoint is unavailable.'
    } finally {
        $client.Dispose()
    }
}

function Start-Local {
    if (Current-Backend) { return }
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        Start-ScheduledTask -TaskName $taskName
    } else {
        Start-Process -FilePath $binary -WorkingDirectory $bin -WindowStyle Hidden
    }
}

function Register-Startup {
    try {
        $name = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $action = New-ScheduledTaskAction -Execute $binary -WorkingDirectory $bin
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $name
        $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval ([TimeSpan]::FromMinutes(1))
        $principal = New-ScheduledTaskPrincipal -UserId $name -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Run the SpotLabs audio service for this Windows account.' -Force | Out-Null
        Remove-ItemProperty -LiteralPath $runKey -Name $taskName -ErrorAction SilentlyContinue
    } catch {
        Write-Host 'Task Scheduler registration failed. Using current-user sign-in startup.'
        New-Item -Path $runKey -Force | Out-Null
        New-ItemProperty -LiteralPath $runKey -Name $taskName -Value ('"' + $binary + '"') -PropertyType String -Force | Out-Null
    }
}

function Confirm-Host {
    return Test-SpotifyDesktop $hostFile $compatibility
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

function Set-Client([string]$ClientRoot = (Join-Path $PSScriptRoot 'client')) {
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
    $settings = Get-Content -Raw -LiteralPath $config | ConvertFrom-Json
    $boot = [IO.File]::ReadAllText((Join-Path $client 'boot.js')).Replace('__BRIDGE_PORT__',[string]$settings.Port).Replace('__BRIDGE_TOKEN__',$settings.Token)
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
    if ($Appearance -ne 'Preserve') {
        Invoke-Spicetify @('config','custom_apps','marketplace-')
        if ($Appearance -eq 'StarryNight') {
            $preset = Join-Path $spicetifyBase 'Themes/SpotLabs-StarryNight'
            $null = New-Item -ItemType Directory -Path $preset -Force
            Copy-Item -LiteralPath (Join-Path $BuildCache 'starrynight/color.ini'),(Join-Path $BuildCache 'starrynight/theme.js'),(Join-Path $BuildCache 'starrynight/user.css') -Destination $preset -Force
            Invoke-Spicetify @('config','current_theme','SpotLabs-StarryNight','color_scheme','Base','inject_css','1','replace_colors','1','inject_theme_js','1')
        } else {
            Invoke-Spicetify @('config','current_theme','','color_scheme','')
        }
    }
    Invoke-Spicetify @('config','custom_apps','local-hifi')
    if (Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui.spa')) {
        Invoke-Spicetify @('-n','backup','apply')
    } else {
        Invoke-Spicetify @('-n','apply')
    }
    Restore-BackupResources -Version $version -AuxiliaryOnly
    if (!(Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui/spicetify-routes-local-hifi.js'))) { throw 'Spicetify did not publish the Local Music route.' }
    if (!$Packaged) { Invoke-Spicetify @('restart') }
}

switch ($Action) {
    'Install' {
        $null = Confirm-Host
        if (!$MusicRoot) {
            if (Test-Path -LiteralPath $config) { $MusicRoot = (Get-Content -Raw -LiteralPath $config | ConvertFrom-Json).Root }
            else { $MusicRoot = Join-Path ([Environment]::GetFolderPath('MyMusic')) 'Spotify' }
        }
        if (!(Test-Path -LiteralPath $MusicRoot)) { $null = New-Item -ItemType Directory -Path $MusicRoot -Force }
        $MusicRoot = (Resolve-Path -LiteralPath $MusicRoot).Path
        $musicDir = Get-Item -LiteralPath $MusicRoot
        if (!$musicDir.PSIsContainer -or ($musicDir.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'The music root must be an ordinary directory.' }
        $BuildCache = (Resolve-Path -LiteralPath $BuildCache).Path
        $bundle = Join-Path $BuildCache 'bundle'
        $spSource = Join-Path $BuildCache 'spicetify-runtime'
        foreach ($item in @('LocalHiFi.exe','libmpv-2.dll','ffprobe.exe','ffmpeg.exe')) {
            if (!(Test-Path -LiteralPath (Join-Path $bundle $item))) { throw 'Run Build.ps1 to produce the deployment bundle.' }
        }
        if (!(Test-Path -LiteralPath (Join-Path $spSource 'spicetify.exe'))) { throw 'The Spicetify release is missing from the build bundle.' }
        Stop-Local
        New-Item -ItemType Directory -Force -Path $bin, (Split-Path $spicetify -Parent) | Out-Null
        Copy-Item -Path (Join-Path $bundle '*') -Destination $bin -Force
        Copy-Item -Path (Join-Path $spSource '*') -Destination (Split-Path $spicetify -Parent) -Recurse -Force
        if (Test-Path -LiteralPath $config) { $settings = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json }
        else {
            $settings = [ordered]@{
                Root = $MusicRoot
                Port = 47284
                Token = ''
            }
            $bytes = New-Object byte[] 32
            $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
            try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
            $settings.Token = [BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
        }
        $settings.Root = $MusicRoot
        [IO.File]::WriteAllText($config, ($settings | ConvertTo-Json -Compress), $utf8)
        Register-Startup
        Start-Local
        for ($i = 0; $i -lt 10; $i++) {
            $health = Get-Health
            if ($health) { break }
            Start-Sleep -Milliseconds 500
        }
        if (!$health) { throw "The backend failed its health check. See $(Join-Path $base 'backend.log')." }
        Set-Client
        if (!$Packaged) { Set-LaunchShortcut }
        Write-Host 'Authenticated backend verified.'
    }
    'Status' {
        [pscustomobject]@{
            Spotify = $(if(Test-Path -LiteralPath $spotifyExe){ (Get-Item -LiteralPath $spotifyExe).VersionInfo.ProductVersion })
            Spicetify = $(if(Test-Path -LiteralPath $spicetify){ & $spicetify -v })
            Client = Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui/spicetify-routes-local-hifi.js')
            StartMenuShortcut = Test-Path -LiteralPath $startMenuLink
            BackendPid = (Current-Backend).Id
            Task = (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue).State
            Music = $(if(Test-Path -LiteralPath $config){ (Get-Content -LiteralPath $config -Raw | ConvertFrom-Json).Root })
        } | Format-List
        if (Test-Path -LiteralPath $config) { Get-Health }
    }
    'Start' { Start-Local }
    'Stop' { Stop-Local }
    'Launch' {
        Confirm-SpotifySignature $hostFile
        if ($hostFile.VersionInfo.ProductVersion -notin $supportedSpotifyVersions) {
            Write-Warning 'This Spotify update requires a compatible SpotLabs release.'
            Start-Process -FilePath $spotifyExe
            break
        }
        Start-Local
        $route = Join-Path $spotifyApps 'xpui/spicetify-routes-local-hifi.js'
        if ((Test-Path -LiteralPath (Join-Path $spotifyApps 'xpui.spa')) -or !(Test-Path -LiteralPath $route)) {
            Set-Client
        } else {
            Start-Process -FilePath $spotifyExe
        }
    }
    'Repair' { Start-Local; Set-Client; if (!$Packaged) { Set-LaunchShortcut } }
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
        Start-Local
        Invoke-Spicetify @('config','custom_apps','marketplace-')
        Set-Client $oldClient
    }
    { $_ -in 'Uninstall','Rollback' } {
        Set-LaunchShortcut -Remove
        Stop-Local
        if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
        }
        Remove-ItemProperty -LiteralPath $runKey -Name $taskName -ErrorAction SilentlyContinue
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
                    if ($version -in $supportedSpotifyVersions) { Restore-BackupResources -Version $version }
                }
            }
            Invoke-Spicetify @('restart')
        }
        $resolved = [IO.Path]::GetFullPath($customApp)
        $expected = [IO.Path]::GetFullPath((Join-Path $env:APPDATA 'spicetify/CustomApps/local-hifi'))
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
