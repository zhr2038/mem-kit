[CmdletBinding()]
param(
    [string]$Bin,
    [switch]$AddToPath
)
$ErrorActionPreference = 'Stop'
if (-not $Bin) {
    $legacy = Join-Path $HOME '.codex\bin'
    if (Test-Path -LiteralPath (Join-Path $legacy 'mem-config.json')) {
        $Bin = $legacy
    } else {
        $Bin = Join-Path $HOME '.local\bin'
    }
}
$Bin = [System.IO.Path]::GetFullPath($Bin)
$python = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
& $python -c 'import sys; sys.exit(sys.version_info < (3, 8))'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.8 or later must be on PATH.' }
$files = [ordered]@{
    'mem_core.py' = '..\mem'
    'mem_windows_io.py' = 'mem_windows_io.py'
    'mem_sessions.py' = 'mem_sessions.py'
    'mem.py' = 'mem.py'
    'mem.cmd' = 'mem.cmd'
    'mem' = 'mem'
    'mem-LICENSE' = '..\LICENSE'
    'mem-README.md' = 'README.md'
}
foreach ($source in $files.Values) {
    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $source) -PathType Leaf)) {
        throw "Missing $source. Extract the full archive before installation."
    }
}
$prior = Join-Path $Bin 'mem.py'
$known = (Test-Path -LiteralPath $prior) -and
    (Select-String -LiteralPath $prior -Pattern 'mem-kit|mem-windows:begin' -Quiet)
foreach ($file in $files.Keys) {
    $target = Join-Path $Bin $file
    if (Test-Path -LiteralPath $target) {
        if (-not $known) { throw "Existing file $target. Use a different -Bin." }
        if ((Get-Item -LiteralPath $target -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing to replace a linked file at $target"
        }
    }
}
New-Item -Path $Bin -ItemType Directory -Force | Out-Null
foreach ($file in $files.Keys) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $files[$file]) -Destination (Join-Path $Bin $file) -Force
}
$command = Join-Path $Bin 'mem.cmd'
& $command --version
if ($LASTEXITCODE -ne 0) { throw 'The Windows launcher failed its version check.' }
if ($AddToPath) {
    $oldPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (($oldPath -split ';') -notcontains $Bin) {
        [Environment]::SetEnvironmentVariable('Path', "$Bin;$oldPath", 'User')
    }
    if (($env:Path -split ';') -notcontains $Bin) { $env:Path = "$Bin;$env:Path" }
}
Write-Output "Installed $command. Existing registrations are preserved."
Write-Output 'Use mem init --agents with your chosen agents, then mem install to preview rules.'
