function Initialize-SpotLabsDownloader([string]$CacheRoot, [string]$DataRoot, [string]$NativeBundle) {
    $pins = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'downloader-windows.json') -Raw | ConvertFrom-Json
    $python = Join-Path $DataRoot 'bin/python/python.exe'
    $bin = (New-Item -ItemType Directory -Path (Join-Path $DataRoot 'bin') -Force).FullName
    $cachePath = (New-Item -ItemType Directory -Path (Join-Path $CacheRoot 'downloader') -Force).FullName
    $staging = (New-Item -ItemType Directory -Path (Join-Path $cachePath ([guid]::NewGuid().ToString('N')))).FullName
    foreach ($entry in $pins.PSObject.Properties) {
        $pin = $entry.Value
        $filename = Split-Path ([Uri]$pin.url).AbsolutePath -Leaf
        # Download a separate cache file for each pin. Reused downloads are always verified.
        Get-PinnedFile $pin.url $pin.sha256 (Join-Path $cachePath $filename)
    }
    $pythonFolder = Join-Path $staging 'python'
    $denoFolder = Join-Path $staging 'deno'
    if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
        Expand-Archive -LiteralPath (Join-Path $cachePath 'python-3.14.10-embed-amd64.zip') -DestinationPath $pythonFolder
        $wheel = Join-Path $cachePath 'mutagen-1.47.0-py3-none-any.whl'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($wheel, (Join-Path $pythonFolder 'packages'))
        $pth = Get-ChildItem -LiteralPath $pythonFolder -Filter 'python*._pth' -File | Select-Object -First 1
        if (!$pth) { throw 'Embedded Python search path file is missing.' }
        Add-Content -LiteralPath $pth.FullName -Encoding ascii -Value 'packages'
        & (Join-Path $pythonFolder 'python.exe') -I -B -c 'import ssl, sqlite3, mutagen'
        if ($LASTEXITCODE) { throw 'Downloader Python validation failed.' }
        Move-Item -LiteralPath $pythonFolder -Destination (Join-Path $bin 'python')
    }
    foreach ($name in 'ffmpeg.exe','ffprobe.exe') {
        $target = Join-Path $bin $name
        if (!(Test-Path -LiteralPath $target -PathType Leaf)) {
            Copy-Item -LiteralPath (Join-Path $NativeBundle $name) -Destination $target
        }
    }
    $ytDlp = Join-Path $bin 'yt-dlp.exe'
    if (!(Test-Path -LiteralPath $ytDlp -PathType Leaf)) {
        Copy-Item -LiteralPath (Join-Path $cachePath 'yt-dlp.exe') -Destination $ytDlp
    }
    $deno = Join-Path $bin 'deno.exe'
    if (!(Test-Path -LiteralPath $deno -PathType Leaf)) {
        Expand-Archive -LiteralPath (Join-Path $cachePath 'deno-x86_64-pc-windows-msvc.zip') -DestinationPath $denoFolder
        Copy-Item -LiteralPath (Join-Path $denoFolder 'deno.exe') -Destination $deno
    }
    foreach ($tool in $ytDlp,$deno) {
        & $tool --version | Out-Null
        if ($LASTEXITCODE) { throw "Downloader tool validation failed for $(Split-Path $tool -Leaf)." }
    }
}
