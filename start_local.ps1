[CmdletBinding()]
param([switch]$Verify, [switch]$Rebuild, [switch]$NoOpen)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Verify) {
        $local = Join-Path $PSScriptRoot '.venv/Scripts/schemarelay.exe'
        $cli = if (Test-Path -LiteralPath $local) { $local } else { 'schemarelay' }
        foreach ($command in @('bench-layers', 'bench-llama', 'bench-v2', 'export-demo')) {
            & $cli $command --check
            if ($LASTEXITCODE) { throw "Verification failed for $command" }
        }
    }
    if ($Rebuild) {
        npm --prefix frontend ci
        if ($LASTEXITCODE) { throw 'npm ci failed' }
        foreach ($command in @('typecheck', 'build', 'build:offline')) {
            npm --prefix frontend run $command
            if ($LASTEXITCODE) { throw "Build failed for $command" }
        }
    }
    $viewer = Join-Path $PSScriptRoot 'standalone/SchemaRelay.html'
    if (-not (Test-Path -LiteralPath $viewer -PathType Leaf)) {
        throw 'Missing viewer. Run start_local.ps1 -Rebuild.'
    }
    Write-Output $viewer
    if (-not $NoOpen) { Invoke-Item -LiteralPath $viewer }
}
finally { Pop-Location }
