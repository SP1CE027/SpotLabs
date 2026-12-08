param(
    [string]$Go = 'go',
    [string]$Output = (Join-Path $PSScriptRoot '../dist/linux-development'),
    [string]$UpdatePublicKey,
    [switch]$LocalAcceptance,
    [switch]$Prerelease
)

$ErrorActionPreference = 'Stop'
if ($LocalAcceptance -and $Prerelease) { throw 'Choose either -LocalAcceptance or -Prerelease.' }
$project = Split-Path $PSScriptRoot -Parent
$compatibility = Get-Content -LiteralPath (Join-Path $project 'compatibility.json') -Raw | ConvertFrom-Json
$release = $compatibility.release
if ($release -notmatch '^v\d+(?:\.\d+){0,2}(?:-dev)?$') { throw 'Invalid package version.' }
$approved = @($compatibility.linuxApproved + $compatibility.linuxArchApproved | Where-Object { $_ })
$verified = $compatibility.releaseVerified -eq $true -and $approved.Count -gt 0
$channelSuffix = if ($verified -or $LocalAcceptance -or $Prerelease -or $release.EndsWith('-dev')) { '' } else { '-experimental' }
$Output = (New-Item -ItemType Directory -Path $Output -Force).FullName
$payload = (New-Item -ItemType Directory -Path (Join-Path $Output ('stage-' + [guid]::NewGuid().ToString('N')))).FullName
$binary = (New-Item -ItemType Directory -Path (Join-Path $payload 'bin')).FullName
$previous = @{GOTOOLCHAIN=$env:GOTOOLCHAIN; GOOS=$env:GOOS; GOARCH=$env:GOARCH; CGO_ENABLED=$env:CGO_ENABLED}
Push-Location (Join-Path $project 'backend')
try {
    $env:GOTOOLCHAIN = 'local'
    $env:GOOS = 'linux'
    $env:GOARCH = 'amd64'
    $env:CGO_ENABLED = '0'
    & $Go mod verify
    if ($LASTEXITCODE) { throw 'Go mod verification failed.' }
    & $Go build -mod=readonly -trimpath -ldflags '-buildid=' -o (Join-Path $binary 'spotlabs-backend') .
    if ($LASTEXITCODE) { throw 'Linux backend build failed.' }
} finally {
    Pop-Location
    foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') }
}

foreach ($folder in 'client','docs','licenses') {
    Copy-Item -LiteralPath (Join-Path $project $folder) -Destination $payload -Recurse
}
foreach ($file in 'compatibility.json','dependencies.json','THIRD-PARTY.md') {
    Copy-Item -LiteralPath (Join-Path $project $file) -Destination $payload
}
$revision = git -C $project rev-parse --verify HEAD
if ($LASTEXITCODE -or $revision -cnotmatch '^[a-f0-9]{40}$') { throw 'The package must identify its source revision.' }
@{sourceRevision=$revision} | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $payload 'build-info.json') -Encoding ascii
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'appearance.json') -Destination $payload
if ($UpdatePublicKey) {
    $key = (Get-Content -LiteralPath $UpdatePublicKey -Raw).Trim()
    if ([Convert]::FromBase64String($key).Length -ne 32) { throw 'Expected a base64 Ed25519 public key.' }
    $key | Set-Content -LiteralPath (Join-Path $payload 'update-trust.pub') -Encoding ascii
}
foreach ($file in 'install-backend.sh','run-backend.sh','manage-backend.py','manage-spotify.py','manage-arch.py','spotlabs-desktop.py','update-spotlabs.py','desktop-maintenance.py','setup-linux.py') {
    $source = Join-Path $PSScriptRoot "linux/$file"
    $lf = [IO.File]::ReadAllText($source).Replace([string]([char]13)+[char]10,[string][char]10)
    [IO.File]::WriteAllText((Join-Path $payload $file),$lf,[Text.UTF8Encoding]::new($false))
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'extension-conflicts.py') -Destination $payload
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'extension-conflicts.json') -Destination (Join-Path $payload 'extension-conflicts-catalog.json')
foreach ($directory in 'scripts','scripts/plugins/music-local/yt_dlp_plugins/extractor','scripts/plugins/music-local/yt_dlp_plugins/postprocessor') {
    $destination = (New-Item -ItemType Directory -Path (Join-Path $payload "downloader/$directory") -Force).FullName
    Get-ChildItem -LiteralPath (Join-Path $project "downloader/$directory") -File -Filter '*.py' |
        Copy-Item -Destination $destination
}
$archive = Join-Path $Output "SpotLabs-$release-linux-x64$channelSuffix.tar.gz"
& tar --format=ustar -czf $archive -C $payload .
if ($LASTEXITCODE) { throw 'Linux bundle creation failed.' }
$hash = (Get-FileHash -LiteralPath $archive).Hash.ToLowerInvariant()
$manifest = [ordered]@{
    product='SpotLabs'; version=$release; architecture='linux-x64'; sourceRevision=$revision
    sourceDirty=[bool](git -C $project status --porcelain); releaseVerified=$verified; approvedSpotify=$approved
    support=$(if ($verified) { 'verified' } else { 'experimental' })
    channel=$(if ($Prerelease) { 'prerelease' } elseif ($verified) { 'stable' } elseif ($LocalAcceptance) { 'local-acceptance' } else { 'experimental' })
    backendVersion=$compatibility.backendVersion; backendProtocol=$compatibility.backendProtocol
    artifact=@{name=(Split-Path $archive -Leaf);bytes=(Get-Item -LiteralPath $archive).Length;sha256=$hash}
}
$metadata = Join-Path $Output 'release-manifest.json'
$manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $metadata -Encoding utf8
$metadataHash = (Get-FileHash -LiteralPath $metadata).Hash.ToLowerInvariant()
$notices = Join-Path $Output 'THIRD-PARTY-NOTICES.txt'
Copy-Item -LiteralPath (Join-Path $project 'THIRD-PARTY.md') -Destination $notices
foreach ($license in Get-ChildItem -LiteralPath (Join-Path $project 'licenses') -File) {
    Add-Content -LiteralPath $notices -Value ("`n" + $license.Name + "`n" + (Get-Content -LiteralPath $license.FullName -Raw))
}
$noticeHash = (Get-FileHash -LiteralPath $notices).Hash.ToLowerInvariant()
@("$hash  $(Split-Path $archive -Leaf)", "$metadataHash  $(Split-Path $metadata -Leaf)", "$noticeHash  $(Split-Path $notices -Leaf)") |
    Set-Content -LiteralPath (Join-Path $Output 'SHA256SUMS.txt') -Encoding ascii
Write-Host "Linux $($manifest.support) bundle built at $archive"
