$ErrorActionPreference = 'Stop'
$repoWindows = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$repoWsl = (& wsl.exe -d Ubuntu -- wslpath -a $repoWindows).Trim()
if ($LASTEXITCODE -ne 0 -or -not $repoWsl) {
    throw 'Ubuntu/WSL est inaccessible. Ouvre Ubuntu une fois et vérifie que la distribution s’appelle Ubuntu.'
}
& wsl.exe -d Ubuntu -u root -- bash "$repoWsl/scripts/stop-project.sh"
exit $LASTEXITCODE
