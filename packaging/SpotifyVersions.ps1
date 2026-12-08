. (Join-Path $PSScriptRoot 'Host.ps1')
. (Join-Path $PSScriptRoot 'Dependencies.ps1')
. (Join-Path $PSScriptRoot 'Maintenance.ps1')

function Find-SpotifyTarget($Compatibility, [string]$Version, [switch]$AllowPreview) {
    if (!$Version) {
        $Version = @($Compatibility.verifiedSpotLabs | Sort-Object { [version]$_ } -Descending)[0]
    }
    if ($Version -cnotmatch '^\d+\.\d+\.\d+\.\d+$') { throw 'Choose an exact four-part Spotify version.' }
    if ($Version -notin $Compatibility.verifiedSpotLabs -and
        !($AllowPreview -and !$Compatibility.releaseVerified -and $Version -ceq $Compatibility.windowsCandidate)) {
        throw "Spotify $Version is not approved for managed installation."
    }
    return $Version
}

function Confirm-SpotifyInstaller([string]$Path, [string]$Version) {
    Assert-MaintenancePath $Path
    $file = Get-Item -LiteralPath $Path
    if ($file.PSIsContainer -or $file.Extension -ne '.exe' -or (Get-WindowsPEMachine $file.FullName) -ne 0x8664) {
        throw 'Choose a Windows x64 Spotify setup executable.'
    }
    Import-Module -Name (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop
    $signature = Get-AuthenticodeSignature -LiteralPath $file.FullName
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Spotify AB(?:,|$)') {
        throw 'The installer lacks a valid Spotify AB Authenticode signature.'
    }
    if ($file.VersionInfo.ProductName -ne 'Spotify' -or
        $file.VersionInfo.OriginalFilename -notin 'installer_stub.exe','SpotifySetup.exe','installer.exe' -or
        $file.VersionInfo.ProductVersion -cnotmatch ('^' + [regex]::Escape($Version) + '(?:\.[a-zA-Z0-9]+)?$')) {
        throw "The signed Spotify setup does not identify itself as version $Version."
    }
}

function Get-ManagedSpotifySetup($Compatibility, [string]$Version, [string]$LocalInstaller, [string]$Cache) {
    New-Item -ItemType Directory -Force -Path $Cache | Out-Null
    Assert-MaintenancePath $Cache
    $target = Join-Path $Cache ("setup-$Version-" + [guid]::NewGuid().ToString('N') + '.exe')
    try {
        if ($LocalInstaller) {
            Assert-MaintenancePath $LocalInstaller
            Copy-Item -LiteralPath (Resolve-Path -LiteralPath $LocalInstaller).Path -Destination $target
        } else {
            $pin = @($Compatibility.windowsInstallers | Where-Object version -CEQ $Version | Select-Object -First 1)
            if ($pin.Count -ne 1) { throw "No verified download for Spotify $Version is recorded. Supply a legitimate signed installer for that exact version." }
            $uri = [Uri]$pin[0].url
            if ($uri.Scheme -cne 'https' -or $uri.Host -cnotin 'download.scdn.co','upgrade.scdn.co','download.spotify.com' -or
                $pin[0].sha256 -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid Spotify installer origin or digest in the compatibility manifest.' }
            Get-PinnedFile $pin[0].url $pin[0].sha256 $target
        }
        Confirm-SpotifyInstaller $target $Version
        return $target
    } catch {
        if (Test-Path -LiteralPath $target -PathType Leaf) { Remove-Item -LiteralPath $target }
        throw
    }
}

function Restore-ManagedSpotify([string]$HomePath, [string]$Recovery, $Record) {
    if ($Record.id -cnotmatch '^[a-f0-9]{32}$') { throw 'Invalid Spotify recovery record.' }
    $before = Join-Path $Recovery "before-$($Record.id)"
    Assert-MaintenancePath $HomePath
    Assert-MaintenancePath $before
    if ($Record.hadSpotify -and !(Test-Path -LiteralPath $before -PathType Container)) {
        if ($Record.phase -eq 'prepared' -and (Test-Path -LiteralPath $HomePath -PathType Container)) { return }
        throw 'The original Spotify recovery directory is missing.'
    }
    if (Test-Path -LiteralPath $HomePath) {
        $displaced = Join-Path $Recovery ('displaced-' + [guid]::NewGuid().ToString('N'))
        [IO.Directory]::Move($HomePath, $displaced)
    }
    if ($Record.hadSpotify) { [IO.Directory]::Move($before, $HomePath) }
}

function Invoke-SpotifyVersionChange([string]$Version, [scriptblock]$Install, [scriptblock]$Validate) {
    $homePath = Join-Path ([IO.Path]::GetFullPath($env:APPDATA)) 'Spotify'
    $recovery = Join-Path ([IO.Path]::GetFullPath($env:APPDATA)) 'SpotLabs-Spotify-Recovery'
    Assert-MaintenancePath $homePath
    Assert-MaintenancePath $recovery
    $null = New-Item -ItemType Directory -Force $recovery
    $journal = Join-Path $recovery 'pending.json'
    $last = Join-Path $recovery 'previous.json'
    if (Test-Path -LiteralPath $journal) { throw 'Run Manage-Spotify.ps1 Recover before starting another Spotify version change.' }
    if ((Test-Path -LiteralPath $homePath) -and !(Test-Path -LiteralPath $homePath -PathType Container)) { throw 'An unrelated file occupies the Spotify directory.' }
    if (Get-ChildItem -LiteralPath $homePath -Recurse -Force -ErrorAction SilentlyContinue | Where-Object {
        $_.Attributes -band [IO.FileAttributes]::ReparsePoint
    } | Select-Object -First 1) { throw 'The Spotify profile contains redirected entries and cannot be moved safely.' }
    $record = [ordered]@{id=[guid]::NewGuid().ToString('N'); hadSpotify=(Test-Path -LiteralPath $homePath -PathType Container); version=$Version; phase='prepared'}
    $before = Join-Path $recovery "before-$($record.id)"
    Write-MaintenanceRecord $journal $record
    try {
        if ($record.hadSpotify) { [IO.Directory]::Move($homePath, $before) }
        $record.phase = 'installing'
        Write-MaintenanceRecord $journal $record
        & $Install
        & $Validate (Join-Path $homePath 'Spotify.exe') $Version
        if ($record.hadSpotify) {
            foreach ($name in 'prefs','Users','ad-device-state') {
                $original = Join-Path $before $name
                if (Test-Path -LiteralPath $original) {
                    Assert-MaintenancePath $original
                    $replacement = Join-Path $homePath $name
                    Assert-MaintenancePath $replacement
                    if (Test-Path -LiteralPath $replacement) {
                        Move-Item -LiteralPath $replacement -Destination (Join-Path $recovery "new-$($record.id)-$name")
                    }
                    Copy-Item -LiteralPath $original -Destination $replacement -Recurse
                }
            }
        }
        $record.phase = 'complete'
        Write-MaintenanceRecord $last $record
        Remove-Item -LiteralPath $journal
    } catch {
        $failure = $_
        Stop-MaintenanceProcess (Join-Path $homePath 'Spotify.exe')
        Restore-ManagedSpotify $homePath $recovery $record
        Remove-Item -LiteralPath $journal
        throw $failure
    }
}
