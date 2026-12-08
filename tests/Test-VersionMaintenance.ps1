$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../packaging/SpotifyVersions.ps1')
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
} finally {
    $env:APPDATA = $oldAppData
    $resolved = (Resolve-Path -LiteralPath $fixture).Path
    if ($resolved -ceq $fixture -and (Split-Path -Leaf $resolved) -cmatch '^spotlabs-maintenance-[a-f0-9]{32}$') {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
