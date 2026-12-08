param(
    [ValidateSet('Status','Prepare','Install','Rollback','Recover','Lock','Unlock')][string]$Action = 'Status',
    [string]$Version,
    [string]$Installer,
    [switch]$Consent,
    [switch]$AllowPreview
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'SpotifyVersions.ps1')
. (Join-Path $PSScriptRoot 'SpotifyUpdateLock.ps1')
$compatibility = Get-Content -LiteralPath (Join-Path $PSScriptRoot '../compatibility.json') -Raw | ConvertFrom-Json
$spotify = Find-SpotifyDesktop
$profile = [IO.Path]::GetFullPath($env:APPDATA)
$homePath = Join-Path $profile 'Spotify'
$recovery = Join-Path $profile 'SpotLabs-Spotify-Recovery'
$pending = Join-Path $recovery 'pending.json'
$previous = Join-Path $recovery 'previous.json'
$cache = Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/downloads/spotify-versions'
$updateCache = Join-Path ([IO.Path]::GetFullPath($env:LOCALAPPDATA)) 'Spotify'
$updateLock = Join-Path $recovery 'update-lock.json'
$lockSupported = $spotify -and $spotify.FullName -eq (Join-Path $homePath 'Spotify.exe') -and
    (Test-Path -LiteralPath (Join-Path $homePath 'Spotify.dll') -PathType Leaf) -and
    (Test-Path -LiteralPath (Join-Path $updateCache 'offline.bnk') -PathType Leaf)

if ($Action -eq 'Status') {
    $support = Get-SpotifyCompatibility $spotify $compatibility
    [pscustomobject]@{ Installed=$support.Installed; Type=(Get-SpotifyInstallType $spotify); Compatibility=$support.Message
        Approved=$support.Approved; Spicetify=$compatibility.spicetify; RecoveryPending=(Test-Path -LiteralPath $pending)
        RollbackAvailable=(Test-Path -LiteralPath $previous); UpdateLock=$(if ($lockSupported -or (Test-Path -LiteralPath $updateLock)) {
            Get-SpotifyUpdateLockStatus $updateCache $updateLock
        } else { 'Unavailable for this Spotify installation' }) }
    return
}
if ($Action -ne 'Prepare' -and !$Consent) { throw 'Spotify changes require explicit -Consent.' }
$lock = Get-MaintenanceLock 'SpotLabsInstaller'
try {
    if ($Action -in 'Lock','Unlock') {
        if ($Action -eq 'Lock') {
            if (!$lockSupported) { throw 'The hold requires a signed per-user Spotify installation with the known staging layout.' }
            Confirm-SpotifySignature $spotify
            Confirm-SpotifySignature (Get-Item -LiteralPath (Join-Path $homePath 'Spotify.dll'))
            if (Get-Process -Name Spotify -ErrorAction SilentlyContinue | Where-Object Path -eq $spotify.FullName) {
                throw 'Close Spotify before applying the update hold.'
            }
        }
        Set-SpotifyUpdateLock $updateCache $updateLock ($Action -eq 'Lock')
        Get-SpotifyUpdateLockStatus $updateCache $updateLock
        return
    }
    if ($Action -in 'Recover','Rollback') {
        $journal = if ($Action -eq 'Recover') { $pending } else { $previous }
        Assert-MaintenancePath $journal
        if (!(Test-Path -LiteralPath $journal -PathType Leaf)) { throw 'No Spotify recovery is recorded.' }
        if ($Action -eq 'Rollback' -and (Test-Path -LiteralPath $pending)) { throw 'Recover the interrupted Spotify operation first.' }
        $record = Get-Content -LiteralPath $journal -Raw | ConvertFrom-Json
        Stop-MaintenanceProcess (Join-Path $homePath 'Spotify.exe')
        if ($Action -eq 'Recover' -and (Test-Path -LiteralPath $previous -PathType Leaf)) {
            $committed = Get-Content -LiteralPath $previous -Raw | ConvertFrom-Json
            if ($committed.id -ceq $record.id -and $committed.phase -eq 'complete') {
                Remove-Item -LiteralPath $journal
                Write-Host 'The Spotify installation had completed. Its rollback snapshot was retained.'
                return
            }
        }
        Restore-ManagedSpotify $homePath $recovery $record
        Remove-Item -LiteralPath $journal
        Write-Host 'Spotify recovery completed. The displaced files were retained.'
        return
    }
    $targetVersion = Find-SpotifyTarget $compatibility $Version -AllowPreview:$AllowPreview
    if ($Action -eq 'Install') {
        if (Test-Path -LiteralPath $updateLock) { throw 'Release the managed Spotify update hold before replacing Spotify.' }
        if ((Get-SpotifyInstallType $spotify) -eq 'Microsoft Store') { throw 'Microsoft Store Spotify is maintained through the Store.' }
        if ($spotify) {
            if ($spotify.FullName -ne (Join-Path $homePath 'Spotify.exe')) { throw 'Managed replacement requires the default per-user Win32 Spotify installation.' }
            Confirm-SpotifySignature $spotify
            if ($spotify.VersionInfo.ProductVersion -eq $targetVersion) { Write-Host "Spotify $targetVersion is already installed."; return }
            if (!$Version -and (Get-SpotifyCompatibility $spotify $compatibility).Supported) { Write-Host 'Existing compatible Spotify installation retained.'; return }
        }
        if (Test-Path -LiteralPath $pending) { throw 'Recover the interrupted Spotify operation before installing.' }
        if (Get-Process -Name Spotify -ErrorAction SilentlyContinue) { throw 'Close Spotify before changing its version.' }
    }
    $setup = Get-ManagedSpotifySetup $compatibility $targetVersion $Installer $cache
    if ($Action -eq 'Prepare') {
        Write-Host "Signed Spotify $targetVersion setup verified at $setup"
        return
    }
    Invoke-SpotifyVersionChange $targetVersion {
        $process = Start-Process -FilePath $setup -WindowStyle Hidden -PassThru
        if (!$process.WaitForExit(180000)) {
            $process.Kill()
            $null = $process.WaitForExit(5000)
            throw 'Spotify setup timed out.'
        }
        if ($process.ExitCode) { throw "Spotify setup exited with code $($process.ExitCode)." }
    } {
        param($executable, $expected)
        $file = Get-Item -LiteralPath $executable
        Confirm-SpotifySignature $file
        if ($file.VersionInfo.ProductVersion -cne $expected -or !(Test-Path -LiteralPath (Join-Path $file.Directory 'Apps/xpui.spa'))) {
            throw "Spotify setup did not install the expected signed build $expected."
        }
        Stop-MaintenanceProcess $executable
    }
    Write-Host "Installed verified Spotify $targetVersion. Run SpotLabs repair to apply its compatible integration."
} finally {
    $lock.ReleaseMutex()
    $lock.Dispose()
}
