param(
    [Parameter(Mandatory)][string]$Spicetify,
    [Parameter(Mandatory)][string]$SpotifyDirectory,
    [string]$MarketplaceSource,
    [string]$Evidence
)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
. (Join-Path $project 'packaging/Host.ps1')
. (Join-Path $project 'packaging/Marketplace.ps1')
. (Join-Path $project 'packaging/Preview.ps1')
$version = (Get-Item -LiteralPath (Join-Path $SpotifyDirectory 'Spotify.exe')).VersionInfo.ProductVersion
$backups = Join-Path $env:LOCALAPPDATA "SpotifyLocalHiFi/backup/spotify-$version-original"
$report = Test-SpotLabsPreview -Spicetify $Spicetify -SpotifyDirectory $SpotifyDirectory -Client (Join-Path $project 'client') -BackupRoot $backups -MarketplaceSource $MarketplaceSource
if ($Evidence) { $report | ConvertTo-Json | Set-Content -LiteralPath $Evidence -Encoding utf8 }
$report | Format-List
