param(
    [ValidateSet('spotify-status','spotify-lock','spotify-unlock','spotify-install','spotify-rollback','spotify-recover',
        'update-check','update-install','update-rollback','update-recover','appearance','repair','reset-index','logs')][string]$Action
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Maintenance.ps1')
$runtime = Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi'
$host.UI.RawUI.WindowTitle = 'SpotLabs Maintenance'

try {
    if ($Action -notin 'spotify-status','update-check','logs') {
        Write-Host 'Close Spotify and finish or pause downloads before changing the installation.'
        if ((Read-Host "Type YES to confirm $Action") -cne 'YES') { return }
        if (Get-Process -Name Spotify -ErrorAction SilentlyContinue) { throw 'Close Spotify first, then reopen this maintenance action.' }
    }
    switch -Wildcard ($Action) {
        'spotify-*' {
            $operation = $Action.Substring(8)
            $spotify = Join-Path $PSScriptRoot 'Manage-Spotify.ps1'
            if ($operation -eq 'install') {
                $version = Read-Host 'Exact approved Spotify version, or Enter for the approved default'
                $installer = (Read-Host 'Path to genuine signed Spotify setup, or Enter to check for a pinned download').Trim('"')
                & $spotify Install -Version $version -Installer $installer -Consent
            } else { & $spotify -Action $operation -Consent }
        }
        'update-*' { & (Join-Path $PSScriptRoot 'Update-SpotLabs.ps1') -Action $Action.Substring(7) -Consent }
        {$_ -in 'repair','appearance'} {
            $config = Get-Content -LiteralPath (Join-Path $runtime 'config.json') -Raw | ConvertFrom-Json
            $appearance = 'Preserve'
            if ($Action -eq 'appearance') {
                $appearance = Read-Host 'Choose StarryNight, Original, Marketplace or Preserve'
                if ($appearance -notin 'StarryNight','Original','Marketplace','Preserve') { throw 'Choose an appearance from the list.' }
            }
            & (Join-Path $PSScriptRoot 'Install-SpotLabs.ps1') Install -MusicRoot $config.Root -DownloadRoot $config.Downloader.Saves `
                -PreviewSpotifyVersion $config.PreviewSpotifyVersion -Appearance $appearance
        }
        'reset-index' {
            $index = Join-Path $runtime 'library.json'
            Assert-MaintenancePath $index
            Stop-MaintenanceProcess (Join-Path $runtime 'bin/LocalHiFi.exe')
            if (Test-Path -LiteralPath $index -PathType Leaf) { Remove-Item -LiteralPath $index }
            Write-Host 'The library index will be rebuilt at the next launch.'
        }
        'logs' {
            Assert-MaintenancePath $runtime
            Start-Process -FilePath (Join-Path $env:SystemRoot 'explorer.exe') -ArgumentList ('"' + $runtime + '"')
            return
        }
    }
} catch { Write-Host $_.Exception.Message -ForegroundColor Red }
finally { if ($Action -ne 'logs') { $null = Read-Host 'Press Enter to close' } }
