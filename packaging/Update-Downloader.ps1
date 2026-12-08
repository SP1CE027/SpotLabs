param(
    [ValidateSet('Installed','Standalone')][string]$Scope = 'Installed',
    [string]$StandaloneRoot,
    [string]$CacheRoot = (Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/downloads')
)
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'Dependencies.ps1')
. (Join-Path $PSScriptRoot 'Downloader.ps1')
$root = if ($Scope -eq 'Installed') {
    Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/download-manager'
} elseif ($StandaloneRoot) {
    (Resolve-Path -LiteralPath $StandaloneRoot).Path
} else {
    Join-Path $project 'downloader'
}
$target = Join-Path $root 'bin/yt-dlp.exe'
if (!(Test-Path -LiteralPath $target -PathType Leaf)) {
    throw 'An existing SpotLabs downloader was not found. Install it through SpotLabs setup first.'
}
Initialize-SpotLabsDownloader -CacheRoot $CacheRoot -DataRoot $root -ExtractorOnly
