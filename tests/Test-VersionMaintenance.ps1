$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../packaging/SpotifyVersions.ps1')
. (Join-Path $PSScriptRoot '../packaging/SpotifyUpdateLock.ps1')
$fixture = (New-Item -ItemType Directory (Join-Path ([IO.Path]::GetTempPath()) ('spotlabs-maintenance-' + [guid]::NewGuid().ToString('N')))).FullName
$oldAppData = $env:APPDATA
try {
    $env:APPDATA = $fixture
    $spotifyHome = Join-Path $fixture 'Spotify'
    $backup = Join-Path $fixture 'SpotLabs-Spotify-Recovery'
    $null = New-Item -ItemType Directory $spotifyHome
    Set-Content -LiteralPath (Join-Path $spotifyHome 'Spotify.exe') -Value 'original'
    Set-Content -LiteralPath (Join-Path $spotifyHome 'prefs') -Value 'original prefs'
    Set-Content -LiteralPath (Join-Path $fixture 'user music.flac') -Value 'preserved music'
    $apply = {
        $null = New-Item -ItemType Directory $spotifyHome
        Set-Content -LiteralPath (Join-Path $spotifyHome 'Spotify.exe') -Value 'replacement'
        Set-Content -LiteralPath (Join-Path $spotifyHome 'prefs') -Value 'new prefs'
    }
    try {
        Invoke-SpotifyVersionChange '1.3.12.2781' $apply { throw 'controlled setup verification failure' }
        throw 'Test expected setup verification to fail.'
    } catch { if ($_.Exception.Message -ne 'controlled setup verification failure') { throw } }
    if ((Get-Content (Join-Path $spotifyHome 'Spotify.exe')) -ne 'original' -or (Test-Path (Join-Path $backup 'pending.json'))) {
        throw 'Failed Spotify setup did not restore the original files.'
    }
    Invoke-SpotifyVersionChange '1.3.12.2781' $apply {
        param($File, $Version)
        if ((Get-Content -LiteralPath $File) -ne 'replacement' -or $Version -ne '1.3.12.2781') { throw 'Wrong test payload.' }
    }
    if ((Get-Content (Join-Path $spotifyHome 'prefs')) -ne 'original prefs') { throw 'Spotify settings changed.' }
    $record = Get-Content (Join-Path $backup 'previous.json') -Raw | ConvertFrom-Json
    Restore-ManagedSpotify $spotifyHome $backup $record
    if ((Get-Content (Join-Path $spotifyHome 'Spotify.exe')) -ne 'original' -or
        (Get-Content (Join-Path $fixture 'user music.flac')) -ne 'preserved music') { throw 'Explicit rollback changed original files.' }

    $pending = Join-Path $fixture 'update-pending.json'
    $previous = Join-Path $fixture 'update-previous.json'
    $result = Join-Path $fixture 'update-result.txt'
    Invoke-UpdateTransaction $pending $previous @{version='v26.12.9'} { Set-Content -LiteralPath $result 'installed' } { throw 'Unexpected restore.' }
    try {
        Invoke-UpdateTransaction $pending $previous @{version='v26.12.10'} { throw 'controlled update failure' } {
            param($Restored)
            Set-Content -LiteralPath $result "restored $($Restored.version)"
        }
        throw 'Test expected the update to fail.'
    } catch { if ($_.Exception.Message -ne 'controlled update failure') { throw } }
    if ((Get-Content -LiteralPath $result) -ne 'restored v26.12.10' -or (Test-Path -LiteralPath $pending) -or
        (Get-Content -LiteralPath $previous -Raw | ConvertFrom-Json).version -ne 'v26.12.9') {
        throw 'The failed update did not preserve the prior rollback journal.'
    }
    Write-Host 'Windows Spotify backup, install, validation failure and rollback passed. SpotLabs update journal recovery passed.'
    $cache = Join-Path $fixture 'Local/Spotify'
    $staging = Join-Path $cache 'Update'
    $hold = Join-Path $fixture 'update-lock.json'
    $null = New-Item -ItemType Directory -Force $staging
    $cached = Join-Path $staging 'existing.exe'
    $sibling = Join-Path $cache 'ordinary-cache.txt'
    [IO.File]::WriteAllText($cached, 'untouched')
    Set-SpotifyUpdateLock $cache $hold $true
    try {
        if ((Get-SpotifyUpdateLockStatus $cache $hold) -ne 'Locked') { throw 'The update hold did not report both rules.' }
        foreach ($write in @({ [IO.File]::WriteAllText((Join-Path $staging 'new.exe'), 'no') },
                             { [IO.File]::WriteAllText($cached, 'no') },
                             { [IO.Directory]::Move($staging, (Join-Path $cache 'Moved')) })) {
            try { & $write; throw 'The update hold permitted a write or replacement.' }
            catch {
                $failureReason = if ($_.Exception.InnerException) { $_.Exception.InnerException } else { $_.Exception }
                if ($failureReason -isnot [UnauthorizedAccessException] -and ($failureReason.HResult -band 65535) -ne 5) { throw }
            }
        }
        [IO.File]::WriteAllText($sibling, 'normal cache writes')
    } finally { Set-SpotifyUpdateLock $cache $hold $false }
    [IO.Directory]::Move($staging, (Join-Path $cache 'Restored'))
    if ((Get-Content -LiteralPath (Join-Path $cache 'Restored/existing.exe')) -ne 'untouched' -or (Test-Path -LiteralPath $hold)) {
        throw 'Unlock did not restore normal cache access.'
    }
    Write-Host 'Spotify staging hold denied new writes, existing writes and folder replacement. Normal sibling access and unlock passed.'
} finally {
    $env:APPDATA = $oldAppData
    $resolved = (Resolve-Path -LiteralPath $fixture).Path
    if ($resolved -ceq $fixture -and (Split-Path -Leaf $resolved) -cmatch '^spotlabs-maintenance-[a-f0-9]{32}$') {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
