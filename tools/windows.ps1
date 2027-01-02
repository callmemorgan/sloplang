#Requires -Version 7.4
# Build the checked seed, live compiler and native tools from a Windows checkout.
# A release uses -Optimize 2, which takes longer.
param([string] $Zig = $env:ZIG, [ValidateSet('1', '2')] [string] $Optimize = '1')

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Build = Join-Path $Root 'build'
$Slopc = Join-Path $Build 'slopc.exe'
$Utf8 = [Text.UTF8Encoding]::new($false)
if (!$Zig) {
    $Zig = Join-Path $Root '.venv/Lib/site-packages/ziglang/zig.exe'
    if (!(Test-Path -LiteralPath $Zig)) { $Zig = 'zig' }
}
$Zig = (Get-Command -CommandType Application -Name $Zig).Source
if ((& $Zig version) -cne '0.16.0' -or $LASTEXITCODE) { throw 'Expected Zig 0.16.0' }

function Assert-Bytes([string] $Label, [byte[]] $Actual, [byte[]] $Expected) {
    if (![Linq.Enumerable]::SequenceEqual[byte]($Actual, $Expected)) {
        throw "$Label differs ($($Actual.Length) bytes, expected $($Expected.Length))"
    }
}

function Start-SlopProgram([string] $Program, [string[]] $Arguments, [string] $Directory = $Root, [hashtable] $Environment = @{}) {
    $info = [Diagnostics.ProcessStartInfo]::new($Program)
    $info.WorkingDirectory = $Directory
    foreach ($name in $Environment.Keys) { $info.Environment[$name] = $Environment[$name] }
    $info.UseShellExecute = $false
    $info.RedirectStandardInput = $info.RedirectStandardOutput = $info.RedirectStandardError = $true
    $info.StandardInputEncoding = $info.StandardErrorEncoding = $Utf8
    foreach ($arg in $Arguments) { $info.ArgumentList.Add($arg) }
    [Diagnostics.Process]::Start($info)
}

# Keep compiler output, embedded NULs and file contents out of text pipelines.
function Invoke-SlopProgram {
    param([string] $Program, [string[]] $Arguments = @(), [byte[]] $Data = @(),
          [int] $Status = 0, [string] $Stderr = '', [switch] $Prefix,
          [string] $Directory = $Root, [hashtable] $Environment = @{})
    $child = Start-SlopProgram $Program $Arguments $Directory $Environment
    $output = [IO.MemoryStream]::new()
    try {
        $read = $child.StandardOutput.BaseStream.CopyToAsync($output)
        $errors = $child.StandardError.ReadToEndAsync()
        $write = $child.StandardInput.BaseStream.WriteAsync($Data, 0, $Data.Length)
        if (!$write.Wait(120000)) { throw "Timed out writing to $Program" }
        $child.StandardInput.Close()
        if (!$child.WaitForExit(120000)) { throw "Timed out running $Program $Arguments" }
        $read.Wait()
        $message = $errors.GetAwaiter().GetResult()
        if ($child.ExitCode -ne $Status -or
            $(if ($Prefix) { !$message.StartsWith($Stderr, [StringComparison]::Ordinal) }
              else { $message -cne $Stderr })) {
            throw "$Program $Arguments exited $($child.ExitCode), expected $Status. stderr: $message"
        }
        return ,$output.ToArray()
    } finally {
        if (!$child.HasExited) { $child.Kill($true) }
        $child.Dispose()
        $output.Dispose()
    }
}

function Build-WindowsC {
    param([string] $Source, [string] $Destination, [string] $Target = 'x86_64-windows-gnu',
          [string] $Level = $Optimize, [string[]] $Flags = @())
    # -s also leaves out the build time and the path of a PDB file, so a second build is identical.
    # -I would hide MinGW's <process.h> behind bootstrap/process.h.
    & $Zig cc -target $Target -std=c11 -iquote "$Root/bootstrap" -pthread -D_FILE_OFFSET_BITS=64 `
        -fno-optimize-sibling-calls -Wframe-larger-than=262144 -DSLOP_CHECK_FRAMES -g0 -s "-O$Level" `
        @Flags $Source -lbcrypt -lshell32 -lntdll -ladvapi32 -o $Destination
    if ($LASTEXITCODE) { throw "Zig failed to build $Destination" }
}

