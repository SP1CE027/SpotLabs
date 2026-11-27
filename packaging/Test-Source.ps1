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
foreach ($file in 'dependencies.json','compatibility.json','client/manifest.json','packaging/appearance.json') {
    $null = Get-Content -Raw -LiteralPath (Join-Path $project $file) | ConvertFrom-Json
}
