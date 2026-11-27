param(
    [Parameter(Mandatory)][string]$MusicRoot,
    [Parameter(Mandatory)][string]$Scratch,
    [string]$Runtime = (Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/bin')
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $MusicRoot).Path
$scratchPath = (New-Item -ItemType Directory -Force -Path $Scratch).FullName
$testData = (New-Item -ItemType Directory -Path (Join-Path $scratchPath ('source-test-' + [guid]::NewGuid().ToString('N')))).FullName
$token = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
@{ Root=$root; Token=$token; Port=47384 } | ConvertTo-Json -Compress |
    Set-Content -LiteralPath (Join-Path $testData 'config.json') -Encoding utf8NoBOM
$handler = [Net.Http.HttpClientHandler]::new()
$handler.UseProxy = $false
$client = [Net.Http.HttpClient]::new($handler)
$client.BaseAddress = [Uri]'http://127.0.0.1:47384/v1/'
$client.Timeout = [TimeSpan]::FromSeconds(3)
$client.DefaultRequestHeaders.Add('Origin','https://xpui.app.spotify.com')
$client.DefaultRequestHeaders.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer',$token)

function Get-State([string]$Path = 'state') {
    $client.GetStringAsync($Path).GetAwaiter().GetResult() | ConvertFrom-Json
}

function Send-Command([hashtable]$Body) {
    $content = [Net.Http.StringContent]::new(($Body|ConvertTo-Json -Compress), [Text.Encoding]::UTF8)
    $content.Headers.ContentType = [Net.Http.Headers.MediaTypeHeaderValue]::new('application/json')
    try {
        $response = $client.PostAsync('command',$content).GetAwaiter().GetResult()
        try {
            $null=$response.EnsureSuccessStatusCode()
            $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json
        } finally { $response.Dispose() }
    } finally { $content.Dispose() }
}

function Wait-State([scriptblock]$Probe, [string]$Label) {
    $deadline = [DateTime]::UtcNow.AddSeconds(15)
    do {
        $value = & $Probe
        if ($value) { return $value }
        Start-Sleep -Milliseconds 140
    } until ([DateTime]::UtcNow -gt $deadline)
    throw "Timed out waiting for $Label"
}

$before = @(Get-ChildItem -LiteralPath $root -Recurse -File | Get-FileHash)
$expected = @($before | Where-Object { [IO.Path]::GetExtension($_.Path) -in '.opus','.flac' }).Count
if (!$expected) { throw 'The library contains no Opus or FLAC files.' }
$exe = Join-Path $Runtime 'LocalHiFi.exe'
$process = Start-Process -FilePath $exe -ArgumentList '--data',('"' + $testData + '"') -WindowStyle Hidden -PassThru
try {
    $null = Wait-State { try { Get-State 'health' } catch {} } 'backend health'
    $index = Wait-State {
        try {
            $data = Get-State 'library'
            if (@($data.tracks | Where-Object codec -in 'opus','flac').Count -eq $expected) { $data }
        } catch {}
    } 'all original source tracks'
    $null = Send-Command @{ action='volume'; value=8 }
    $results = foreach ($track in $index.tracks | Where-Object codec -in 'opus','flac') {
        $null = Send-Command @{ action='play'; id=$track.id; queue=@() }
        $playing = Wait-State { $s=Get-State; if($s.current.id -eq $track.id -and $s.playing -and $s.saved.position -gt .25){$s} } $track.filename
        $null=Send-Command @{action='pause'}
        $null=Send-Command @{action='seek';value=10}
        $null=Wait-State { $s=Get-State; if(!$s.playing -and [Math]::Abs($s.saved.position-10) -lt .5){$s} } 'paused seek'
        $null=Send-Command @{action='resume'}
        $null=Wait-State { $s=Get-State; if($s.playing -and $s.saved.position -gt 10.2){$s} } 'resume'
        $artwork = $false
        if ($track.art) {
            $bytes=$client.GetByteArrayAsync("art/$($track.id)/$($track.art)").GetAwaiter().GetResult()
            $artwork = $bytes.Length -gt 100
        }
        [pscustomobject]@{
            File=$track.filename; Title=$track.title; Album=$track.album; Artist=$track.artist
            Codec=$track.codec; SourceRate=$track.rate; SourceBits=$track.bits; Artwork=$artwork
            OutputRate=$playing.diagnostics.outputRate; OutputFormat=$playing.diagnostics.outputFormat
            Mode=$playing.diagnostics.mode; Playlist=($index.playlists | Where-Object ID -eq $track.folder).Name
            PauseSeekResume=$true
        }
    }
    for ($cycle=1; $cycle -le 20; $cycle++) {
        $null=Send-Command @{action='pause'}
        $null=Wait-State { $s=Get-State; if(!$s.playing -and $s.active){$s} } "pause cycle $cycle"
        $null=Send-Command @{action='resume'}
        $null=Wait-State { $s=Get-State; if($s.playing){$s} } "resume cycle $cycle"
    }
    $beforeStop=Get-State
    $released=Send-Command @{action='stop'}
    if($released.active -or $released.playing -or $beforeStop.current.id -ne $released.current.id -or $released.saved.position -lt $beforeStop.saved.position){
        throw 'Online handoff lost the local selection or playback position.'
    }
    'Passed 20 explicit pause/resume cycles and the output-release handoff.'
    $after = @(Get-ChildItem -LiteralPath $root -Recurse -File | Get-FileHash)
    if (Compare-Object $before $after -Property Path,Hash) { throw 'The source library changed during the test.' }
    $results | ConvertTo-Json -AsArray | Set-Content -LiteralPath (Join-Path $testData 'results.json') -Encoding utf8NoBOM
    $results | Format-Table File,Codec,SourceRate,OutputRate,Mode,Artwork
    "Validated $($results.Count) sources with identical before/after hashes. Results: $testData\results.json"
} finally {
    if (!$process.HasExited) { $process | Stop-Process }
    $client.Dispose()
}
