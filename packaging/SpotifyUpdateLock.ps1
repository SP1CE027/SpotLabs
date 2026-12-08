. (Join-Path $PSScriptRoot 'Maintenance.ps1')

function Get-SpotifyUpdateRules([string]$Cache) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $deny = [Security.AccessControl.AccessControlType]::Deny
    @(
        @{Path=$Cache; Rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,'DeleteSubdirectoriesAndFiles','None','None',$deny)}
        @{Path=(Join-Path $Cache 'Update'); Rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,'Write,Delete,DeleteSubdirectoriesAndFiles,ExecuteFile','ContainerInherit,ObjectInherit','None',$deny)}
    )
}

function Get-SpotifyOwnedUpdateRules($Entry) {
    Assert-MaintenancePath $Entry.Path
    if (!(Test-Path -LiteralPath $Entry.Path)) { return }
    if (!(Test-Path -LiteralPath $Entry.Path -PathType Container)) { throw 'Spotify staging must use ordinary directories.' }
    $acl = Get-Acl -LiteralPath $Entry.Path
    $acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]) | Where-Object {
        $_.IdentityReference -eq $Entry.Rule.IdentityReference -and
        $_.AccessControlType -eq $Entry.Rule.AccessControlType
    }
}

function Test-SpotifyUpdateRule($Rule, $Expected) {
    $Rule.FileSystemRights -eq $Expected.FileSystemRights -and $Rule.InheritanceFlags -eq $Expected.InheritanceFlags -and
        $Rule.PropagationFlags -eq $Expected.PropagationFlags
}

function Get-SpotifyUpdateLockStatus([string]$Cache, [string]$Journal) {
    Assert-MaintenancePath $Journal
    $owned = Test-Path -LiteralPath $Journal -PathType Leaf
    $rules = @(foreach ($entry in (Get-SpotifyUpdateRules $Cache)) {
        Get-SpotifyOwnedUpdateRules $entry | Where-Object { Test-SpotifyUpdateRule $_ $entry.Rule }
    })
    if ($owned) {
        if ($rules.Count -eq 2) { return 'Locked' }
        return 'Lock needs recovery'
    }
    if ($rules.Count) { return 'Managed outside SpotLabs' }
    return 'Unlocked'
}

function Set-SpotifyUpdateLock([string]$Cache, [string]$Journal, [bool]$Enable) {
    $status = Get-SpotifyUpdateLockStatus $Cache $Journal
    $entries = Get-SpotifyUpdateRules $Cache
    if (!$Enable) {
        if (!(Test-Path -LiteralPath $Journal -PathType Leaf)) { return }
        $record = Get-Content -LiteralPath $Journal -Raw | ConvertFrom-Json
        if ($record.cache -cne $Cache) { throw 'The update lock belongs to another Spotify cache.' }
        foreach ($entry in $entries) {
            $matches = @(Get-SpotifyOwnedUpdateRules $entry | Where-Object { Test-SpotifyUpdateRule $_ $entry.Rule })
            if (!$matches.Count) { continue }
            $acl = Get-Acl -LiteralPath $entry.Path
            foreach ($rule in $matches) { $acl.RemoveAccessRuleSpecific($rule) }
            Set-Acl -LiteralPath $entry.Path -AclObject $acl
        }
        Remove-Item -LiteralPath $Journal
        return
    }
    if ($status -eq 'Locked') { return }
    if ($status -ne 'Unlocked') { throw "Update permissions require attention: $status." }
    foreach ($entry in $entries) {
        if (@(Get-SpotifyOwnedUpdateRules $entry).Count) { throw 'The current user already has custom deny permissions in the Spotify cache.' }
    }
    $null = New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Journal)
    Write-MaintenanceRecord $Journal @{cache=$Cache}
    try {
        [void][IO.Directory]::CreateDirectory((Join-Path $Cache 'Update'))
        foreach ($entry in ($entries[1], $entries[0])) {
            $acl = Get-Acl -LiteralPath $entry.Path
            $acl.AddAccessRule($entry.Rule)
            Set-Acl -LiteralPath $entry.Path -AclObject $acl
        }
        if ((Get-SpotifyUpdateLockStatus $Cache $Journal) -ne 'Locked') { throw 'The Spotify staging hold did not apply.' }
    } catch {
        Set-SpotifyUpdateLock $Cache $Journal $false
        throw
    }
}
