. (Join-Path $PSScriptRoot 'PE.ps1')

function Get-SpotLabsSpicetifyDirectory {
    if ($env:SPICETIFY_CONFIG) { return [IO.Path]::GetFullPath($env:SPICETIFY_CONFIG) }
    return Join-Path $env:APPDATA 'spicetify'
}

function Find-SpotifyDesktop {
    $paths = @((Join-Path $env:APPDATA 'Spotify/Spotify.exe'))
    $ini = Join-Path (Get-SpotLabsSpicetifyDirectory) 'config-xpui.ini'
    if (Test-Path -LiteralPath $ini) {
        $setting = Select-String -LiteralPath $ini -Pattern '^\s*spotify_path\s*=' | Select-Object -First 1
        if ($setting) {
            $configured = ($setting.Line -split '=', 2)[1].Trim()
            if ($configured) { $paths += Join-Path $configured 'Spotify.exe' }
        }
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

function Get-SpotifyInstallType($File) {
    if ($File) { return 'Win32' }
    if ((Get-Command Get-AppxPackage -ErrorAction SilentlyContinue) -and
        (Get-AppxPackage -Name 'SpotifyAB.SpotifyMusic' -ErrorAction SilentlyContinue)) { return 'Microsoft Store' }
    return 'Missing'
}

function Confirm-SpotifySignature($File) {
    if (!$File) {
        if ((Get-SpotifyInstallType $File) -eq 'Microsoft Store') {
            throw 'This version of SpotLabs requires Spotify Win32 Desktop. Microsoft Store Spotify is installed.'
        }
        throw 'Install and open the genuine Win32 Spotify Desktop app from spotify.com.'
    }
    if ((Get-WindowsPEMachine $File.FullName) -ne 0x8664) { throw 'SpotLabs requires the Windows x64 Spotify Desktop executable.' }
    Import-Module -Name (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop
    $signature = Get-AuthenticodeSignature -LiteralPath $File.FullName
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Spotify AB(?:,|$)') {
        throw 'Spotify Desktop does not have a valid Spotify AB signature.'
    }
}

function Get-SpotifyCompatibility($File, $Compatibility, [string]$PreviewSpotifyVersion) {
    $approved = @($Compatibility.verifiedSpotLabs | Where-Object { $_ }) |
        Sort-Object -Property { [version]$_ } -Descending | Select-Object -First 1
    if (!$File) {
        return [pscustomobject]@{
            State = 'missing'; Supported = $false; PreviewEligible = $false; Installed = $null; Approved = $approved
            Message = 'A Win32 Spotify Desktop installation was not detected.'
        }
    }
    $reported = [string]$File.VersionInfo.ProductVersion
    [version]$installed = $null
    $supported = $reported -in $Compatibility.supportedSpotify
    $candidate = !$supported -and $Compatibility.releaseVerified -eq $false -and
        $Compatibility.windowsCandidate -and
        $reported -ceq $Compatibility.windowsCandidate
    $preview = $candidate -and $PreviewSpotifyVersion -ceq $reported
    $state = if ($supported) { 'supported' }
        elseif ($preview) { 'preview-enabled' }
        elseif ($candidate) { 'preview-available' }
        elseif (!$approved -or ![version]::TryParse($reported, [ref]$installed)) { 'unknown' }
        elseif ($installed -gt [version]$approved) { 'newer' }
        else { 'older' }
    $message = if ($supported) { "Spotify Desktop $reported is supported." }
        elseif ($preview) { "Spotify Desktop $reported is enabled for this SpotLabs preview." }
        elseif ($candidate) { "Spotify $reported is available for preview testing. The integration passed an isolated setup check. Playback inside Spotify still needs verification." }
        else { "Spotify $reported is outside this build's compatibility list. Approved build: $approved." }
    return [pscustomobject]@{
        State = $state; Supported = ($supported -or $preview); PreviewEligible = [bool]$candidate
        Installed = $reported; Approved = $approved
        Message = $message
    }
}

function Test-SpotifyDesktop($File, $Compatibility, [string]$PreviewSpotifyVersion) {
    Confirm-SpotifySignature $File
    $support = Get-SpotifyCompatibility $File $Compatibility $PreviewSpotifyVersion
    if (!$support.Supported) { throw $support.Message }
    return $support.Installed
}
