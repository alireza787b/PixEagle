param(
    [Parameter(Mandatory = $true)]
    [string]$Path,
    [switch]$Directory
)

$ErrorActionPreference = "Stop"

$item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
if (($Directory -and -not $item.PSIsContainer) -or
    (-not $Directory -and $item.PSIsContainer) -or
    (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)) {
    throw "Credential path type is invalid or uses a reparse point: $Path"
}

$currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
if (-not $currentSid) {
    throw "Could not resolve the current Windows user SID"
}

$acl = if ($Directory) {
    [System.Security.AccessControl.DirectorySecurity]::new()
} else {
    [System.Security.AccessControl.FileSecurity]::new()
}
# An owner can set the DACL without WRITE_OWNER. Secondary NTFS drives
# commonly grant Modify only, so avoid requesting a redundant owner change.
$ownerSection = [System.Security.AccessControl.AccessControlSections]::Owner
$previous = if ($PSVersionTable.PSEdition -eq "Core") {
    [System.IO.FileSystemAclExtensions]::GetAccessControl($item, $ownerSection)
} else {
    $item.GetAccessControl($ownerSection)
}
if ($previous.GetOwner([System.Security.Principal.SecurityIdentifier]) -ne $currentSid) {
    $acl.SetOwner($currentSid)
}
$acl.SetAccessRuleProtection($true, $false)
$rule = if ($Directory) {
    [System.Security.AccessControl.FileSystemAccessRule]::new(
        $currentSid,
        [System.Security.AccessControl.FileSystemRights]::FullControl,
        (
            [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor
            [System.Security.AccessControl.InheritanceFlags]::ObjectInherit
        ),
        [System.Security.AccessControl.PropagationFlags]::None,
        [System.Security.AccessControl.AccessControlType]::Allow
    )
} else {
    [System.Security.AccessControl.FileSystemAccessRule]::new(
        $currentSid,
        [System.Security.AccessControl.FileSystemRights]::FullControl,
        [System.Security.AccessControl.AccessControlType]::Allow
    )
}
$acl.SetAccessRule($rule)
# Do not request audit rules. Standard accounts lack SeSecurityPrivilege,
# and owner-only verification uses just the owner SID and protected DACL.
$sections = [System.Security.AccessControl.AccessControlSections]'Owner, Access'
if ($PSVersionTable.PSEdition -eq "Core") {
    [System.IO.FileSystemAclExtensions]::SetAccessControl($item, $acl)
    $verified = [System.IO.FileSystemAclExtensions]::GetAccessControl($item, $sections)
} elseif ($Directory) {
    [System.IO.Directory]::SetAccessControl($item.FullName, $acl)
    $verified = [System.IO.Directory]::GetAccessControl($item.FullName, $sections)
} else {
    [System.IO.File]::SetAccessControl($item.FullName, $acl)
    $verified = [System.IO.File]::GetAccessControl($item.FullName, $sections)
}
$owner = $verified.GetOwner(
    [System.Security.Principal.SecurityIdentifier]
)
$rules = @($verified.GetAccessRules(
    $true,
    $true,
    [System.Security.Principal.SecurityIdentifier]
))
$fullControl = [System.Security.AccessControl.FileSystemRights]::FullControl
if (-not $verified.AreAccessRulesProtected -or
    $owner.Value -ne $currentSid.Value -or
    $rules.Count -ne 1 -or
    $rules[0].IdentityReference.Value -ne $currentSid.Value -or
    $rules[0].AccessControlType -ne
        [System.Security.AccessControl.AccessControlType]::Allow -or
    (($rules[0].FileSystemRights -band $fullControl) -ne $fullControl)) {
    throw "Could not verify an owner-only credential ACL: $Path"
}

$kind = if ($Directory) { "directory" } else { "file" }
Write-Host "   [OK] Dashboard credential $kind ACL is owner-only"
