param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Options)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'bin\python\python.exe'
$scripts = $PSScriptRoot
$shared = $Options -contains '--spotlabs-profile'
if ($shared) {
    $Options = @($Options | Where-Object { $_ -ne '--spotlabs-profile' })
    $spotLabsConfigPath = Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/config.json'
    if (!(Test-Path -LiteralPath $spotLabsConfigPath -PathType Leaf)) { throw 'Install SpotLabs before selecting its downloader profile.' }
    $configuration = (Get-Content -LiteralPath $spotLabsConfigPath -Raw | ConvertFrom-Json).Downloader
    foreach ($path in @($configuration.Data, $configuration.Saves, $configuration.Python, $configuration.Worker)) {
        if (!$path -or ![IO.Path]::IsPathRooted($path)) { throw 'SpotLabs downloader settings are incomplete.' }
    }
    $python = $configuration.Python
    $scripts = Split-Path -Parent $configuration.Worker
    $root = $configuration.Data
    $env:SPOTLABS_DOWNLOADER_DATA = $root
    $env:SPOTLABS_DOWNLOADER_SAVES = $configuration.Saves
    if (!(Test-Path -LiteralPath $python -PathType Leaf) -or !(Test-Path -LiteralPath (Join-Path $scripts 'music.py') -PathType Leaf)) {
        throw 'Repair the installed SpotLabs downloader before opening its shared terminal profile.'
    }
}
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:TEMP = Join-Path $root 'temp'
$env:TMP = $env:TEMP
$update = $Options -contains '--update-dependencies'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $existingPython = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $existingPython) { throw 'The portable Python runtime is missing and no existing Python is available to repair it.' }
    & $existingPython.Source -B (Join-Path $PSScriptRoot 'dependencies.py') --bootstrap
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
if ($update) {
    $entry = Join-Path $scripts 'dependencies.py'
    $Options = @('--update')
} else {
    $entry = Join-Path $scripts 'music.py'
}
& $python -I -B -c 'import runpy, sys; sys.path.insert(0, sys.argv[1]); sys.argv = sys.argv[2:]; runpy.run_path(sys.argv[0], run_name=''__main__'')' $scripts $entry @Options
exit $LASTEXITCODE
