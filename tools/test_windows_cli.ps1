#Requires -Version 7.4
# Run after tools/windows.ps1 has built the companion programs.
param([string] $Zig = $env:ZIG, [string] $Python, [string] $Bundle = 'build/bytes.wasm')
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
if (!$Zig) { $Zig = "$Root/.venv/Lib/site-packages/ziglang/zig.exe" }
if (!$Python) { $Python = "$Root/.venv/Scripts/python.exe" }
$Zig = (Get-Command -CommandType Application -Name $Zig).Source
$Python = (Get-Command -CommandType Application -Name $Python).Source
if ((& $Zig version) -cne '0.16.0' -or $LASTEXITCODE) { throw 'Expected Zig 0.16.0' }
$Bundle = [IO.Path]::GetFullPath($Bundle, $Root)
& $Python -I -B -X utf8 "$Root/tools/windows_cli_checks.py" --zig $Zig --bundle $Bundle
if ($LASTEXITCODE) { throw 'Windows CLI tests failed' }
