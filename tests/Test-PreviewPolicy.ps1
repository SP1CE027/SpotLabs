$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
. (Join-Path $project 'packaging/Host.ps1')
$manifest = Get-Content -LiteralPath (Join-Path $project 'compatibility.json') -Raw | ConvertFrom-Json
$fixture = [pscustomobject]@{ VersionInfo = [pscustomobject]@{ProductVersion=$manifest.windowsCandidate} }

$available = Get-SpotifyCompatibility $fixture $manifest
if ($available.State -ne 'preview-available' -or $available.Supported) { throw 'Candidate did not require consent.' }
$enabled = Get-SpotifyCompatibility $fixture $manifest $manifest.windowsCandidate
if ($enabled.State -ne 'preview-enabled' -or !$enabled.Supported) { throw 'The exact candidate could not be enabled.' }

$fixture.VersionInfo.ProductVersion = '99.99.99.99'
if ((Get-SpotifyCompatibility $fixture $manifest $manifest.windowsCandidate).Supported) { throw 'Consent authorized a different Spotify build.' }
$fixture.VersionInfo.ProductVersion = $manifest.windowsCandidate
$manifest.releaseVerified = $true
if ((Get-SpotifyCompatibility $fixture $manifest $manifest.windowsCandidate).Supported) { throw 'Preview consent applied to a stable package.' }
$fixture.VersionInfo.ProductVersion = $manifest.verifiedSpotLabs[0]
if (!(Get-SpotifyCompatibility $fixture $manifest).Supported) { throw 'Previously supported Windows build was rejected.' }
Write-Host 'Candidate consent, version boundaries and stable compatibility passed.'
