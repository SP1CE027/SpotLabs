param([string]$Cache = (Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/build-cache'))
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $Cache | Out-Null
$Cache = (Resolve-Path -LiteralPath $Cache).Path
$locked = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'dependencies.json') | ConvertFrom-Json

. (Join-Path $PSScriptRoot 'packaging/Dependencies.ps1')
$go = Join-Path (Get-BuildInput 'go' 'go/bin/go.exe') 'go/bin/go.exe'
$bundle = Join-Path $Cache 'bundle'
$spRuntime = Join-Path $Cache 'spicetify-runtime'
New-Item -ItemType Directory -Force $bundle, $spRuntime | Out-Null
Push-Location (Join-Path $PSScriptRoot 'backend')
try {
    & $go mod verify
    if ($LASTEXITCODE) { throw 'Go dependency verification failed.' }
    & $go test -vet=off .
    if ($LASTEXITCODE) { throw 'Backend tests failed.' }
    & $go build -mod=readonly -trimpath -ldflags '-H=windowsgui -buildid=' -o (Join-Path $bundle 'LocalHiFi.exe') .
    if ($LASTEXITCODE) { throw 'Backend compilation failed.' }
} finally {
    Pop-Location
}
Copy-NativeRuntime
Write-Host "Backend bundle built in $bundle"
