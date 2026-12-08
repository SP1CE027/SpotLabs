param(
    [Parameter(Mandatory)][string]$Output,
    [switch]$RequireRelease
)

$ErrorActionPreference = 'Stop'
$Output = (Resolve-Path -LiteralPath $Output).Path
$manifest = Get-Content -LiteralPath (Join-Path $Output 'release-manifest.json') -Raw | ConvertFrom-Json
if ($RequireRelease -and ($manifest.releaseVerified -ne $true -or $manifest.sourceDirty -ne $false)) {
    throw 'Stable artifacts require an approved, clean source revision.'
}
if ($manifest.sourceRevision -cnotmatch '^[a-f0-9]{40}$') { throw 'The packaged source revision is invalid.' }
if ($RequireRelease) {
    $sourceRevision = git -C (Split-Path $PSScriptRoot -Parent) rev-parse HEAD
    if ($LASTEXITCODE -or $manifest.sourceRevision -cne $sourceRevision) { throw 'Artifacts must match the checked-out release revision.' }
}

$checksums = @{}
foreach ($line in Get-Content -LiteralPath (Join-Path $Output 'SHA256SUMS.txt')) {
    if ($line -notmatch '^([a-fA-F0-9]{64})  ([A-Za-z0-9][A-Za-z0-9.-]*)$' -or $checksums.ContainsKey($Matches[2])) {
        throw 'The checksum file contains an invalid or duplicate entry.'
    }
    $checksums[$Matches[2]] = $Matches[1]
}

$artifacts = @($manifest.artifacts | Where-Object { $_ })
if ($manifest.artifact) { $artifacts += $manifest.artifact }
if (!$artifacts.Count) { throw 'The manifest does not list any artifacts.' }
foreach ($artifact in $artifacts) {
    $name = [string]$artifact.name
    if (!$checksums.ContainsKey($name) -or $checksums[$name] -ne $artifact.sha256) {
        throw "Manifest and checksum entries disagree for $name."
    }
    $file = Get-Item -LiteralPath (Join-Path $Output $name)
    if ($file.PSIsContainer -or $file.Length -ne $artifact.bytes) { throw "Size mismatch for $name." }
    $requiredEntries = switch -Regex ($name) {
        '\.zip$' { 'Manage.ps1'; 'build-info.json'; 'bin/LocalHiFi.exe'; 'packaging/Install-SpotLabs.ps1'; 'packaging/PE.ps1'; 'packaging/Manage-Spotify.ps1'; 'packaging/Update-SpotLabs.ps1'; 'packaging/DesktopMaintenance.ps1'; 'packaging/SpotifyUpdateLock.ps1'; 'packaging/extension-conflicts.py'; 'packaging/extension-conflicts-catalog.json'; 'docs/MANUAL-ACCEPTANCE.md'; 'licenses/Spicetify-CLI.txt'; 'licenses/StarryNight.txt'; 'downloader/scripts/worker.py'; 'downloader/scripts/ogg_metadata.py' }
        '\.tar\.gz$' { 'bin/spotlabs-backend'; 'build-info.json'; 'appearance.json'; 'install-backend.sh'; 'setup-linux.py'; 'extension-conflicts.py'; 'extension-conflicts-catalog.json'; 'manage-backend.py'; 'manage-spotify.py'; 'manage-arch.py'; 'spotlabs-desktop.py'; 'update-spotlabs.py'; 'desktop-maintenance.py'; 'docs/MANUAL-ACCEPTANCE.md'; 'licenses/Spicetify-CLI.txt'; 'licenses/StarryNight.txt'; 'downloader/scripts/worker.py'; 'downloader/scripts/ogg_metadata.py' }
    }
    if (!$requiredEntries) { continue }
    $entries = & tar -tf $file.FullName | ForEach-Object { $_.Replace('\','/') -replace '^\./', '' }
    if ($LASTEXITCODE) { throw "Cannot read $name." }
    foreach ($entry in $requiredEntries) {
        if ($entries -cnotcontains $entry) { throw "$name is missing $entry." }
    }
    foreach ($entry in $entries) {
        if ($entry -match '(^/|^[A-Za-z]:|(^|/)\.\.(/|$)|(^|/)\.git(/|$)|(^|/)(Spotify\.exe|Spotify\.dll|config-xpui\.ini|config\.json|Cookies|Login Data|[^/]+\.(spa|log|sqlite3?|db|pyc))$|^downloader/(bin|backups|cache|config|logs|state|temp)(/|$))') {
            throw "$name contains an unsafe or private path: $entry"
        }
    }
}

foreach ($name in $checksums.Keys) {
    if ((Get-FileHash -LiteralPath (Join-Path $Output $name) -Algorithm SHA256).Hash -ne $checksums[$name]) {
        throw "Checksum mismatch for $name."
    }
}
Write-Host "Verified artifact sizes, hashes and archive contents for SpotLabs $($manifest.version) $($manifest.architecture)."
