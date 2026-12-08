param(
    [string]$Bundle = (Join-Path $env:LOCALAPPDATA 'SpotifyLocalHiFi/bin'),
    [Parameter(Mandatory)][string]$Scratch
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Bundle = (Resolve-Path -LiteralPath $Bundle).Path
$Scratch = (Resolve-Path -LiteralPath (New-Item -ItemType Directory -Force $Scratch)).Path
$base = Join-Path $Scratch ('backend-test-' + [Guid]::NewGuid().ToString('N'))
$library = Join-Path $base 'Music'
$playlist = Join-Path $library 'Initial'
$data = Join-Path $base 'Data'
New-Item -ItemType Directory -Path $playlist,$data -Force | Out-Null
$ffmpeg = Join-Path $Bundle 'ffmpeg.exe'
$program = Join-Path $Bundle 'LocalHiFi.exe'
$key = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
$port = 47384
@{Root=$library;Token=$key;Port=$port} | ConvertTo-Json -Compress | Set-Content -Encoding utf8NoBOM (Join-Path $data 'config.json')
$origin = 'https://xpui.app.spotify.com'
$settings = [Net.Http.HttpClientHandler]::new()
$settings.UseProxy = $false
$client = [Net.Http.HttpClient]::new($settings)
$client.BaseAddress = [Uri]"http://127.0.0.1:$port/v1/"
$client.Timeout = [TimeSpan]::FromSeconds(9)

function Request($Path,$Body=$null,$Token=$key,$Origin=$origin,$Expected=200) {
    $method = if ($null -eq $Body) { [Net.Http.HttpMethod]::Get } else { [Net.Http.HttpMethod]::Post }
    $request = [Net.Http.HttpRequestMessage]::new($method, $Path)
    $request.Headers.Add('Origin',$Origin)
    if ($Token) { $request.Headers.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer',$Token) }
    if ($Body -is [byte[]]) {
        $request.Content = [Net.Http.ByteArrayContent]::new($Body)
        $request.Content.Headers.ContentType = [Net.Http.Headers.MediaTypeHeaderValue]::new('image/png')
    } elseif ($null -ne $Body) {
        $json = if ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json -Depth 8 -Compress }
        $request.Content = [Net.Http.StringContent]::new($json,[Text.Encoding]::UTF8)
        $request.Content.Headers.ContentType = [Net.Http.Headers.MediaTypeHeaderValue]::new('application/json')
    }
    try {
        $response = $client.Send($request)
        try {
            if ([int]$response.StatusCode -ne $Expected) { throw "$Path returned $([int]$response.StatusCode), expected $Expected. $($response.Content.ReadAsStringAsync().Result)" }
            if ($Path.StartsWith('art/')) { return $response.Content.ReadAsByteArrayAsync().Result.Length }
            if ($Expected -eq 200) { return $response.Content.ReadAsStringAsync().Result | ConvertFrom-Json }
        } finally { $response.Dispose() }
    } finally { $request.Dispose() }
}

function Wait-Until([scriptblock]$Condition,[string]$Label,[int]$Seconds=15) {
    $end = [DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        $result = & $Condition
        if ($result) { return $result }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $end)
    throw "Timed out waiting for $Label."
}

function Encode([string[]]$Arguments) {
    & $ffmpeg -hide_banner -loglevel error -nostdin @Arguments
    if ($LASTEXITCODE) { throw "Fixture encoding failed for $($Arguments[-1])." }
}

function Require($Condition,[string]$Label) {
    if (!$Condition) { throw "Failed $Label." }
}

function Start-Backend {
    $process = Start-Process -FilePath $program -ArgumentList @('--data',('"' + $data + '"')) -WorkingDirectory $Bundle -WindowStyle Hidden -PassThru
    $script:process = $process
    $null = Wait-Until { try { Request 'health' } catch {} } 'backend health'
    return $process
}

$results = [Collections.Generic.List[object]]::new()
$process = $null
try {
    $source = Join-Path $base 'reference.wav'
    $cover = Join-Path $base 'test-cover.jpg'
    Encode @('-f','lavfi','-i','sine=frequency=330:sample_rate=96000:duration=22','-af','volume=0.04','-ac','2','-c:a','pcm_s24le',$source)
    Encode @('-f','lavfi','-i','color=0x246641:s=96x96','-frames:v','1',$cover)
    $flac = Join-Path $playlist 'Åudio 24-bit.flac'
    Encode @('-i',$source,'-i',$cover,'-map','0:a','-map','1:v','-c:a','flac','-bits_per_raw_sample','24','-c:v','copy','-disposition:v','attached_pic','-metadata','title=Acceptance FLAC','-metadata','artist=Fixture Artist','-metadata','album=Test Album',$flac)
    $roundtrip = Join-Path $base 'flac-decoded.pcm'
    $reference = Join-Path $base 'reference.pcm'
    Encode @('-i',$flac,'-map','0:a','-f','s24le','-c:a','pcm_s24le',$roundtrip)
    Encode @('-i',$source,'-map','0:a','-f','s24le','-c:a','pcm_s24le',$reference)
    Require ((Get-FileHash $roundtrip).Hash -eq (Get-FileHash $reference).Hash) 'reference PCM comparison'
    $results.Add([pscustomobject]@{Check='24-bit, 96 kHz FLAC PCM round trip';Result='SHA-256 identical';SamplesPerChannel=(Get-Item $reference).Length/6})
    $process = Start-Backend
    $null = Request 'health' $null 'wrong' $origin 401
    $null = Request 'health' $null $key 'https://invalid.example' 403
    $null = Request 'command' '{' $key $origin 400
    $null = Request 'command' @{action='play';id='..\path'} $key $origin 422
    $results.Add([pscustomobject]@{Check='IPC rejection cases';Result='Bad token, origin, JSON and track ID rejected'})
    $snap = Wait-Until {
        try { $s=Request 'library' } catch {
            if ($_.Exception.Message -like 'library returned 204,*') { return }
            throw
        }
        if ($s.tracks.Count -eq 1) { $s }
    } 'first track'
    $track = $snap.tracks[0]
    Require ($track.title -eq 'Acceptance FLAC' -and $track.artist -eq 'Fixture Artist' -and $track.rate -eq 96000 -and $track.bits -eq 24) 'FLAC metadata'
    $image = Request "art/$($track.id)/$($track.art)"
    Require ($image -gt 100) 'authenticated embedded artwork'
    $results.Add([pscustomobject]@{Check='Metadata and artwork';Result='Verified';ImageBytes=$image})
    $folder = $snap.playlists | Where-Object Name -eq 'Initial'
    $conventional = Join-Path $playlist 'folder.webp'
    Encode @('-f','lavfi','-i','color=0x4066a5:s=80x96','-frames:v','1',$conventional)
    $detected = Wait-Until {
        $s = Request 'library'
        $collection = $s.playlists | Where-Object ID -eq $folder.ID
        if ($collection.Art -like "$($folder.ID)/*") { $collection }
    } 'WebP playlist cover'
    Require ((Request "art/$($detected.Art)") -gt 100) 'rendered WebP playlist cover'
    $manual = Join-Path $base 'manual.png'
    Encode @('-f','lavfi','-i','color=0x571e78:s=96x96','-frames:v','1',$manual)
    $conventionalHash = (Get-FileHash $conventional).Hash
    $null = Request "playlist-cover/$($folder.ID)" ([IO.File]::ReadAllBytes($manual)) $key $origin 204
    $updated = Wait-Until {
        $s = Request 'library'
        $collection = $s.playlists | Where-Object ID -eq $folder.ID
        if ($collection.Art -ne $detected.Art) { $s }
    } 'editable playlist cover refresh'
    $savedCover = $updated.playlists | Where-Object ID -eq $folder.ID
    Require ((Request "art/$($savedCover.Art)") -gt 100) 'rendered uploaded playlist cover'
    Require ((Get-FileHash $conventional).Hash -eq $conventionalHash -and $updated.tracks[0].art -eq $track.art) 'conventional cover and track artwork preserved'
    $results.Add([pscustomobject]@{Check='Portable folder artwork';Result='WebP detection, PNG selection, watch refresh and independent track art passed'})
    $formats = @(
        @{File='02.opus';Codec='libopus';Rate=48000},
        @{File='03.ogg';Codec='libvorbis';Rate=44100},
        @{File='04.aac';Codec='aac';Rate=44100},
        @{File='05.m4a';Codec='aac';Rate=48000},
        @{File='06.m4a';Codec='alac';Rate=88200},
        @{File='07.wav';Codec='pcm_s16le';Rate=44100},
        @{File='08.aiff';Codec='pcm_s24be';Rate=96000},
        @{File='09.mp3';Codec='libmp3lame';Rate=44100},
        @{File='10.wma';Codec='wmav2';Rate=44100},
        @{File='11.wv';Codec='wavpack';Rate=96000},
        @{File='12-176k.flac';Codec='flac';Rate=176400},
        @{File='13-192k.wav';Codec='pcm_s32le';Rate=192000},
        @{File='14-48k-float.wav';Codec='pcm_f32le';Rate=48000}
    )
    foreach ($format in $formats) {
        Encode @('-i',$source,'-t','8','-ar',[string]$format.Rate,'-c:a',$format.Codec,(Join-Path $playlist $format.File))
    }
    $expectedTracks = $formats.Count + 1
    $snap = Wait-Until { $s=Request 'library'; if ($s.tracks.Count -eq $expectedTracks) { $s } } 'automatic indexing of all codec fixtures'
    foreach ($item in $snap.tracks) {
        $null = Request 'command' @{action='play';id=$item.id}
        $state = Wait-Until { $s=Request 'state'; if ($s.playing -and $s.saved.position -gt 0.3 -and $s.current.id -eq $item.id) { $s } } "native playback of $($item.filename)"
        Require ($state.diagnostics.output -eq 'wasapi' -and $state.diagnostics.outputRate -gt 0) 'WASAPI output'
        $results.Add([pscustomobject]@{Check=$item.filename;Codec=$item.codec;SourceHz=$item.rate;SourceBits=$item.bits;Mode=$state.diagnostics.mode;OutputHz=$state.diagnostics.outputRate;OutputFormat=$state.diagnostics.outputFormat})
    }
    $null = Request 'command' @{action='play';id=$track.id;queue=@($snap.tracks[1].id)}
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and !$s.loading) {$s} } 'FLAC second load'
    $null = Request 'command' @{action='toggle'}
    $state = Wait-Until { $s=Request 'state'; if (!$s.playing -and $s.active) {$s} } 'pause'
    Require ($state.duration -gt 6) 'decoded playback duration'
    $null = Request 'command' @{action='seek';id=$snap.tracks[1].id;value=2} -Expected 422
    $state = Request 'command' @{action='seek';id=$track.id;value=6}
    Require ([Math]::Abs($state.saved.position-6) -lt .3) 'seek response immediately reports the target'
    $state = Request 'command' @{action='volume';value=32}
    Require ($state.saved.volume -eq 32) 'volume command readback'
    Require ([Math]::Abs($state.saved.position-6) -lt .3) 'volume does not move the paused playback position'
    $state = Request 'command' @{action='mute';flag=$true}
    Require ($state.saved.muted -and $state.saved.volume -eq 32) 'mute preserves volume'
    $null = Request 'command' @{action='mute';flag=$false}
    $state = Request 'command' @{action='seek';id=$track.id;value=6}
    Require ($state.saved.volume -eq 32) 'seek does not change volume'
    $compact = Request "state?session=$($state.session)&revision=$($state.revision)&library=$($state.libraryVersion)&window=hidden"
    Require ($compact.compact -and !$compact.current -and !$compact.saved.queue -and $compact.saved.volume -eq 32) 'compact state preserves live controls'
    $null = Request 'command' @{action='volume';value=100}
    $null = Wait-Until { $s=Request 'state'; if ([Math]::Abs($s.saved.position-6) -lt .3) {$s} } 'seek to six seconds'
    $null = Request 'command' @{action='toggle'}
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and $s.saved.position -gt 6.2) {$s} } 'resume'
    $null = Request 'command' @{action='next'}
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and $s.current.id -eq $snap.tracks[1].id) {$s} } 'play next'
    $null = Request 'command' @{action='favorite';id=$track.id;flag=$true}
    $null = Request 'command' @{action='repeat';text='one'}
    $null = Request 'command' @{action='seek';value=7.7}
    $null = Wait-Until {
        $s=Request 'state'
        if ($s.playing -and $s.current.id -eq $snap.tracks[1].id -and $s.saved.position -gt .15 -and $s.saved.position -lt 2) {$s}
    } 'repeat-one restart'
    $null = Request 'command' @{action='repeat';text='off'}
    $null = Request 'command' @{action='play';id=$track.id;queue=@($snap.tracks[1..4].id)}
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and !$s.loading) {$s} } 'play for shuffle queue'
    $null = Request 'command' @{action='shuffle';flag=$true}
    $priorityTrack=$snap.tracks[5]
    $null = Request 'command' @{action='queue';id=$priorityTrack.id;flag=$true}
    Require ((Request 'state').saved.shuffle) 'shuffle state'
    $next = Request 'command' @{action='next'}
    Require ($next.current.id -eq $priorityTrack.id) 'Play next takes priority over shuffle'
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and !$s.loading) {$s} } 'priority track playing'
    $null = Request 'command' @{action='shuffle';flag=$false}
    $results.Add([pscustomobject]@{Check='Transport and queue';Result='Pause, seek, resume, next, favorite, repeat-one and shuffle state verified'})
    $null = Request 'command' @{action='output';text='auto';flag=$true}
    $exclusive = Wait-Until { $s=Request 'state'; if (!$s.loading -and ($s.playing -or $s.error)) {$s} } 'exclusive negotiation'
    $results.Add([pscustomobject]@{Check='Exclusive request';ActualMode=$exclusive.diagnostics.mode;OutputHz=$exclusive.diagnostics.outputRate;Format=$exclusive.diagnostics.outputFormat;Message=$exclusive.error})
    $null = Request 'command' @{action='stop'}
    $null = Request 'command' @{action='output';text='auto';flag=$false}
    $renamed = Join-Path $library 'Renamed'
    Rename-Item -LiteralPath $playlist -NewName 'Renamed'
    $other = Join-Path $library 'Empty'
    New-Item -ItemType Directory $other | Out-Null
    $null = Wait-Until { $s=Request 'library'; if (($s.playlists.Name -contains 'Renamed') -and ($s.playlists.Name -contains 'Empty') -and ($s.playlists.Name -notcontains 'Initial')) {$s} } 'renamed playlist and empty folder'
    Move-Item -LiteralPath (Join-Path $renamed '02.opus') -Destination $other
    $null = Wait-Until { $s=Request 'library'; $p=$s.playlists|Where-Object Name -eq 'Empty'; if ($p.Count -eq 1) {$s} } 'moved track membership'
    $queue = @($snap.tracks[1..3].id)
    $null = Request 'command' @{action='play';id=$track.id;queue=$queue;context='fixture-recovery'}
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and !$s.loading -and $s.current.id -eq $track.id) {$s} } 'recovery source playback'
    $null = Request 'command' @{action='repeat';text='all'}
    $null = Request 'command' @{action='shuffle';flag=$true}
    $null = Request 'command' @{action='volume';value=24}
    $null = Request 'command' @{action='mute';flag=$true}
    $null = Request 'command' @{action='pause'}
    $null = Request 'command' @{action='seek';id=$track.id;value=11}
    $process | Stop-Process
    $process | Wait-Process -Timeout 5 -ErrorAction SilentlyContinue
    $process = Start-Backend
    $state = Request 'state'
    Require (!$state.active -and !$state.playing -and $state.saved.favorites.($track.id)) 'restart state and no automatic playback'
    $restored = Wait-Until { $s=Request 'library'; if ($s.tracks.Count -eq $expectedTracks) {$s} } 'restart library'
    Require (($restored.tracks | Where-Object title -eq 'Acceptance FLAC').id -eq $track.id) 'consistent file identity through rename'
    $state = Request 'state'
    Require ($state.current.id -eq $track.id -and $state.phase -eq 'paused' -and !$state.active -and !$state.playing) 'paused selection after abrupt restart'
    Require ([Math]::Abs($state.saved.position-11) -lt .05 -and ($state.saved.queue -join ',') -eq ($queue -join ',')) 'saved seek and queue order after abrupt restart'
    Require ($state.saved.context -eq 'fixture-recovery' -and $state.saved.repeat -eq 'all' -and $state.saved.shuffle -and $state.saved.muted -and $state.saved.volume -eq 24) 'playback preferences after abrupt restart'
    $null = Request 'command' @{action='resume'}
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and $s.current.id -eq $track.id -and $s.saved.position -gt 11.15 -and $s.saved.position -lt 14) {$s} } 'explicit resume at saved position'
    $null = Request 'command' @{action='stop'}
    $results.Add([pscustomobject]@{Check='Paused session recovery';Result='Selection, position, queue, context and preferences restored without autoplay'})
    Remove-Item -LiteralPath (Join-Path $other '02.opus')
    Remove-Item -LiteralPath $other
    $null = Wait-Until { $s=Request 'library'; if ($s.tracks.Count -eq ($expectedTracks-1) -and $s.playlists.Name -notcontains 'Empty') {$s} } 'file and playlist removal'
    $results.Add([pscustomobject]@{Check='Folder watcher and restart';Result='Creation, rename, move, removal and reconciliation verified'})
    $process | Stop-Process
    $process | Wait-Process -Timeout 5 -ErrorAction SilentlyContinue
    $savedFile = Join-Path $data 'playback.json'
    $saved = Get-Content -Raw -LiteralPath $savedFile | ConvertFrom-Json
    $saved.device = 'wasapi/{00000000-0000-0000-0000-000000000000}'
    $saved.exclusive = $true
    $saved | ConvertTo-Json -Depth 8 -Compress | Set-Content -Encoding utf8NoBOM -LiteralPath $savedFile
    $process = Start-Backend
    $null = Wait-Until { $s=Request 'library'; if ($s.tracks.Count -eq ($expectedTracks-1)) {$s} } 'library with unavailable saved endpoint'
    $null = Request 'command' @{action='play';id=$track.id}
    $fallback = Wait-Until {
        $s=Request 'state'
        if ($s.playing -and $s.diagnostics.mode -eq 'Shared' -and $s.error -match 'unavailable') {$s}
    } 'unavailable-device Shared fallback'
    $results.Add([pscustomobject]@{Check='Output fallback';ActualMode=$fallback.diagnostics.mode;OutputHz=$fallback.diagnostics.outputRate;Message=$fallback.error})
    $null = Request 'command' @{action='stop'}
    $null = Request 'command' @{action='output';text='auto';flag=$false}
    $null = Request 'command' @{action='repeat';text='off'}
    $null = Request 'command' @{action='shuffle';flag=$false}
    $null = Request 'command' @{action='gapless';flag=$true}
    foreach ($number in 1..3) {
        Encode @('-i',$source,'-ss',[string](4*($number-1)),'-t','4','-c:a','flac',(Join-Path $renamed "gapless-$number.flac"))
    }
    $sequence = Wait-Until {
        $candidates = @( (Request 'library').tracks | Where-Object filename -like 'gapless-*.flac' | Sort-Object filename )
        if ($candidates.Count -eq 3) { $candidates }
    } 'compatible gapless tracks'
    $null = Request 'command' @{action='play';id=$sequence[0].id;queue=@($sequence[1..2].id)}
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and $s.diagnostics.nextTrackPrepared) {$s} } 'native prefetch of queued successor'
    $null = Request 'command' @{action='pause'}
    $changed = Request 'command' @{action='reorder';id=$sequence[2].id;index=1;value=-1}
    Require ($changed.saved.queue[0] -eq $sequence[2].id -and $changed.diagnostics.nextTrackPrepared) 'replacement of the prepared successor after queue reorder'
    $null = Request 'command' @{action='resume'}
    $handoff = Wait-Until { $s=Request 'state'; if ($s.playing -and $s.current.id -eq $sequence[2].id -and $s.diagnostics.nativeTransition) {$s} } 'libmpv automatic transition to reordered track'
    Require ($handoff.saved.previous[-1] -eq $sequence[0].id -and $handoff.saved.queue[0] -eq $sequence[1].id) 'history and queue after the native transition'
    Require ($handoff.diagnostics.inputRate -eq 96000 -and $handoff.diagnostics.inputChannels -eq 2 -and $handoff.diagnostics.inputBitrate -gt 0) 'measured decoded PCM diagnostics'
    $null = Wait-Until { $s=Request 'state'; if ($s.playing -and $s.current.id -eq $sequence[1].id -and $s.diagnostics.nativeTransition) {$s} } 'second libmpv automatic transition'
    $null = Request 'command' @{action='stop'}
    $results.Add([pscustomobject]@{Check='Native gapless queue';Result='libmpv prepared, reordered and transitioned across compatible local files. Physical silence was not measured.'})
    $results | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $base 'results.json')
    $results | Format-List
    "Results file $base\results.json"
} finally {
    if ($process -and !$process.HasExited) { $process | Stop-Process }
    $client.Dispose()
    "Test directory $base"
}
