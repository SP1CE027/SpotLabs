function Get-SpotLabsHash([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
    finally { $sha.Dispose(); $stream.Dispose() }
}

function Get-PinnedFile([string]$Url, [string]$Sha256, [string]$Target) {
    if ((Test-Path -LiteralPath $Target) -and (Get-SpotLabsHash $Target) -eq $Sha256) { return }
    $pending = "$Target.download"
    try {
        & curl.exe --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 15 --max-time 360 --output $pending $Url
        if ($LASTEXITCODE -or (Get-SpotLabsHash $pending) -ne $Sha256) {
            throw "Download integrity check failed for $(Split-Path $Target -Leaf)."
        }
        Move-Item -LiteralPath $pending -Destination $Target -Force
    } finally {
        if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending }
    }
}

function Get-BuildInput([string]$Name, [string]$Marker) {
    $entry = $locked.$Name
    $archive = Join-Path $Cache (Split-Path ([Uri]$entry.url).AbsolutePath -Leaf)
    $destination = Join-Path $Cache "$Name-$($entry.sha256.Substring(0, 12))"
    Get-PinnedFile $entry.url $entry.sha256 $archive
    if (!(Test-Path -LiteralPath (Join-Path $destination $Marker))) {
        $pending = New-Item -ItemType Directory -Path (Join-Path $Cache ([guid]::NewGuid().ToString('N')))
        & tar.exe -xf $archive -C $pending.FullName
        if ($LASTEXITCODE -or !(Test-Path -LiteralPath (Join-Path $pending $Marker))) { throw "Extraction failed for $Name." }
        if (Test-Path -LiteralPath $destination) { throw "$Name has an incomplete extracted cache at $destination." }
        Move-Item -LiteralPath $pending.FullName -Destination $destination
    }
    return $destination
}

function Copy-NativeRuntime {
    $sp = Get-BuildInput 'spicetify' 'spicetify.exe'
    $mpv = Get-BuildInput 'mpv' 'libmpv-2.dll'
    $ffdir = 'ffmpeg-n8.1.3-41-ga8029b6528-win64-lgpl-8.1/bin'
    $ffbin = Join-Path (Get-BuildInput 'ffmpeg' "$ffdir/ffprobe.exe") $ffdir
    $null = New-Item -ItemType Directory -Force $bundle, $spRuntime
    Copy-Item -LiteralPath (Join-Path $mpv 'libmpv-2.dll') -Destination $bundle -Force
    Copy-Item -LiteralPath (Join-Path $ffbin 'ffprobe.exe'), (Join-Path $ffbin 'ffmpeg.exe') -Destination $bundle -Force
    Copy-Item -Path (Join-Path $sp '*') -Destination $spRuntime -Recurse -Force
}
