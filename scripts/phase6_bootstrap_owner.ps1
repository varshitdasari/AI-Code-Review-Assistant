param(
    [string]$ApiBaseUrl = "http://localhost:8000"
)

$ErrorActionPreference = "Stop"

function ConvertFrom-SecureInput {
    param([Parameter(Mandatory = $true)][Security.SecureString]$Value)
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    }
}

Write-Host "First workspace owner setup" -ForegroundColor Cyan
$workspaceName = Read-Host "Company/workspace name"
$username = Read-Host "Owner username"
$email = Read-Host "Owner email"
$displayName = Read-Host "Owner display name"
$bootstrapSecure = Read-Host "One-time WORKSPACE_BOOTSTRAP_TOKEN" -AsSecureString
$passwordSecure = Read-Host "Owner password (12+ chars, letters and numbers)" -AsSecureString

$bootstrapToken = ConvertFrom-SecureInput -Value $bootstrapSecure
$password = ConvertFrom-SecureInput -Value $passwordSecure

try {
    $payload = @{
        workspace_name = $workspaceName
        owner_username = $username
        owner_email = $email
        owner_display_name = $displayName
        owner_password = $password
    }
    $headers = @{ "X-Workspace-Bootstrap-Token" = $bootstrapToken }
    $body = $payload | ConvertTo-Json -Depth 3
    $result = Invoke-RestMethod -Method Post `
        -Uri "$($ApiBaseUrl.TrimEnd('/'))/api/v1/workspace-auth/bootstrap" `
        -Headers $headers -ContentType "application/json" -Body $body
    $result | ConvertTo-Json -Depth 5
    Write-Host "Owner created. Remove WORKSPACE_BOOTSTRAP_TOKEN from .env and restart the API." -ForegroundColor Green
}
catch {
    Write-Error "Owner bootstrap failed. Check the API response and .env configuration. $($_.Exception.Message)"
    exit 1
}
finally {
    $bootstrapToken = $null
    $password = $null
    $body = $null
    $payload = $null
    $headers = $null
}
