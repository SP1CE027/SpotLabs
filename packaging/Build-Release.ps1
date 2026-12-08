param(
    [string]$Cache = (Join-Path $env:LOCALAPPDATA 'SpotLabs/build-cache'),
    [string]$Output = (Join-Path $PSScriptRoot '../dist'),
    [string]$Compiler,
    [string]$UpdatePublicKey,
    [switch]$LocalAcceptance,
    [switch]$Prerelease
)
$ErrorActionPreference = 'Stop'
if ($LocalAcceptance -and $Prerelease) { throw 'Choose either -LocalAcceptance or -Prerelease.' }
$project = Split-Path $PSScriptRoot -Parent
$compatibility = Get-Content -LiteralPath (Join-Path $project 'compatibility.json') -Raw | ConvertFrom-Json
$release = $compatibility.release
if ($release -notmatch '^v(\d+\.\d+\.\d+)$') { throw 'Invalid package version.' }
$windowsVersion = "$($Matches[1]).0"
$artifactVersion = if ($compatibility.releaseVerified -eq $true -or $LocalAcceptance -or $Prerelease) { $release } else { "$release-preview" }
$Output = (New-Item -ItemType Directory -Force -Path $Output).FullName
$Cache = (New-Item -ItemType Directory -Force -Path $Cache).FullName
if (!$Compiler) {
    $candidates = @((Join-Path $env:LOCALAPPDATA 'Programs/Inno Setup 6/ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6/ISCC.exe'))
    $Compiler = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (!$Compiler -or !(Test-Path -LiteralPath $Compiler)) { throw 'Install Inno Setup 6.7.3 or specify -Compiler.' }
$compilerVersion = '6.7.3'
$desktopPowerShell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
& $desktopPowerShell -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File (Join-Path $PSScriptRoot 'Test-Source.ps1')
if ($LASTEXITCODE) { throw 'Windows PowerShell source checks failed.' }

& (Join-Path $project 'Build.ps1') -Cache $Cache
$work = (New-Item -ItemType Directory -Path (Join-Path $Cache ('package-' + [guid]::NewGuid().ToString('N')))).FullName
$payload = (New-Item -ItemType Directory -Path (Join-Path $work 'payload')).FullName
$null = New-Item -ItemType Directory -Path (Join-Path $payload 'packaging'),(Join-Path $payload 'bin')
foreach ($file in 'Manage.ps1','README.md','THIRD-PARTY.md','dependencies.json','compatibility.json') {
    Copy-Item -LiteralPath (Join-Path $project $file) -Destination $payload
}
$commit = git -C $project rev-parse --verify HEAD
if ($LASTEXITCODE -or $commit -cnotmatch '^[a-f0-9]{40}$') { throw 'The package must identify its source revision.' }
@{sourceRevision=$commit} | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $payload 'build-info.json') -Encoding ascii
if ($UpdatePublicKey) {
    $key = (Get-Content -LiteralPath $UpdatePublicKey -Raw).Trim()
    if ([Convert]::FromBase64String($key).Length -ne 32) { throw 'Expected a base64 Ed25519 public key.' }
    $key | Set-Content -LiteralPath (Join-Path $payload 'update-trust.pub') -Encoding ascii
}
foreach ($folder in 'client','docs','licenses') {
    Copy-Item -LiteralPath (Join-Path $project $folder) -Destination $payload -Recurse
}
$null = New-Item -ItemType Directory -Path (Join-Path $payload 'assets')
Get-ChildItem -LiteralPath (Join-Path $project 'assets') -File | Copy-Item -Destination (Join-Path $payload 'assets')
foreach ($file in 'Dependencies.ps1','Host.ps1','PE.ps1','Runtime.ps1','Install-SpotLabs.ps1','Start-SpotLabs.vbs','appearance.json','Downloader.ps1','downloader-windows.json','Marketplace.ps1','Preview.ps1','Update-Downloader.ps1','Maintenance.ps1','SpotifyVersions.ps1','SpotifyUpdateLock.ps1','Manage-Spotify.ps1','Update-SpotLabs.ps1','DesktopMaintenance.ps1') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination (Join-Path $payload 'packaging')
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'extension-conflicts.py') -Destination (Join-Path $payload 'packaging')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'extension-conflicts.json') -Destination (Join-Path $payload 'packaging/extension-conflicts-catalog.json')
$downloaderSource = Join-Path $project 'downloader'
$downloaderDestination = Join-Path $payload 'downloader'
foreach ($directory in 'scripts','scripts/plugins/music-local/yt_dlp_plugins/extractor','scripts/plugins/music-local/yt_dlp_plugins/postprocessor') {
    $null = New-Item -ItemType Directory -Path (Join-Path $downloaderDestination $directory) -Force
    Get-ChildItem -LiteralPath (Join-Path $downloaderSource $directory) -File -Filter '*.py' |
        Copy-Item -Destination (Join-Path $downloaderDestination $directory)
}
Copy-Item -LiteralPath (Join-Path $Cache 'bundle/LocalHiFi.exe') -Destination (Join-Path $payload 'bin')
$payloadZip = Join-Path $work 'SpotLabs-payload.zip'
Compress-Archive -Path (Join-Path $payload '*') -DestinationPath $payloadZip
Copy-Item -LiteralPath $payloadZip -Destination (Join-Path $Output "SpotLabs-$artifactVersion.zip") -Force
$previewArgs = @()
if ($compatibility.windowsCandidate -and $compatibility.releaseVerified -eq $false) {
    if ($compatibility.windowsCandidate -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw 'Invalid preview Spotify version.' }
    $previewArgs = @("/DPreviewSpotifyVersion=$($compatibility.windowsCandidate)")
}
$compilerLog = & $Compiler @previewArgs "/DPayload=$payload" "/DPayloadZip=$payloadZip" "/DArtwork=$(Join-Path $project 'assets')" "/DOutputPath=$Output" "/DProductVersion=$artifactVersion" "/DWindowsVersion=$windowsVersion" (Join-Path $PSScriptRoot 'SpotLabs.iss')
$compilerLog | Write-Host
if ($LASTEXITCODE -ne 0) { throw 'SpotLabs setup compilation failed.' }
if (($compilerLog -join "`n") -notmatch 'Inno Setup 6\.7\.3\b') { throw 'Expected Inno Setup 6.7.3 compiler engine.' }

