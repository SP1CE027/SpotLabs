function Write-MaintenanceRecord([string]$Path, $Record) {
    Assert-MaintenancePath $Path
    $pending = "$Path.new-" + [guid]::NewGuid().ToString('N')
    try {
        [IO.File]::WriteAllText($pending, ($Record | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($pending, $Path, [NullString]::Value) }
        else { [IO.File]::Move($pending, $Path) }
    } finally {
        if ([IO.File]::Exists($pending)) { [IO.File]::Delete($pending) }
    }
}

function Assert-MaintenancePath([string]$Path) {
    $current = [IO.Path]::GetFullPath($Path)
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "A redirected path prevents safe maintenance: $current"
            }
        }
        $current = [IO.Path]::GetDirectoryName($current)
    }
}

function Get-MaintenanceLock([string]$Name) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $mutex = [Threading.Mutex]::new($false, "Global\$Name-$sid")
    try {
        try { $held = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $held = $true }
        if (!$held) { throw 'Another maintenance operation is running.' }
        return $mutex
    } catch {
        $mutex.Dispose()
        throw
    }
}

function Stop-MaintenanceProcess([string]$Path) {
    $name = [IO.Path]::GetFileNameWithoutExtension($Path)
    foreach ($process in (Get-Process -Name $name -ErrorAction SilentlyContinue | Where-Object Path -eq $Path)) {
        $null = $process.CloseMainWindow()
        if (!$process.WaitForExit(4000)) { $process.Kill(); $null = $process.WaitForExit(5000) }
    }
}

function Invoke-UpdateTransaction([string]$Pending, [string]$Previous, $Record, [scriptblock]$Apply, [scriptblock]$Restore) {
    Write-MaintenanceRecord $Pending $Record
    try {
        & $Apply
        Write-MaintenanceRecord $Previous $Record
    } catch {
        $failure = $_
        & $Restore $Record
        Remove-Item -LiteralPath $Pending
        throw $failure
    }
    Remove-Item -LiteralPath $Pending
}
