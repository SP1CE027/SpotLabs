function Test-SpotLabsMarketplaceManifest([string]$Path) {
    if (!(Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    try {
        $manifest = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json -ErrorAction Stop
        return [bool]($manifest.name -and $manifest.subfiles_extension -contains 'extension.js')
    } catch {
        return $false
    }
}

function Test-SpotLabsMarketplace([string]$Directory) {
    foreach ($name in 'index.js','extension.js','style.css') {
        if (!(Test-Path -LiteralPath (Join-Path $Directory $name) -PathType Leaf)) { return $false }
    }
    return Test-SpotLabsMarketplaceManifest (Join-Path $Directory 'manifest.json')
}

function Confirm-SpotLabsMarketplace([string]$Directory) {
    if (!(Test-SpotLabsMarketplace $Directory)) { throw "Spicetify Marketplace files are incomplete at $Directory." }
}

function Copy-SpotLabsMarketplace([string]$Source, [string]$Profile, [string]$Palette) {
    $destination = Join-Path $Profile 'CustomApps/marketplace'
    $files = 'manifest.json','index.js','extension.js','style.css'
    if (Test-Path -LiteralPath $destination) {
        if (!(Test-SpotLabsMarketplace $destination)) {
            Confirm-SpotLabsMarketplace $Source
            $directory = Get-Item -LiteralPath $destination
            if (!$directory.PSIsContainer -or ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw "A file or link conflicts with the Spicetify Marketplace directory at $destination."
            }
            foreach ($name in $files) {
                $target = Join-Path $destination $name
                if (!(Test-Path -LiteralPath $target)) {
                    Copy-Item -LiteralPath (Join-Path $Source $name) -Destination $target
                }
            }
            $manifest = Join-Path $destination 'manifest.json'
            if (!(Test-SpotLabsMarketplaceManifest $manifest)) {
                $file = Get-Item -LiteralPath $manifest
                if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw "A directory or link conflicts with the Spicetify Marketplace manifest at $manifest."
                }
                Copy-Item -LiteralPath (Join-Path $Source 'manifest.json') -Destination $manifest -Force
            }
            Confirm-SpotLabsMarketplace $destination
        }
    } else {
        Confirm-SpotLabsMarketplace $Source
        $parent = (New-Item -ItemType Directory -Force (Split-Path $destination -Parent)).FullName
        $pending = Join-Path $parent ('.spotlabs-marketplace-' + [guid]::NewGuid().ToString('N'))
        $null = New-Item -ItemType Directory $pending
        try {
            foreach ($name in $files) { Copy-Item -LiteralPath (Join-Path $Source $name) -Destination $pending }
            [IO.Directory]::Move($pending, $destination)
        } finally {
            if (Test-Path -LiteralPath $pending -PathType Container) {
                foreach ($name in $files) { Remove-Item -LiteralPath (Join-Path $pending $name) -ErrorAction SilentlyContinue }
                Remove-Item -LiteralPath $pending
            }
        }
    }
    $theme = Join-Path $Profile 'Themes/marketplace'
    if ($Palette -and !(Test-Path -LiteralPath $theme)) {
        $null = New-Item -ItemType Directory -Path $theme
        Copy-Item -LiteralPath $Palette -Destination (Join-Path $theme 'color.ini')
    }
}
