$spotLabsLegacyTaskNames = @('SpotLabs','SpotifyLocalHiFi')
$spotLabsRunNames = @('SpotLabs.LocalAudio') + $spotLabsLegacyTaskNames
$spotLabsRunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'

function Get-OwnedSpotLabsTasks([string]$Executable) {
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent()
    foreach ($task in @(Get-ScheduledTask -TaskPath '\' -TaskName $spotLabsLegacyTaskNames -ErrorAction SilentlyContinue)) {
        $user = [string]$task.Principal.UserId
        $sameUser = $user -in $owner.Name, $owner.User.Value
        if (!$sameUser -and $user) {
            try {
                $account = New-Object Security.Principal.NTAccount($user)
                $sameUser = $account.Translate([Security.Principal.SecurityIdentifier]).Value -eq $owner.User.Value
            } catch {}
        }
        if (!$sameUser -or @($task.Actions).Count -ne 1) { continue }
        $target = [Environment]::ExpandEnvironmentVariables(([string]$task.Actions[0].Execute).Trim('"'))
        if ($target -eq $Executable) { $task }
    }
}

function Remove-OwnedSpotLabsRunEntries([string]$Executable, [string[]]$Names) {
    foreach ($name in $Names) {
        $entry = Get-ItemProperty -LiteralPath $spotLabsRunKey -Name $name -ErrorAction SilentlyContinue
        if ($entry -and ([string]$entry.$name).Trim('"') -eq $Executable) {
            Remove-ItemProperty -LiteralPath $spotLabsRunKey -Name $name
        }
    }
}

function Test-SpotLabsRuntime([string]$Directory) {
    foreach ($name in 'LocalHiFi.exe','libmpv-2.dll','ffprobe.exe','ffmpeg.exe') {
        $path = Join-Path $Directory $name
        if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "The required audio runtime file $name is missing." }
        $file = [IO.File]::OpenRead($path)
        $reader = New-Object IO.BinaryReader($file)
        try {
            if ($file.Length -lt 64 -or $reader.ReadUInt16() -ne 0x5a4d) { throw "Invalid executable header in $name." }
            $file.Position = 60
            $offset = $reader.ReadUInt32()
            if ($offset -gt $file.Length - 6) { throw "Invalid PE header in $name." }
            $file.Position = $offset
            if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) {
                throw "$name is not a Windows x64 binary."
            }
        } finally { $reader.Dispose() }
    }
}

function Read-SpotLabsHealth([string]$Configuration, [int]$ProcessId, [string]$Version, [string]$Protocol) {
    $settings = Get-Content -LiteralPath $Configuration -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($settings.Port -eq 0) { return @{Pending='waiting for Windows to assign the loopback port'} }
    if ($settings.Port -lt 1024 -or $settings.Port -gt 65535 -or $settings.Token -cnotmatch '^[a-fA-F0-9]{64}$') {
        throw 'The backend configuration contains an invalid port or authentication key.'
    }
    Add-Type -AssemblyName System.Net.Http
    $transport = [Net.Http.HttpClientHandler]::new()
    $transport.UseProxy = $false
    $transport.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($transport)
    $client.Timeout = [TimeSpan]::FromSeconds(2)
    $client.DefaultRequestHeaders.Add('Origin','https://xpui.app.spotify.com')
    $client.DefaultRequestHeaders.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $settings.Token)
    try {
        try { $response = $client.GetAsync("http://127.0.0.1:$($settings.Port)/v1/health").GetAwaiter().GetResult() }
        catch { return @{Pending='the loopback connection is still unavailable'} }
        try {
            $code = [int]$response.StatusCode
            if ($code -in 401,403) { throw "The service on port $($settings.Port) rejected SpotLabs authentication (HTTP $code)." }
            if (!$response.IsSuccessStatusCode) { throw "The loopback health endpoint returned unexpected HTTP $code." }
            try { $health = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json }
            catch { throw 'The loopback health endpoint returned an invalid response.' }
            if ([string]$health.pid -ne [string]$ProcessId) { throw 'The loopback endpoint belongs to a different process.' }
            if ($health.version -cne $Version -or $health.protocol -cne $Protocol) {
                throw 'The running backend does not match the packaged version and IPC protocol.'
            }
            if ($health.audio -ne 'ready' -or !$health.session) { throw 'The backend did not confirm native audio readiness.' }
            return @{Health=$health;Port=$settings.Port}
        } finally { $response.Dispose() }
    } finally { $client.Dispose() }
}

function Wait-SpotLabsHealth($Process, [string]$Runtime, [string]$Version, [string]$Protocol, [int]$TimeoutSeconds = 25) {
    $deadline = [Diagnostics.Stopwatch]::StartNew()
    $log = Join-Path $Runtime 'backend.log'
    $attempt = 0
    do {
        $attempt++
        $Process.Refresh()
        if ($Process.HasExited) {
            $code = $Process.ExitCode
            $category = switch ($code) {
                10 { 'The backend could not read or save its configuration.' }
                11 { 'The backend could not bind its loopback port.' }
                12 { 'The backend could not load its audio engine or a native dependency.' }
                13 { 'The backend runtime is already in use or could not be locked.' }
                default { 'The backend exited during startup.' }
            }
            throw "$category Exit code $code. Backend log: $log"
        }
        $probe = Read-SpotLabsHealth (Join-Path $Runtime 'config.json') $Process.Id $Version $Protocol
        if ($probe.Health) {
            Write-Host "Authenticated backend PID $($Process.Id) on port $($probe.Port) after $attempt probes ($($deadline.ElapsedMilliseconds) ms)."
            return $probe.Health
        }
        if ($attempt -eq 1 -or $attempt % 10 -eq 0) { Write-Host "Backend health probe $attempt, $($probe.Pending)." }
        Start-Sleep -Milliseconds 250
    } while ($deadline.Elapsed.TotalSeconds -lt $TimeoutSeconds)
    throw "Backend PID $($Process.Id) did not become ready within $TimeoutSeconds seconds. Backend log: $log"
}
