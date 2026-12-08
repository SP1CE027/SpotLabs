param(
    [Parameter(Mandatory)][string]$WindowsOutput,
    [Parameter(Mandatory)][string]$LinuxOutput,
    [string]$Output = (Join-Path $PSScriptRoot '../dist/public-v26.12.8')
)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$compatibility = Get-Content -LiteralPath (Join-Path $project 'compatibility.json') -Raw | ConvertFrom-Json
$version = [string]$compatibility.release
if ($version -cne 'v26.12.8') { throw 'The public asset names in this assembler are pinned to v26.12.8.' }
$WindowsOutput = (Resolve-Path -LiteralPath $WindowsOutput).Path
$LinuxOutput = (Resolve-Path -LiteralPath $LinuxOutput).Path
$Output = [IO.Path]::GetFullPath($Output)
if (Test-Path -LiteralPath $Output) {
    if (Get-ChildItem -LiteralPath $Output -Force | Select-Object -First 1) { throw "Public release output must be empty: $Output" }
} else { $null = New-Item -ItemType Directory -Path $Output -Force }

$windowsManifest = Get-Content -LiteralPath (Join-Path $WindowsOutput 'release-manifest.json') -Raw | ConvertFrom-Json
$linuxManifest = Get-Content -LiteralPath (Join-Path $LinuxOutput 'release-manifest.json') -Raw | ConvertFrom-Json
$revision = (git -C $project rev-parse --verify HEAD).Trim()
if ($LASTEXITCODE -or $revision -cnotmatch '^[a-f0-9]{40}$') { throw 'Could not identify the source revision.' }
foreach ($manifest in @($windowsManifest, $linuxManifest)) {
    if ($manifest.product -cne 'SpotLabs' -or $manifest.version -cne $version -or
        $manifest.sourceRevision -cne $revision -or $manifest.sourceDirty -ne $false -or
        $manifest.releaseVerified -ne $false -or $manifest.channel -cne 'prerelease') {
        throw 'Both platform builds must be clean, from this source revision, and explicitly marked prerelease.'
    }
}
if ($windowsManifest.architecture -cne 'windows-x64' -or $linuxManifest.architecture -cne 'linux-x64' -or
    $windowsManifest.artifactVersion -cne $version -or $windowsManifest.windowsVersion -cne '26.12.8.0' -or
    $linuxManifest.artifact.name -cne 'SpotLabs-v26.12.8-linux-x64.tar.gz') {
    throw 'A platform manifest has an incorrect artifact name, architecture or Windows product version.'
}

$names = @('SpotLabs-v26.12.8.exe', 'SpotLabs-v26.12.8.zip', 'SpotLabs-v26.12.8-linux-x64.tar.gz', 'THIRD-PARTY-NOTICES.txt')
$noticeWindows = Get-Content -LiteralPath (Join-Path $WindowsOutput 'THIRD-PARTY-NOTICES.txt') -Raw
$noticeLinux = Get-Content -LiteralPath (Join-Path $LinuxOutput 'THIRD-PARTY-NOTICES.txt') -Raw
if ($noticeWindows -cne $noticeLinux) { throw 'Windows and Linux third-party notices differ; reconcile them before publication.' }
$sources = @{
    'SpotLabs-v26.12.8.exe' = Join-Path $WindowsOutput 'SpotLabs-v26.12.8.exe'
    'SpotLabs-v26.12.8.zip' = Join-Path $WindowsOutput 'SpotLabs-v26.12.8.zip'
    'SpotLabs-v26.12.8-linux-x64.tar.gz' = Join-Path $LinuxOutput 'SpotLabs-v26.12.8-linux-x64.tar.gz'
    'THIRD-PARTY-NOTICES.txt' = Join-Path $WindowsOutput 'THIRD-PARTY-NOTICES.txt'
}
$artifacts = foreach ($name in $names) {
    $source = $sources[$name]
    if (!(Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing release asset: $name" }
    $destination = Join-Path $Output $name
    Copy-Item -LiteralPath $source -Destination $destination
    $file = Get-Item -LiteralPath $destination
    [ordered]@{name=$name; bytes=$file.Length; sha256=(Get-FileHash -LiteralPath $destination).Hash.ToLowerInvariant()}
}

$manifest = [ordered]@{
    schemaVersion=1; product='SpotLabs'; version=$version; tag=$version; channel='prerelease'; prerelease=$true
    sourceRevision=$revision; sourceDirty=$false; releaseVerified=$false; signing='unsigned'
    automaticProductionUpdates='disabled-no-publisher-key'; windowsVersion='26.12.8.0'
    architecture='multi-platform'; platforms=@($windowsManifest, $linuxManifest); artifacts=@($artifacts)
}
$manifestPath = Join-Path $Output 'release-manifest.json'
$manifest | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $manifestPath -Encoding utf8
$checksumEntries = @($artifacts) + @([ordered]@{name='release-manifest.json'; bytes=(Get-Item -LiteralPath $manifestPath).Length; sha256=(Get-FileHash -LiteralPath $manifestPath).Hash.ToLowerInvariant()})
$checksumText = ($checksumEntries | ForEach-Object { "$($_.sha256)  $($_.name)" }) -join "`n"
[IO.File]::WriteAllText((Join-Path $Output 'SHA256SUMS.txt'), $checksumText + "`n", [Text.Encoding]::ASCII)

foreach ($entry in $checksumEntries) {
    $file = Join-Path $Output $entry.name
    if ((Get-Item -LiteralPath $file).Length -ne $entry.bytes -or
        (Get-FileHash -LiteralPath $file).Hash.ToLowerInvariant() -cne $entry.sha256) {
        throw "Release asset failed its final size or SHA-256 check: $($entry.name)"
    }
}
Write-Host "Assembled public $version prerelease from clean source $revision at $Output."
