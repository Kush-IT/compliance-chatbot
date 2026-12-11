# Reset the PostgreSQL 'postgres' password and create the app database.
# Run in an ADMIN PowerShell:  powershell -ExecutionPolicy Bypass -File D:\compliance-bot\scripts\reset_postgres_password.ps1
# For a few seconds, logins from this computer only (127.0.0.1) need no password.
# The original pg_hba.conf is always restored, even if a step fails.
$ErrorActionPreference = 'Stop'
$pg      = 'C:\Program Files\PostgreSQL\16'
$hba     = "$pg\data\pg_hba.conf"
$backup  = "$hba.bak-reset"
$service = 'postgresql-x64-16'
$psql    = "$pg\bin\psql.exe"
$setup   = Join-Path $PSScriptRoot 'setup_postgres.sql'

Copy-Item $hba $backup -Force
try {
    (Get-Content $hba) -replace '^(host\s+all\s+all\s+127\.0\.0\.1/32\s+)scram-sha-256', '${1}trust' |
        Set-Content $hba -Encoding ascii
    Restart-Service $service
    Start-Sleep -Seconds 3

    Write-Host "`nChoose a NEW password for the postgres admin account:" -ForegroundColor Cyan
    & $psql -h 127.0.0.1 -U postgres -c '\password postgres'
    if ($LASTEXITCODE -ne 0) { throw 'Setting the postgres password failed.' }

    Write-Host "`nCreating database 'compliance'. Choose a password for the app user compliance_app:" -ForegroundColor Cyan
    & $psql -h 127.0.0.1 -U postgres -f $setup
    if ($LASTEXITCODE -ne 0) { throw 'Creating the database failed.' }
}
finally {
    Copy-Item $backup $hba -Force
    Remove-Item $backup
    Restart-Service $service
    Write-Host "`nPassword login restored (pg_hba.conf is back to scram-sha-256)." -ForegroundColor Green
}