$notices = Join-Path $Output 'THIRD-PARTY-NOTICES.txt'
Copy-Item -LiteralPath (Join-Path $project 'THIRD-PARTY.md') -Destination $notices -Force
foreach ($license in Get-ChildItem -LiteralPath (Join-Path $project 'licenses') -File) {
    Add-Content -LiteralPath $notices -Value ("`n" + $license.Name + "`n" + (Get-Content -LiteralPath $license.FullName -Raw))
}
$artifacts = foreach ($name in "SpotLabs-$artifactVersion.exe","SpotLabs-$artifactVersion.zip",'THIRD-PARTY-NOTICES.txt') {
    $file = Get-Item -LiteralPath (Join-Path $Output $name)
    [ordered]@{name=$name; bytes=$file.Length; sha256=(Get-FileHash -LiteralPath $file.FullName).Hash.ToLowerInvariant()}
}
$manifest = [ordered]@{
    product='SpotLabs'; version=$release; artifactVersion=$artifactVersion; windowsVersion=$windowsVersion
    architecture='windows-x64'; sourceRevision=$commit
    channel=$(if ($Prerelease) { 'prerelease' } elseif ($compatibility.releaseVerified) { 'stable' } elseif ($LocalAcceptance) { 'local-acceptance' } else { 'preview' })
    sourceDirty=[bool](git -C $project status --porcelain); signing='unsigned'; releaseVerified=$compatibility.releaseVerified
    backendVersion=$compatibility.backendVersion; backendProtocol=$compatibility.backendProtocol
    supportedSpotify=$compatibility.supportedSpotify; compiler=$compilerVersion
    installDownloads=(Get-Content -LiteralPath (Join-Path $project 'dependencies.json') -Raw | ConvertFrom-Json)
    downloaderDownloads=(Get-Content -LiteralPath (Join-Path $PSScriptRoot 'downloader-windows.json') -Raw | ConvertFrom-Json)
    artifacts=@($artifacts)
}
$manifest | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 (Join-Path $Output 'release-manifest.json')
$withManifest = $artifacts + @(@{name='release-manifest.json'; sha256=(Get-FileHash (Join-Path $Output 'release-manifest.json')).Hash.ToLowerInvariant()})
$withManifest | ForEach-Object { "$($_.sha256)  $($_.name)" } | Set-Content -Encoding ascii (Join-Path $Output 'SHA256SUMS.txt')
Write-Host "SpotLabs $artifactVersion packages are in $Output."
