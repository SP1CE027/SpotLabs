function Test-SpotLabsPreview {
    param(
        [Parameter(Mandatory)][string]$Spicetify,
        [Parameter(Mandatory)][string]$SpotifyDirectory,
        [Parameter(Mandatory)][string]$Client,
        [string]$BackupRoot,
        [string]$MarketplaceSource
    )

    $Spicetify = (Resolve-Path -LiteralPath $Spicetify).Path
    $SpotifyDirectory = (Resolve-Path -LiteralPath $SpotifyDirectory).Path
    $hostFile = Get-Item -LiteralPath (Join-Path $SpotifyDirectory 'Spotify.exe')
    Confirm-SpotifySignature $hostFile
    $hostVersion = $hostFile.VersionInfo.ProductVersion
    $stamp = [guid]::NewGuid().ToString('N')
    $scratch = Join-Path ([IO.Path]::GetTempPath()) "SpotLabs-host-$stamp"
    $null = New-Item -ItemType Directory -Path $scratch
    $previous = @{APPDATA=$env:APPDATA;LOCALAPPDATA=$env:LOCALAPPDATA;SPICETIFY_CONFIG=$env:SPICETIFY_CONFIG}
    try {
        $env:APPDATA = (New-Item -ItemType Directory (Join-Path $scratch 'roaming')).FullName
        $env:LOCALAPPDATA = (New-Item -ItemType Directory (Join-Path $scratch 'local')).FullName
        $env:SPICETIFY_CONFIG = (New-Item -ItemType Directory (Join-Path $env:APPDATA 'spicetify')).FullName
        $isolatedConfig = (& $Spicetify -c | Select-Object -Last 1).Trim()
        $prefix = $scratch + [IO.Path]::DirectorySeparatorChar
        if (!$isolatedConfig.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) {
            throw 'Spicetify did not use the isolated config folder.'
        }
        $hostCopy = (New-Item -ItemType Directory (Join-Path $env:APPDATA 'Spotify')).FullName
        $appsCopy = (New-Item -ItemType Directory (Join-Path $hostCopy 'Apps')).FullName
        foreach ($name in 'Spotify.exe','Spotify.dll','v8_context_snapshot.bin') {
            $entry = Join-Path $SpotifyDirectory $name
            if (!(Test-Path -LiteralPath $entry -PathType Leaf)) { throw "Host fixture file missing: $name." }
            Copy-Item -LiteralPath $entry -Destination $hostCopy
        }
        $archiveRoot = Join-Path $SpotifyDirectory 'Apps'
        if (!(Test-Path -LiteralPath (Join-Path $archiveRoot 'xpui.spa') -PathType Leaf)) {
            if (!$BackupRoot) { throw 'A clean Spotify backup for this exact version is required.' }
            $archiveRoot = Join-Path $BackupRoot 'Apps'
            $hashes = Get-Content -LiteralPath (Join-Path $BackupRoot 'hashes.json') -Raw | ConvertFrom-Json
            foreach ($name in 'xpui.spa','login.spa') {
                $record = @($hashes | Where-Object Name -CEQ $name)
                $actual = (Get-FileHash -LiteralPath (Join-Path $archiveRoot $name) -Algorithm SHA256).Hash
                if ($record.Count -ne 1 -or $record[0].Hash -ne $actual) {
                    throw "The Spotify $hostVersion backup failed verification for $name."
                }
            }
        }
        foreach ($name in 'xpui.spa','login.spa') {
            Copy-Item -LiteralPath (Join-Path $archiveRoot $name) -Destination $appsCopy
        }
        $version = Select-String -LiteralPath (Join-Path $SpotifyDirectory 'prefs') -Pattern '^app\.last-launched-version\s*=\s*"[0-9a-zA-Z.]+"$' |
            Select-Object -First 1
        if (!$version -or $version.Line -notmatch [regex]::Escape($hostVersion)) {
            throw 'Spotify has no matching last launched version record. Open the genuine client separately first.'
        }
        $prefsCopy = Join-Path $hostCopy 'prefs'
        $version.Line | Set-Content -LiteralPath $prefsCopy -Encoding ascii
        $customApp = (New-Item -ItemType Directory -Path (Join-Path (Split-Path $isolatedConfig -Parent) 'CustomApps/local-hifi') -Force).FullName
        foreach ($name in 'manifest.json','index.js','style.css') { Copy-Item -LiteralPath (Join-Path $client $name) -Destination $customApp }
        $boot = [IO.File]::ReadAllText((Join-Path $client 'boot.js')).Replace('__BRIDGE_PORT__','40000').Replace('__BRIDGE_TOKEN__',('0' * 64))
        $shell = [IO.File]::ReadAllText((Join-Path $client 'shell.js'))
        $css = ConvertTo-Json -InputObject ([IO.File]::ReadAllText((Join-Path $client 'starry-night.css'))) -Compress
        [IO.File]::WriteAllText((Join-Path $customApp 'boot.js'),$boot+[Environment]::NewLine+$shell.Replace('"__STARRY_NIGHT_LAYOUT__"',$css),[Text.UTF8Encoding]::new($false))
        & $Spicetify config spotify_path $hostCopy prefs_path $prefsCopy check_spicetify_update 0 | Out-Null
        if ($LASTEXITCODE) { throw 'Could not configure an isolated Spotify test.' }
        & $Spicetify config custom_apps local-hifi | Out-Null
        if ($LASTEXITCODE) { throw 'Could not configure the SpotLabs app route.' }
        if ($MarketplaceSource) {
            Copy-SpotLabsMarketplace $MarketplaceSource (Split-Path $isolatedConfig -Parent)
            & $Spicetify config custom_apps marketplace | Out-Null
            if ($LASTEXITCODE) { throw 'Could not configure the isolated Marketplace route.' }
        }
        # Windows PowerShell represents redirected native stderr as error records.
        $apply = & {
            $ErrorActionPreference = 'Continue'
            $output = & $Spicetify -n backup apply 2>&1 | Out-String
            @{Output=$output; ExitCode=$LASTEXITCODE}
        }
        $result = $apply.Output
        $exitCode = $apply.ExitCode
        $evidenceObject = [ordered]@{
            spotifyVersion=$hostVersion
            spicetify=((& $Spicetify -v) -join '').Trim()
            exitCode=$exitCode
            hostSnapshotExtracted=($result -match 'Finished extracting V8 snapshot blob')
            customAppRoute=(Test-Path -LiteralPath (Join-Path $appsCopy 'xpui/spicetify-routes-local-hifi.js'))
            marketplaceRoute=(Test-Path -LiteralPath (Join-Path $appsCopy 'xpui/spicetify-routes-marketplace.js'))
            marketplaceExtension=(Test-Path -LiteralPath (Join-Path $appsCopy 'xpui/extensions/marketplace/extension.js'))
            customAppMismatch=($result -match 'Spotify version mismatch|Cannot find symbol for Custom app')
            liveVerification=$false
        }
        if ($exitCode -or !$evidenceObject.hostSnapshotExtracted -or !$evidenceObject.customAppRoute -or $evidenceObject.customAppMismatch) {
            throw 'The isolated Spotify custom app check failed. Spotify can still launch with its existing setup.'
        }
        if ($MarketplaceSource -and (!$evidenceObject.marketplaceRoute -or !$evidenceObject.marketplaceExtension)) {
            throw 'The isolated Spotify Marketplace route or extension check failed.'
        }
        return [pscustomobject]$evidenceObject
    } finally {
        foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name,$previous[$name],'Process') }
        $resolved = (Get-Item -LiteralPath $scratch -ErrorAction SilentlyContinue).FullName
        $temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd([IO.Path]::DirectorySeparatorChar)
        if ($resolved -and $resolved -eq [IO.Path]::GetFullPath($scratch) -and
            (Split-Path -Parent $resolved) -eq $temp -and (Split-Path -Leaf $resolved) -eq "SpotLabs-host-$stamp") {
            Remove-Item -LiteralPath $resolved -Recurse -Force
        }
    }
}
