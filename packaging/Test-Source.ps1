$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
foreach ($file in Get-ChildItem -LiteralPath $project -Recurse -File -Filter '*.ps1' | Where-Object FullName -NotMatch '[\\/](dist|evidence)[\\/]') {
    $tokens = $null; $errors = $null
    $null = [Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
    if ($errors) { throw "$($file.Name): $($errors.Message -join ', ')" }
}
foreach ($file in Get-ChildItem (Join-Path $project 'client') -Filter '*.js') {
    & node --check $file.FullName
    if ($LASTEXITCODE) { throw "JavaScript syntax check failed for $($file.Name)." }
}
& node --test (Join-Path $project 'tests/client-transport.test.cjs')
if ($LASTEXITCODE) { throw 'Client transport regression tests failed.' }
foreach ($file in 'dependencies.json','compatibility.json','client/manifest.json','packaging/appearance.json','packaging/downloader-windows.json') {
    $null = Get-Content -Raw -LiteralPath (Join-Path $project $file) | ConvertFrom-Json
}
