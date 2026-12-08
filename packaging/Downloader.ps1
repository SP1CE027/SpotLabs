function Get-SpotLabsDownloaderArchives([string]$CacheRoot, $Pins) {
    $archives = @{}
    foreach ($entry in $Pins.PSObject.Properties) {
        $pin = $entry.Value
        $filename = Split-Path ([Uri]$pin.url).AbsolutePath -Leaf
        $destination = Join-Path $CacheRoot ($pin.sha256.Substring(0, 12) + '-' + $filename)
        Get-PinnedFile $pin.url $pin.sha256 $destination
        $archives[$entry.Name] = $destination
    }
    return $archives
}

function Invoke-SpotLabsPreparedTools([string]$DataRoot, [string]$Python, [string]$ScriptsRoot, [string]$Staging, $Tools) {
    $manifest = Join-Path $Staging 'verified-tools.json'
    [IO.File]::WriteAllText($manifest, ($Tools | ConvertTo-Json -Depth 3), [Text.UTF8Encoding]::new($false))
    $previous = $env:SPOTLABS_DOWNLOADER_DATA
    try {
        $env:SPOTLABS_DOWNLOADER_DATA = $DataRoot
        $runner = 'import runpy,sys; sys.path.insert(0,sys.argv[1]); sys.argv=sys.argv[2:]; runpy.run_path(sys.argv[0],run_name=''__main__'')'
        & $Python -I -B -c $runner $ScriptsRoot (Join-Path $ScriptsRoot 'dependencies.py') --install-prepared $Staging
        if ($LASTEXITCODE) { throw 'Downloader update did not pass verification. Previously installed tools were retained or restored.' }
    } finally {
        [Environment]::SetEnvironmentVariable('SPOTLABS_DOWNLOADER_DATA', $previous, 'Process')
    }
}

function Initialize-SpotLabsDownloader(
    [string]$CacheRoot, [string]$DataRoot, [string]$NativeBundle,
    [string]$ScriptsRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) 'downloader/scripts'),
    [switch]$ExtractorOnly
) {
    $pins = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'downloader-windows.json') -Raw | ConvertFrom-Json
    $python = Join-Path $DataRoot 'bin/python/python.exe'
    if ($ExtractorOnly -and !(Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'The existing downloader Python runtime is required for an extractor-only update.'
    }
    $bin = (New-Item -ItemType Directory -Path (Join-Path $DataRoot 'bin') -Force).FullName
    $cachePath = (New-Item -ItemType Directory -Path (Join-Path $CacheRoot 'downloader') -Force).FullName
    $stamp = [guid]::NewGuid().ToString('N')
    $staging = (New-Item -ItemType Directory -Path (Join-Path $cachePath $stamp)).FullName
    try {
        $selected = [pscustomobject]@{ytDlp=$pins.ytDlp}
        if (!$ExtractorOnly) {
            Add-Member -InputObject $selected -NotePropertyName deno -NotePropertyValue $pins.deno
            if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
                Add-Member -InputObject $selected -NotePropertyName python -NotePropertyValue $pins.python
                Add-Member -InputObject $selected -NotePropertyName mutagen -NotePropertyValue $pins.mutagen
            }
        }
        $archives = Get-SpotLabsDownloaderArchives $cachePath $selected
        if ($archives.ContainsKey('python')) {
            $pythonFolder = Join-Path $staging 'python'
            Expand-Archive -LiteralPath $archives.python -DestinationPath $pythonFolder
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            [IO.Compression.ZipFile]::ExtractToDirectory($archives.mutagen, (Join-Path $pythonFolder 'packages'))
            $pth = Get-ChildItem -LiteralPath $pythonFolder -Filter 'python*._pth' -File | Select-Object -First 1
            if (!$pth) { throw 'Embedded Python search path file is missing.' }
            Add-Content -LiteralPath $pth.FullName -Encoding ascii -Value 'packages'
            & (Join-Path $pythonFolder 'python.exe') -I -B -c 'import ssl, sqlite3, mutagen'
            if ($LASTEXITCODE) { throw 'Downloader Python validation failed.' }
            Move-Item -LiteralPath $pythonFolder -Destination (Join-Path $bin 'python')
        }

        Copy-Item -LiteralPath $archives.ytDlp -Destination (Join-Path $staging 'yt-dlp.exe')
        $targets = [ordered]@{
            'yt-dlp.exe' = @{ sha256=$pins.ytDlp.sha256; version=$pins.ytDlp.version }
        }
        if (!$ExtractorOnly) {
            $deno = Join-Path $staging 'deno'
            Expand-Archive -LiteralPath $archives.deno -DestinationPath $deno
            Copy-Item -LiteralPath (Join-Path $deno 'deno.exe') -Destination $staging
            foreach ($name in 'ffmpeg.exe','ffprobe.exe') {
                Copy-Item -LiteralPath (Join-Path $NativeBundle $name) -Destination $staging
            }
            foreach ($name in 'deno.exe','ffmpeg.exe','ffprobe.exe') {
                $targets[$name] = @{ sha256=(Get-SpotLabsHash (Join-Path $staging $name)).ToLowerInvariant() }
            }
        }
        Invoke-SpotLabsPreparedTools $DataRoot $python $ScriptsRoot $staging $targets
    } finally {
        $stage = Get-Item -LiteralPath $staging -ErrorAction SilentlyContinue
        if ($stage -and $stage.FullName -eq (Join-Path $cachePath $stamp) -and
            !($stage.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Remove-Item -LiteralPath $stage.FullName -Recurse -Force
        }
    }
}