function Build-SlopProgram {
    param([string] $Source, [string] $Destination, [switch] $NoVerify, [string[]] $Flags = @())
    $options = @('--root', '.', '--file', $Source)
    if ($NoVerify) { $options += '--no-verify' }
    $code = Invoke-SlopProgram $Slopc $options
    [IO.File]::WriteAllBytes("$Destination.c", $code)
    Build-WindowsC "$Destination.c" $Destination -Flags $Flags
}

# Independently enumerate the inputs. A manifest cannot add or omit a header.
$seed = 'bootstrap/snapshot/slopc.c'
[string[]] $headers = (Get-ChildItem -LiteralPath "$Root/bootstrap" -File -Filter '*.h').Name
[array]::Sort($headers, [StringComparer]::Ordinal)
$files = @($seed) + @($headers | ForEach-Object { "bootstrap/$_" }) + 'bootstrap/compile_driver.c'
$manifest = foreach ($file in $files) {
    $digest = (Get-FileHash -LiteralPath "$Root/$file" -Algorithm SHA256).Hash.ToLowerInvariant()
    "$digest  $file`n"
}
Assert-Bytes 'Bootstrap manifest' $Utf8.GetBytes(($manifest -join '')) `
    ([IO.File]::ReadAllBytes("$Root/bootstrap/snapshot/manifest.sha256"))

[void][IO.Directory]::CreateDirectory($Build)
Build-WindowsC "$Root/$seed" "$Build/seed.exe" -Level 1
$front = @('tokenizer.slop', 'parser.slop')
[string[]] $rest = (Get-ChildItem -LiteralPath "$Root/compiler" -File -Filter '*.slop').Name |
    Where-Object { $_ -cnotin $front }
[array]::Sort($rest, [StringComparer]::Ordinal)
$source = [IO.MemoryStream]::new()
foreach ($name in $front + $rest) {
    $part = [IO.File]::ReadAllBytes("$Root/compiler/$name")
    $source.Write($part, 0, $part.Length)
}
$compiler = $source.ToArray()
$source.Dispose()
$stage2 = Invoke-SlopProgram "$Build/seed.exe" @('--compiler') $compiler
Assert-Bytes 'Seed C' $stage2 ([IO.File]::ReadAllBytes("$Root/$seed"))
$core = Invoke-SlopProgram "$Build/seed.exe" @('--core') ([IO.File]::ReadAllBytes("$Root/std/core.slop"))
Assert-Bytes 'Core header' $core ([IO.File]::ReadAllBytes("$Root/bootstrap/core.h"))
[IO.File]::WriteAllBytes("$Build/stage2.c", $stage2)
Build-WindowsC "$Build/stage2.c" "$Build/stage2.exe" -Level 1
$stage3 = Invoke-SlopProgram "$Build/stage2.exe" @('--compiler') $compiler
Assert-Bytes 'Stage 3 C' $stage3 $stage2
[IO.File]::WriteAllBytes("$Build/stage3.c", $stage3)
Build-WindowsC "$Build/stage3.c" $Slopc
Write-Output 'The seed reproduced both files, and stages 2 and 3 emitted identical C.'

Build-SlopProgram 'tools/native_kernel/main.slop' "$Build/slop-verify.exe" -Flags '-DSLOP_RECURSION_LIMIT=16384'
foreach ($name in 'outline', 'fmt', 'test') {
    Build-SlopProgram "tools/$name.slop" "$Build/slop-$name.exe"
}
# Linux checks the contracts in the apps. That takes Z3.
foreach ($name in 'sgrep', 'sfd', 'sdu', 'sjq', 'sawk', 'scsv', 'sdiff', 'sparallel') {
    Build-SlopProgram "apps/$name.slop" "$Build/$name.exe" -NoVerify
}

& $Zig cc -target x86_64-windows-gnu -std=c11 -g0 -s -O2 -Wall -Wextra -Werror `
    "$Root/tools/slop_win.c" -lshell32 -ladvapi32 -lbcrypt -o "$Build/slop.exe"
if ($LASTEXITCODE) { throw 'Failed to build slop.exe' }
