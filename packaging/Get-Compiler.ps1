param([string]$Folder = (Join-Path $env:LOCALAPPDATA 'Programs/Inno Setup 6'))
$ErrorActionPreference = 'Stop'
$setup = Join-Path ([IO.Path]::GetTempPath()) ('SpotLabs-ISCC-' + [guid]::NewGuid().ToString('N') + '.exe')
. (Join-Path $PSScriptRoot 'Dependencies.ps1')
try {
    $url = 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/innosetup-6.7.3.exe'
    Get-PinnedFile $url '9C73C3BAE7ED48D44112A0F48E66742C00090BDB5BEF71D9D3C056C66E97B732' $setup
    $process = Start-Process -FilePath $setup -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CURRENTUSER',('/DIR="' + $Folder + '"') -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -or !(Test-Path -LiteralPath (Join-Path $Folder 'ISCC.exe'))) { throw 'Pinned Inno Setup installation failed.' }
} finally { if (Test-Path -LiteralPath $setup) { Remove-Item -LiteralPath $setup } }
