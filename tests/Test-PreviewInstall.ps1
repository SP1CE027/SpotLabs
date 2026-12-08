param(
    [Parameter(Mandatory)][string]$Zip,
    [Parameter(Mandatory)][string]$SpotifyDirectory,
    [Parameter(Mandatory)][string]$NativeArchiveCache,
    [Parameter(Mandatory)][string]$DownloaderArchiveCache,
    [switch]$ExpectRollback,
    [switch]$CheckAppearancePreservation
)
$ErrorActionPreference = 'Stop'
$Zip = (Resolve-Path -LiteralPath $Zip).Path
$SpotifyDirectory = (Resolve-Path -LiteralPath $SpotifyDirectory).Path
$NativeArchiveCache = (Resolve-Path -LiteralPath $NativeArchiveCache).Path
$DownloaderArchiveCache = (Resolve-Path -LiteralPath $DownloaderArchiveCache).Path
$project = Split-Path -Parent $PSScriptRoot
. (Join-Path $project 'packaging/Runtime.ps1')
$stamp = [guid]::NewGuid().ToString('N')
$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd([IO.Path]::DirectorySeparatorChar)
$scratch = (New-Item -ItemType Directory -Path (Join-Path $temp "SpotLabs-preview-install-$stamp")).FullName
$original = @{ APPDATA=$env:APPDATA; LOCALAPPDATA=$env:LOCALAPPDATA; SPICETIFY_CONFIG=$env:SPICETIFY_CONFIG }
$sourceVersion = (Get-Item -LiteralPath (Join-Path $SpotifyDirectory 'Spotify.exe')).VersionInfo.ProductVersion
try {
    $env:APPDATA = (New-Item -ItemType Directory -Path (Join-Path $scratch 'Roaming')).FullName
    $env:LOCALAPPDATA = (New-Item -ItemType Directory -Path (Join-Path $scratch 'Local')).FullName
    $env:SPICETIFY_CONFIG = (New-Item -ItemType Directory -Path (Join-Path $env:APPDATA 'spicetify')).FullName
    $hostCopy = (New-Item -ItemType Directory -Path (Join-Path $env:APPDATA 'Spotify')).FullName
    $apps = (New-Item -ItemType Directory -Path (Join-Path $hostCopy 'Apps')).FullName
    $payload = Join-Path $scratch 'payload'
    Expand-Archive -LiteralPath $Zip -DestinationPath $payload
    $configuration = Get-Content -Raw -LiteralPath (Join-Path $payload 'compatibility.json') | ConvertFrom-Json
    $version = (Get-Item -LiteralPath (Join-Path $SpotifyDirectory 'Spotify.exe')).VersionInfo.ProductVersion
    if ($version -cne $configuration.windowsCandidate) { throw 'The Spotify fixture does not match the packaged candidate.' }
    foreach ($name in 'Spotify.exe','Spotify.dll','v8_context_snapshot.bin') {
        Copy-Item -LiteralPath (Join-Path $SpotifyDirectory $name) -Destination $hostCopy
    }
    $archives = Join-Path $SpotifyDirectory 'Apps'
    if (!(Test-Path -LiteralPath (Join-Path $archives 'xpui.spa') -PathType Leaf)) {
        $backup = Join-Path $original.LOCALAPPDATA "SpotifyLocalHiFi/backup/spotify-$sourceVersion-original"
        $archives = Join-Path $backup 'Apps'
        $hashes = Get-Content -LiteralPath (Join-Path $backup 'hashes.json') -Raw | ConvertFrom-Json
        foreach ($name in 'xpui.spa','login.spa','native-licenses.html') {
            $record = @($hashes | Where-Object Name -CEQ $name)
            if ($record.Count -ne 1 -or (Get-FileHash -LiteralPath (Join-Path $archives $name)).Hash -ne $record[0].Hash) {
                throw "The fixture archive failed verification: $name"
            }
        }
    }
    foreach ($name in 'xpui.spa','login.spa','native-licenses.html') {
        Copy-Item -LiteralPath (Join-Path $archives $name) -Destination $apps
    }
    $versionLine = Select-String -LiteralPath (Join-Path $SpotifyDirectory 'prefs') -Pattern '^app\.last-launched-version\s*=\s*"[0-9a-zA-Z.]+"$' |
        Select-Object -First 1
    if (!$versionLine) { throw 'The unmodified Spotify fixture has no version pref.' }
    $versionLine.Line | Set-Content -LiteralPath (Join-Path $hostCopy 'prefs') -Encoding ascii
    $savedHash = (Get-FileHash -LiteralPath (Join-Path $apps 'xpui.spa')).Hash
    $runtime = Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi'
    $cache = (New-Item -ItemType Directory -Force -Path (Join-Path $runtime 'downloads/downloader')).FullName
    $pins = Get-Content -LiteralPath (Join-Path $payload 'packaging/downloader-windows.json') -Raw | ConvertFrom-Json
    foreach ($item in $pins.PSObject.Properties) {
        $pin = $item.Value
        $name = Split-Path ([Uri]$pin.url).AbsolutePath -Leaf
        $filename = $pin.sha256.Substring(0, 12) + '-' + $name
        $cleanCopy = Join-Path $DownloaderArchiveCache $filename
        if (!(Test-Path -LiteralPath $cleanCopy)) { $cleanCopy = Join-Path $DownloaderArchiveCache $name }
        if (Test-Path -LiteralPath $cleanCopy) {
            Copy-Item -LiteralPath $cleanCopy -Destination (Join-Path $cache $filename)
        }
    }
    $components = Get-Content -LiteralPath (Join-Path $payload 'dependencies.json') -Raw | ConvertFrom-Json
    foreach ($component in 'spicetify','mpv','ffmpeg','marketplace') {
        $archive = Split-Path -Leaf ([Uri]$components.$component.url).AbsolutePath
        $archivePath = Join-Path $NativeArchiveCache $archive
        if (Test-Path -LiteralPath $archivePath) {
            Copy-Item -LiteralPath $archivePath -Destination (Split-Path -Parent $cache)
        }
    }
    $localApp = Join-Path $env:SPICETIFY_CONFIG 'CustomApps/local-hifi'
    $marketplace = Join-Path $env:SPICETIFY_CONFIG 'CustomApps/marketplace'
    $marketplaceTheme = Join-Path $env:SPICETIFY_CONFIG 'Themes/marketplace/color.ini'
    $marketplaceRoute = Join-Path $apps 'xpui/spicetify-routes-marketplace.js'
    $marketplaceExtension = Join-Path $apps 'xpui/extensions/marketplace/extension.js'
    if ($ExpectRollback) {
        $null = New-Item -ItemType Directory -Path (Split-Path -Parent $localApp)
        'conflict fixture' | Set-Content -LiteralPath $localApp -Encoding ascii
    }
    $music = Join-Path $scratch 'Fixture Music'
    $downloads = Join-Path $scratch 'Fixture Downloads'
    $result = Join-Path $scratch 'result.txt'
    $installer = Join-Path $payload 'packaging/Install-SpotLabs.ps1'
    $powershell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
    & $powershell -NoProfile -NonInteractive -File $installer -Action Check -Result $result
    if ($LASTEXITCODE -ne 2) { throw "Expected an opt-in prompt: $(Get-Content -LiteralPath $result)." }
    & $powershell -NoProfile -NonInteractive -File $installer -Action Install -NoStartup -Appearance Preserve -MusicRoot $music -DownloadRoot $downloads -PreviewSpotifyVersion $version -Result $result
    $code = $LASTEXITCODE
    $configFile = Join-Path $runtime 'config.json'
    if ($ExpectRollback) {
        if ($code -ne 1 -or (Test-Path -LiteralPath $configFile) -or
            (Get-Content -LiteralPath $localApp) -cne 'conflict fixture' -or
            (Test-Path -LiteralPath $marketplace) -or (Test-Path -LiteralPath $marketplaceTheme) -or
            (Get-FileHash -LiteralPath (Join-Path $apps 'xpui.spa')).Hash -ne $savedHash) {
            throw 'The custom-app conflict did not restore the fixture state.'
        }
        Write-Host 'Preview rollback restored the clean Spotify archive and pre-existing conflicting file.'
        return
    }
    if ($code) { throw "Preview install failed: $(Get-Content -LiteralPath $result)." }
    $settings = Get-Content -LiteralPath $configFile -Raw | ConvertFrom-Json
    $route = Join-Path $apps 'xpui/spicetify-routes-local-hifi.js'
    if ($settings.PreviewSpotifyVersion -cne $version -or $settings.Root -ne $music -or $settings.Downloader.Saves -ne $downloads -or
        !(Test-Path -LiteralPath $route -PathType Leaf) -or !(Test-Path -LiteralPath $marketplaceRoute -PathType Leaf) -or
        !(Test-Path -LiteralPath $marketplaceExtension -PathType Leaf) -or !(Test-Path -LiteralPath $marketplaceTheme -PathType Leaf) -or
        !(Test-Path -LiteralPath $settings.Downloader.Python -PathType Leaf)) {
        throw 'The preview settings, downloader, Local Music route or Marketplace installation were missing.'
    }
    $boot = Select-String -LiteralPath (Join-Path $localApp 'boot.js') -Pattern '^\s*const installation = (\{.*\});$' | Select-Object -First 1
    if (!$boot) { throw 'SpotLabs installation information is missing from its client.' }
    $installedInfo = $boot.Matches[0].Groups[1].Value | ConvertFrom-Json
    $buildInfo = Get-Content -LiteralPath (Join-Path $payload 'build-info.json') -Raw | ConvertFrom-Json
    if ($installedInfo.spotify -ne $version -or $installedInfo.spotifyType -ne 'Win32' -or !$installedInfo.preview -or
        $installedInfo.build -ne $buildInfo.sourceRevision.Substring(0,12) -or !$installedInfo.approvedSpotify) {
        throw 'The client did not receive the detected Spotify compatibility and package revision.'
    }
    $backendPath = Join-Path $runtime 'bin/LocalHiFi.exe'
    $backend = Get-Process LocalHiFi -ErrorAction SilentlyContinue | Where-Object Path -eq $backendPath | Select-Object -First 1
    if (!$backend) { throw 'The preview backend process did not survive installation.' }
    $null = Read-SpotLabsHealth $configFile $backend.Id $configuration.backendVersion $configuration.backendProtocol
    $extractor = Join-Path $settings.Downloader.Data 'bin/yt-dlp.exe'
    if ($pins.ytDlp.version -and ((& $extractor --version) -ne $pins.ytDlp.version -or $LASTEXITCODE)) {
        throw 'The packaged downloader extractor version did not match its pin.'
    }
    if ($CheckAppearancePreservation) {
        $marker = Join-Path $marketplace 'user-file.txt'
        'user Marketplace file' | Set-Content -LiteralPath $marker -Encoding ascii
        $cli = Join-Path $runtime 'spicetify/spicetify.exe'
        $preset = Join-Path $env:SPICETIFY_CONFIG 'Themes/SpotLabs-StarryNight'
        & $powershell -NoProfile -NonInteractive -File $installer -Action Install -NoStartup -Appearance StarryNight -MusicRoot $music -DownloadRoot $downloads -PreviewSpotifyVersion $version -Result $result
        if ($LASTEXITCODE -or !(Test-Path -LiteralPath $marketplaceRoute -PathType Leaf) -or
            !(Test-Path -LiteralPath $marketplaceExtension -PathType Leaf) -or
            (Get-Content -LiteralPath $marker) -cne 'user Marketplace file' -or !(Test-Path -LiteralPath (Join-Path $preset 'theme.js')) -or
            ((& $cli config current_theme) -join '').Trim() -cne 'SpotLabs-StarryNight') {
            throw 'Changing appearance failed to preserve Marketplace or activate StarryNight.'
        }
        Write-Host 'StarryNight reinstall preserved the existing Marketplace custom app and its route.'

        $style = Join-Path $marketplace 'style.css'
        Remove-Item -LiteralPath $style
        & $powershell -NoProfile -NonInteractive -File $installer -Action Install -NoStartup -Appearance Marketplace -MusicRoot $music -DownloadRoot $downloads -PreviewSpotifyVersion $version -Result $result
        if ($LASTEXITCODE -or !(Test-Path -LiteralPath $style -PathType Leaf) -or
            (Get-Content -LiteralPath $marker) -cne 'user Marketplace file' -or
            ((& $cli config current_theme) -join '').Trim() -cne 'marketplace') {
            throw 'The Marketplace preset failed to repair the missing stylesheet while preserving custom files.'
        }

        & $powershell -NoProfile -NonInteractive -File $installer -Action Install -NoStartup -Appearance Original -MusicRoot $music -DownloadRoot $downloads -PreviewSpotifyVersion $version -Result $result
        if ($LASTEXITCODE -or ((& $cli config current_theme) -join '').Trim() -or
            ((& $cli config color_scheme) -join '').Trim() -or !(Test-Path -LiteralPath $marketplaceRoute -PathType Leaf)) {
            throw 'Original appearance did not clear the active theme and preserve the Marketplace route.'
        }

        & $powershell -NoProfile -NonInteractive -File $installer -Action Remove
        $appsConfig = ((& $cli config custom_apps) -join '').Trim() -split '\|'
        if ($LASTEXITCODE -or $appsConfig -contains 'local-hifi' -or $appsConfig -notcontains 'marketplace' -or
            (Test-Path -LiteralPath $localApp) -or !(Test-Path -LiteralPath $marketplaceRoute -PathType Leaf)) {
            throw 'Uninstall failed to remove SpotLabs while keeping Marketplace configured.'
        }
        Write-Host 'Marketplace repair, original appearance and removal preserved the third-party customization.'
    }
    Write-Host "Packaged preview installed against Spotify $version. The backend, Marketplace, Local Music route, extractor version and persisted opt-in were checked."
} finally {
    $fixtureBackend = Join-Path $scratch 'Local/SpotifyLocalHiFi/bin/LocalHiFi.exe'
    Get-Process LocalHiFi -ErrorAction SilentlyContinue | Where-Object Path -eq $fixtureBackend | ForEach-Object {
        $_.Kill()
        $null = $_.WaitForExit(5000)
    }
    foreach ($name in $original.Keys) { [Environment]::SetEnvironmentVariable($name,$original[$name],'Process') }
    $resolved = (Get-Item -LiteralPath $scratch -ErrorAction SilentlyContinue).FullName
    if ($resolved -eq $scratch -and (Split-Path -Parent $resolved) -eq $temp -and
        (Split-Path -Leaf $resolved) -eq "SpotLabs-preview-install-$stamp") {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
