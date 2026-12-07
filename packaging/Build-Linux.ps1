param(
    [string]$Go = 'go',
    [string]$Output = (Join-Path $PSScriptRoot '../dist/linux-development')
)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$compatibility = Get-Content -LiteralPath (Join-Path $project 'compatibility.json') -Raw | ConvertFrom-Json
$release = $compatibility.release
if ($release -notmatch '^v\d+(?:\.\d+){0,2}-dev$') { throw 'This command packages the development Linux backend.' }
$Output = (New-Item -ItemType Directory -Path $Output -Force).FullName
$payload = (New-Item -ItemType Directory -Path (Join-Path $Output ('stage-' + [guid]::NewGuid().ToString('N')))).FullName
$binary = (New-Item -ItemType Directory -Path (Join-Path $payload 'bin')).FullName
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
} finally { Pop-Location }

foreach ($folder in 'client','docs','licenses') {
    Copy-Item -LiteralPath (Join-Path $project $folder) -Destination $payload -Recurse
}
foreach ($file in 'compatibility.json','THIRD-PARTY.md') {
    Copy-Item -LiteralPath (Join-Path $project $file) -Destination $payload
}
foreach ($file in 'install-backend.sh','run-backend.sh') {
    $source = Join-Path $PSScriptRoot "linux/$file"
    $lf = [IO.File]::ReadAllText($source).Replace([string]([char]13)+[char]10,[string][char]10)
    [IO.File]::WriteAllText((Join-Path $payload $file),$lf,[Text.UTF8Encoding]::new($false))
}
$archive = Join-Path $Output "SpotLabs-$release-linux-x64.tar.gz"
& tar -czf $archive -C $payload .
if ($LASTEXITCODE) { throw 'Linux bundle creation failed.' }
$hash = (Get-FileHash -LiteralPath $archive).Hash.ToLowerInvariant()
"$hash  $(Split-Path $archive -Leaf)" | Set-Content -LiteralPath (Join-Path $Output 'SHA256SUMS.txt') -Encoding ascii
$manifest = [ordered]@{
    product='SpotLabs'; version=$release; architecture='linux-x64'; sourceRevision=(git -C $project rev-parse HEAD)
    sourceDirty=[bool](git -C $project status --porcelain); releaseVerified=$false; approvedSpotify=@()
    backendVersion=$compatibility.backendVersion; backendProtocol=$compatibility.backendProtocol
    artifact=@{name=(Split-Path $archive -Leaf);bytes=(Get-Item -LiteralPath $archive).Length;sha256=$hash}
}
$manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $Output 'release-manifest.json') -Encoding utf8
Write-Host "Linux development backend built at $archive"
