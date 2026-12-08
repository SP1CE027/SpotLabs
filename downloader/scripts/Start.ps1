param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Options)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'bin\python\python.exe'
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
    & $python -B (Join-Path $PSScriptRoot 'dependencies.py') --update
} else {
    & $python -B (Join-Path $PSScriptRoot 'music.py') @Options
}
exit $LASTEXITCODE
