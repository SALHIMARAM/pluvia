[CmdletBinding()]
param(
    [string]$ContainerName = "pluvia-db",
    [string]$BackupRoot
)

$ErrorActionPreference = "Stop"

$repositoryRoot = Split-Path -Parent $PSScriptRoot
$uploadsPath = Join-Path $repositoryRoot "services\api\uploads"
if ([string]::IsNullOrWhiteSpace($BackupRoot)) {
    $BackupRoot = Join-Path $repositoryRoot "backups"
}
$BackupRoot = [System.IO.Path]::GetFullPath($BackupRoot)

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI was not found on PATH."
}

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss_fff"
$backupDirectory = Join-Path $BackupRoot $timestamp
New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null
if (Test-Path -LiteralPath $backupDirectory) {
    throw "Backup directory already exists: $backupDirectory"
}
New-Item -ItemType Directory -Path $backupDirectory | Out-Null

$dbUserOutput = & docker exec $ContainerName printenv POSTGRES_USER
if ($LASTEXITCODE -ne 0) {
    throw "Could not read POSTGRES_USER from container '$ContainerName'."
}
$dbNameOutput = & docker exec $ContainerName printenv POSTGRES_DB
if ($LASTEXITCODE -ne 0) {
    throw "Could not read POSTGRES_DB from container '$ContainerName'."
}
$dbUser = ($dbUserOutput -join "").Trim()
$dbName = ($dbNameOutput -join "").Trim()
if ([string]::IsNullOrWhiteSpace($dbUser) -or [string]::IsNullOrWhiteSpace($dbName)) {
    throw "Container '$ContainerName' did not provide a database user and name."
}

$dumpName = "pluvia_$timestamp.dump"
$containerDumpPath = "/tmp/$dumpName"
$databaseDumpPath = Join-Path $backupDirectory $dumpName
$uploadsArchivePath = Join-Path $backupDirectory "uploads_$timestamp.zip"
$dumpAttempted = $false

try {
    $dumpAttempted = $true
    & docker exec $ContainerName pg_dump -U $dbUser -d $dbName -Fc -f $containerDumpPath
    if ($LASTEXITCODE -ne 0) {
        throw "pg_dump failed in container '$ContainerName'."
    }

    & docker cp "${ContainerName}:${containerDumpPath}" $databaseDumpPath
    if ($LASTEXITCODE -ne 0) {
        throw "Could not copy the PostgreSQL dump from container '$ContainerName'."
    }
}
finally {
    if ($dumpAttempted) {
        & docker exec $ContainerName rm -f $containerDumpPath
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "Could not remove temporary dump '$containerDumpPath' from '$ContainerName'."
        }
    }
}

if (-not (Test-Path -LiteralPath $databaseDumpPath -PathType Leaf)) {
    throw "The database dump was not created: $databaseDumpPath"
}
if ((Get-Item -LiteralPath $databaseDumpPath).Length -le 0) {
    throw "The database dump is empty: $databaseDumpPath"
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$uploadsSource = $uploadsPath
$temporaryEmptyUploadsPath = $null
if (-not (Test-Path -LiteralPath $uploadsPath -PathType Container)) {
    $temporaryEmptyUploadsPath = Join-Path $backupDirectory "empty-uploads-source"
    New-Item -ItemType Directory -Path $temporaryEmptyUploadsPath | Out-Null
    $uploadsSource = $temporaryEmptyUploadsPath
    Write-Output "Uploads directory does not exist; creating a valid empty ZIP archive."
}

try {
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $uploadsSource,
        $uploadsArchivePath,
        [System.IO.Compression.CompressionLevel]::Optimal,
        $false
    )
}
finally {
    if ($temporaryEmptyUploadsPath) {
        Remove-Item -LiteralPath $temporaryEmptyUploadsPath -Recurse -Force
    }
}

if (-not (Test-Path -LiteralPath $uploadsArchivePath -PathType Leaf)) {
    throw "The uploads archive was not created: $uploadsArchivePath"
}
if ((Get-Item -LiteralPath $uploadsArchivePath).Length -le 0) {
    throw "The uploads archive is empty or invalid: $uploadsArchivePath"
}

Write-Output "Backup completed: $backupDirectory"
Get-Item -LiteralPath $databaseDumpPath, $uploadsArchivePath |
    Select-Object FullName, Length
