param(
    [ValidateSet('History','Check','Install','Rollback','Recover')][string]$Action = 'Check',
    [string]$Version,
    [string]$LocalRelease,
    [switch]$Consent
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Host.ps1')
. (Join-Path $PSScriptRoot 'Maintenance.ps1')
. (Join-Path $PSScriptRoot 'Runtime.ps1')
. (Join-Path $PSScriptRoot 'Dependencies.ps1')

$installed = Join-Path ([IO.Path]::GetFullPath($env:LOCALAPPDATA)) 'SpotLabs'
$runtime = Join-Path ([IO.Path]::GetFullPath($env:LOCALAPPDATA)) 'SpotifyLocalHiFi'
$backend = Join-Path $runtime 'bin/LocalHiFi.exe'
$store = Join-Path $runtime 'updates'
$pending = Join-Path $store 'pending.json'
$previous = Join-Path $store 'previous.json'
$history = Join-Path $store 'history.ndjson'
$trust = Join-Path $installed 'update-trust.pub'
$config = Join-Path $runtime 'config.json'

function Write-UpdateHistory([string]$Stage, [string]$Tag, [string]$Message) {
    @{at=[DateTime]::UtcNow.ToString('o'); action=$Stage; version=$Tag; message=$Message} |
        ConvertTo-Json -Compress | Add-Content -LiteralPath $history -Encoding UTF8
}

function Find-UpdateSpotify {
    $file = Find-SpotifyDesktop
    Confirm-SpotifySignature $file
    $canonical = Join-Path ([IO.Path]::GetFullPath($env:APPDATA)) 'Spotify/Spotify.exe'
    if ($file.FullName -ne $canonical) { throw 'Automatic SpotLabs updates require the default per-user Spotify installation.' }
    return $file
}

function Get-UpdatePaths($Spotify) {
    $spicetify = Get-SpotLabsSpicetifyDirectory
    return [ordered]@{
        installed=$installed
        backend=(Join-Path $runtime 'bin')
        worker=(Join-Path $runtime 'downloader-app')
        cli=(Join-Path $runtime 'spicetify')
        settings=$config
        roots=(Join-Path $runtime 'library-roots.json')
        apps=(Join-Path $Spotify.Directory 'Apps')
        spiceConfig=(Join-Path $spicetify 'config-xpui.ini')
        spiceBackup=(Join-Path $spicetify 'Backup')
        spiceExtracted=(Join-Path $spicetify 'Extracted')
        localApp=(Join-Path $spicetify 'CustomApps/local-hifi')
        marketplace=(Join-Path $spicetify 'CustomApps/marketplace')
        marketTheme=(Join-Path $spicetify 'Themes/marketplace')
        spotTheme=(Join-Path $spicetify 'Themes/SpotLabs-StarryNight')
    }
}

function Test-UpdateIdle {
    if (Get-Process -Name Spotify -ErrorAction SilentlyContinue) { throw 'Close Spotify before installing a SpotLabs update.' }
    $running = Get-Process -Name LocalHiFi -ErrorAction SilentlyContinue | Where-Object Path -eq $backend
    if (!$running) { return $false }
    $settings = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json
    if ($settings.Port -lt 1024 -or $settings.Port -gt 65535 -or $settings.Token -cnotmatch '^[a-fA-F0-9]{64}$') {
        throw 'Could not authenticate the running SpotLabs backend for maintenance.'
    }
    Add-Type -AssemblyName System.Net.Http
    $transport = [Net.Http.HttpClientHandler]::new()
    $transport.UseProxy = $false
    $transport.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($transport, $true)
    $client.Timeout = [TimeSpan]::FromSeconds(4)
    $client.DefaultRequestHeaders.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer',$settings.Token)
    $client.DefaultRequestHeaders.Add('Origin','https://xpui.app.spotify.com')
    try {
        $base = "http://127.0.0.1:$($settings.Port)/v1"
        $health = $client.GetStringAsync("$base/health").GetAwaiter().GetResult() | ConvertFrom-Json
        if ([string]$health.pid -ne [string]$running.Id) { throw 'The loopback service is a different process.' }
        $playback = $client.GetStringAsync("$base/state").GetAwaiter().GetResult() | ConvertFrom-Json
        $downloads = $client.GetStringAsync("$base/downloads").GetAwaiter().GetResult() | ConvertFrom-Json
        if ($playback.active -or $downloads.running) { throw 'Stop local playback and finish or pause downloads before maintenance.' }
    } finally { $client.Dispose() }
    return $true
}

function Copy-UpdateSnapshot([string]$Source, [string]$Target) {
    Assert-MaintenancePath $Source
    Assert-MaintenancePath $Target
    if (!(Test-Path -LiteralPath $Source)) { return }
    if (Test-Path -LiteralPath $Source -PathType Container) {
        if (Get-ChildItem -LiteralPath $Source -Recurse -Force | Where-Object {
            $_.Attributes -band [IO.FileAttributes]::ReparsePoint
        } | Select-Object -First 1) { throw 'Redirected files prevent a complete update backup.' }
    }
    Copy-Item -LiteralPath $Source -Destination $Target -Recurse
}

function Restore-SpotLabsUpdate($Record, $Spotify) {
    if ($Record.id -cnotmatch '^[a-f0-9]{32}$' -or $Record.spotify -cne $Spotify.VersionInfo.ProductVersion) {
        throw 'The recovery record does not match this Spotify installation.'
    }
    $paths = Get-UpdatePaths $Spotify
    $snapshot = Join-Path $store "before-$($Record.id)"
    Assert-MaintenancePath $snapshot
    if (!(Test-Path -LiteralPath (Join-Path $snapshot 'installed/compatibility.json') -PathType Leaf)) { throw 'The previous SpotLabs package backup is incomplete.' }
    $displaced = Join-Path $store ('displaced-' + [guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $displaced
    Stop-MaintenanceProcess $backend
    foreach ($key in $paths.Keys) {
        $target = $paths[$key]
        $source = Join-Path $snapshot $key
        Assert-MaintenancePath $target
        if (Test-Path -LiteralPath $target) {
            # Spotify's profile can reside on another volume. Keep the displaced tree next to it.
            $saved = "$target.spotlabs-update-" + (Split-Path -Leaf $displaced)
            Move-Item -LiteralPath $target -Destination $saved
        }
        if (Test-Path -LiteralPath $source) {
            $null = New-Item -ItemType Directory -Force (Split-Path $target -Parent)
            Copy-UpdateSnapshot $source $target
        }
    }
    if ($Record.backendRunning) {
        $metadata = Get-Content -LiteralPath (Join-Path $installed 'compatibility.json') -Raw | ConvertFrom-Json
        $process = Start-Process -FilePath $backend -WindowStyle Hidden -PassThru
        $null = Wait-SpotLabsHealth $process $runtime $metadata.backendVersion $metadata.backendProtocol
    }
}

if ($Action -eq 'History') {
    Assert-MaintenancePath $history
    if (Test-Path -LiteralPath $history) { Get-Content -LiteralPath $history -Tail 30 | ForEach-Object { $_ | ConvertFrom-Json } }
    return
}
if ($Action -ne 'Check' -and !$Consent) { throw 'Installing, recovering or rolling back requires explicit -Consent.' }
Assert-MaintenancePath $store
$null = New-Item -ItemType Directory -Force $store
$lock = Get-MaintenanceLock 'SpotLabsUpdate'
try {
    $spotify = Find-UpdateSpotify
    if ($Action -in 'Recover','Rollback') {
        $source = if ($Action -eq 'Recover') { $pending } else { $previous }
        Assert-MaintenancePath $source
        if (!(Test-Path -LiteralPath $source -PathType Leaf)) { throw 'No SpotLabs recovery snapshot is available.' }
        if ($Action -eq 'Rollback' -and (Test-Path -LiteralPath $pending)) { throw 'Recover the interrupted update first.' }
        $null = Test-UpdateIdle
        $record = Get-Content -LiteralPath $source -Raw | ConvertFrom-Json
        Restore-SpotLabsUpdate $record $spotify
        Remove-Item -LiteralPath $source
        Write-UpdateHistory $Action $record.version 'Previous package restored and checked.'
        return
    }
    if (Test-Path -LiteralPath $pending) { throw 'Recover the interrupted update before staging another.' }
    $metadata = Get-Content -LiteralPath (Join-Path $installed 'compatibility.json') -Raw | ConvertFrom-Json
    if (!$Version -and !$LocalRelease) {
        $latest = Invoke-RestMethod -MaximumRedirection 0 -TimeoutSec 12 -Uri 'https://api.github.com/repos/SP1CE027/SpotLabs/releases/latest'
        if ($latest.draft -or $latest.prerelease) { throw 'No stable SpotLabs release was returned.' }
        $Version = $latest.tag_name
        if ($latest.body) { Write-Host $latest.body }
    }
    if ($Version -cnotmatch '^v[0-9]{2}\.[0-9]{1,2}\.[0-9]{1,2}$') { throw 'Specify an exact date-based SpotLabs release version.' }
    if ($LocalRelease) { $LocalRelease = (Resolve-Path -LiteralPath $LocalRelease).Path; Assert-MaintenancePath $LocalRelease }
    if ([version]$Version.Substring(1) -lt [version]$metadata.release.Substring(1) -or
        ($metadata.releaseVerified -and $Version -ceq $metadata.release)) { throw 'This release is already installed or is older. Use Rollback for the previous package.' }
    $id = [guid]::NewGuid().ToString('N')
    $stage = (New-Item -ItemType Directory -Path (Join-Path $store "stage-$id")).FullName
    Assert-MaintenancePath $trust
    $arguments = @('--stage-update', ('"' + $LocalRelease + '"'), $Version, $metadata.release,
        $spotify.VersionInfo.ProductVersion, ('"' + $trust + '"'), ('"' + $stage + '"'))
    $fetch = Start-Process -FilePath $backend -ArgumentList $arguments -WindowStyle Hidden -PassThru
    while (!$fetch.WaitForExit(500)) {
        $progress = Join-Path $stage 'progress.json'
        if (Test-Path -LiteralPath $progress) {
            $bytes = Get-Content -LiteralPath $progress -Raw | ConvertFrom-Json
            Write-Progress -Activity 'Verifying SpotLabs update' -PercentComplete (100*$bytes.downloaded/$bytes.total)
        }
    }
    Write-Progress -Activity 'Verifying SpotLabs update' -Completed
    if ($fetch.ExitCode) {
        $message = Join-Path $stage 'error.txt'
        if (Test-Path -LiteralPath $message) { throw (Get-Content -LiteralPath $message -Raw) }
        throw 'The installed SpotLabs version could not verify the update.'
    }
    $verified = Get-Content -LiteralPath (Join-Path $stage 'verified.json') -Raw | ConvertFrom-Json
    $name = "SpotLabs-$Version.exe"
    $setup = Join-Path $stage $name
    if ($verified.name -cne $name -or $verified.sha256 -ne (Get-SpotLabsHash $setup)) { throw 'The staged update failed its final integrity check.' }
    if ($Action -eq 'Check') { Write-Host "Verified compatible SpotLabs $Version update staged at $setup"; return }

    $running = Test-UpdateIdle
    $snapshot = (New-Item -ItemType Directory -Path (Join-Path $store "before-$id")).FullName
    $paths = Get-UpdatePaths $spotify
    foreach ($key in $paths.Keys) { Copy-UpdateSnapshot $paths[$key] (Join-Path $snapshot $key) }
    $record = @{id=$id; version=$Version; spotify=$spotify.VersionInfo.ProductVersion; backendRunning=$running}
    try {
        Invoke-UpdateTransaction $pending $previous $record {
            $process = Start-Process -FilePath $setup -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -WindowStyle Hidden -PassThru
            $process.WaitForExit()
            if ($process.ExitCode) { throw "Setup returned exit code $($process.ExitCode)." }
            $result = Get-Content -LiteralPath (Join-Path $installed 'compatibility.json') -Raw | ConvertFrom-Json
            if ($result.release -cne $Version -or !$result.releaseVerified -or
                (Get-SpotLabsHash $trust) -ne (Get-SpotLabsHash (Join-Path $snapshot 'installed/update-trust.pub'))) {
                throw 'The installed build or update signing key did not match the verified package.'
            }
            $newBackend = Get-Process -Name LocalHiFi -ErrorAction SilentlyContinue | Where-Object Path -eq $backend | Select-Object -First 1
            if (!$newBackend) { throw 'The updated audio backend did not start.' }
            $null = Wait-SpotLabsHealth $newBackend $runtime $result.backendVersion $result.backendProtocol
        } { param($failed) Restore-SpotLabsUpdate $failed $spotify }
    } catch {
        $message = if (Test-Path -LiteralPath $pending) { 'Update interrupted. Recovery is pending.' }
            else { 'Update failed and the prior package was restored.' }
        Write-UpdateHistory Failed $Version $message
        throw
    }
    Write-UpdateHistory Installed $Version 'Signed package installed and authenticated audio readiness passed.'
} finally {
    $lock.ReleaseMutex()
    $lock.Dispose()
}
