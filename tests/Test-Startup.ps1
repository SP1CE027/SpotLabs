param(
    [Parameter(Mandatory)][string]$Bundle,
    [string]$LegacyBackend
)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
. (Join-Path $project 'packaging/Runtime.ps1')
$compatibility = Get-Content -LiteralPath (Join-Path $project 'compatibility.json') -Raw | ConvertFrom-Json
$bundlePath = (Resolve-Path -LiteralPath $Bundle).Path
$backend = Join-Path $bundlePath 'LocalHiFi.exe'
Test-SpotLabsRuntime $bundlePath
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("SpotLabs startup $([char]0x97F3) " + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $scratch
$encoding = [Text.UTF8Encoding]::new($false)
$processes = [Collections.Generic.List[Diagnostics.Process]]::new()
$originalPath = $env:PATH
$occupied = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0)

function New-TestProfile([string]$Name, [int]$Port = 0) {
    $path = Join-Path $scratch $Name
    $music = (New-Item -ItemType Directory -Path (Join-Path $path 'Music') -Force).FullName
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $token = [BitConverter]::ToString($bytes).Replace('-','')
    $settings = @{Root=$music;Port=$Port;Token=$token}
    [IO.File]::WriteAllText((Join-Path $path 'config.json'), ($settings | ConvertTo-Json -Compress), $encoding)
    return $path
}

function Start-TestBackend([string]$Executable, [string]$Profile) {
    $child = Start-Process -FilePath $Executable -WorkingDirectory $Profile -ArgumentList @('--data', ('"' + $Profile + '"')) -PassThru
    $processes.Add($child)
    return $child
}

function Assert-StartupFailure([string]$Executable, [string]$Profile, [int]$ExitCode, [string]$Diagnostic) {
    $child = Start-TestBackend $Executable $Profile
    if (!$child.WaitForExit(12000) -or $child.ExitCode -ne $ExitCode) {
        throw "Expected exit $ExitCode for $(Split-Path $Profile -Leaf)."
    }
    $log = Join-Path $Profile 'backend.log'
    if ($Diagnostic) {
        if (!(Test-Path -LiteralPath $log) -or (Get-Content -LiteralPath $log -Raw) -notmatch $Diagnostic) {
            throw "The backend did not log the expected startup diagnostic in $log."
        }
    } elseif (Test-Path -LiteralPath $log) {
        throw "The legacy collision unexpectedly wrote a backend log."
    }
}

try {
    $env:PATH = Join-Path $env:SystemRoot 'System32'
    foreach ($name in 'ffprobe.exe','ffmpeg.exe') {
        & (Join-Path $bundlePath $name) -version | Select-Object -First 1 | Write-Host
        if ($LASTEXITCODE) { throw "$name could not start with only the Windows system path." }
    }
    $occupied.Start()
    $port = $occupied.LocalEndpoint.Port
    if ($LegacyBackend) { Assert-StartupFailure $LegacyBackend (New-TestProfile 'legacy collision' $port) 1 }
    Assert-StartupFailure $backend (New-TestProfile 'occupied port' $port) 11 'cannot bind local control port'
    $first = New-TestProfile 'fresh profile one'
    $second = New-TestProfile 'fresh profile two'
    $firstProcess = Start-TestBackend $backend $first
    $secondProcess = Start-TestBackend $backend $second
    $firstHealth = Wait-SpotLabsHealth $firstProcess $first $compatibility.backendVersion $compatibility.backendProtocol
    $secondHealth = Wait-SpotLabsHealth $secondProcess $second $compatibility.backendVersion $compatibility.backendProtocol
    $ports = foreach ($profile in $first, $second) {
        (Get-Content -LiteralPath (Join-Path $profile 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json).Port
    }
    if ($ports[0] -eq $ports[1] -or $port -in $ports -or $firstHealth.session -eq $secondHealth.session) {
        throw 'Fresh runtimes did not get independent ports and authenticated sessions.'
    }
    Assert-StartupFailure $backend $first 13 'could not lock the backend runtime'
    $malformed = New-TestProfile 'malformed configuration'
    [IO.File]::WriteAllText((Join-Path $malformed 'config.json'), '{broken', $encoding)
    Assert-StartupFailure $backend $malformed 10 'could not read backend configuration'
    $withoutDll = (New-Item -ItemType Directory -Path (Join-Path $scratch 'no native DLL')).FullName
    Copy-Item -LiteralPath $backend -Destination $withoutDll
    Assert-StartupFailure (Join-Path $withoutDll 'LocalHiFi.exe') (New-TestProfile 'missing audio engine') 12 'libmpv'
    Write-Host 'Backend startup, native runtime, independent ports, and failure diagnostics passed.'
} finally {
    $env:PATH = $originalPath
    $occupied.Stop()
    foreach ($child in $processes) {
        if (!$child.HasExited) { $child.Kill(); $null = $child.WaitForExit(5000) }
        $child.Dispose()
    }
    $resolved = (Get-Item -LiteralPath $scratch).FullName
    if ($resolved -eq [IO.Path]::GetFullPath($scratch)) { Remove-Item -LiteralPath $resolved -Recurse -Force }
}
