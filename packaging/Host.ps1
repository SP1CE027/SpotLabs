function Find-SpotifyDesktop {
    $paths = @((Join-Path $env:APPDATA 'Spotify/Spotify.exe'))
    $ini = Join-Path $env:APPDATA 'spicetify/config-xpui.ini'
    if (Test-Path -LiteralPath $ini) {
        $setting = Select-String -LiteralPath $ini -Pattern '^\s*spotify_path\s*=' | Select-Object -First 1
        if ($setting) { $paths += Join-Path (($setting.Line -split '=', 2)[1].Trim()) 'Spotify.exe' }
    }
    $paths += @(Get-Process -Name Spotify -ErrorAction SilentlyContinue | ForEach-Object Path)
    foreach ($root in 'HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\Spotify.exe',
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\App Paths\Spotify.exe') {
        if (Test-Path -LiteralPath $root) { $paths += (Get-Item -LiteralPath $root).GetValue('') }
    }
    foreach ($path in ($paths | Where-Object { $_ } | Select-Object -Unique)) {
        if ($path -match '\\WindowsApps\\' -or !(Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        $file = Get-Item -LiteralPath $path
        if (Test-Path -LiteralPath (Join-Path $file.Directory 'Apps') -PathType Container) { return $file }
    }
}

function Confirm-SpotifySignature($File) {
    if (!$File) { throw 'Install and open the Win32 Spotify Desktop app from spotify.com. The Microsoft Store build is outside this release.' }
    Import-Module -Name (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop
    $signature = Get-AuthenticodeSignature -FilePath $File.FullName
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Spotify AB(?:,|$)') {
        throw 'Spotify Desktop does not have a valid Spotify AB signature.'
    }
}

function Get-SpotifyCompatibility($File, $Compatibility) {
    $approved = @($Compatibility.verifiedSpotLabs | Where-Object { $_ }) |
        Sort-Object -Property { [version]$_ } -Descending | Select-Object -First 1
    if (!$File) {
        return [pscustomobject]@{
            State = 'missing'; Supported = $false; Installed = $null; Approved = $approved
            Message = 'A Win32 Spotify Desktop installation was not detected.'
        }
    }
    $reported = [string]$File.VersionInfo.ProductVersion
    [version]$installed = $null
    $supported = $reported -in $Compatibility.supportedSpotify
    $state = if ($supported) { 'supported' }
        elseif (!$approved -or ![version]::TryParse($reported, [ref]$installed)) { 'unknown' }
        elseif ($installed -gt [version]$approved) { 'newer' }
        else { 'older' }
    $message = if ($supported) { "Spotify Desktop $reported is supported." }
        else { "Spotify $reported requires a compatible SpotLabs release. Approved build: $approved. Supported builds: $($Compatibility.supportedSpotify -join ', ')." }
    return [pscustomobject]@{
        State = $state; Supported = $supported; Installed = $reported; Approved = $approved
        Message = $message
    }
}

function Test-SpotifyDesktop($File, $Compatibility) {
    Confirm-SpotifySignature $File
    $support = Get-SpotifyCompatibility $File $Compatibility
    if (!$support.Supported) { throw $support.Message }
    return $support.Installed
}
