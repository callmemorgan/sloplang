#Requires -Version 7.4
param([string] $Zig = $env:ZIG)
. "$PSScriptRoot/windows.ps1" -Zig $Zig

$outline = Invoke-SlopProgram "$Build/slop-outline.exe" -Data $Utf8.GetBytes("fn add(a b:usize)->usize = a+b`n")
Assert-Bytes 'Outline' $outline $Utf8.GetBytes("add`t0`n")
$fmt = Invoke-SlopProgram "$Build/slop-fmt.exe" -Data $Utf8.GetBytes('fn add( a b:usize )->usize=a + b')
Assert-Bytes 'Formatter' $fmt $Utf8.GetBytes("fn add(a b:usize)->usize = a+b`n")

# The suite uses ASCII with escapes for arbitrary byte values, including NUL.
function Convert-SuiteBytes([string] $Field) {
    return ,[Text.Encoding]::Latin1.GetBytes([regex]::Unescape($Field))
}

$examples = "$Build/examples"
[void][IO.Directory]::CreateDirectory($examples)
$replicationError = "Slop runtime error: this computer can't start a copy of the test`n"
$unsupported = @{
    workers = @(2, "operation not supported on Windows`n")
    worker_filter = @(1, '')
    replicated_log_test = @(2, $replicationError)
    replicated_kv_test = @(2, $replicationError)
}
$names = @()
$passed = $closed = 0
foreach ($line in [IO.File]::ReadAllLines("$Root/examples/tests.tsv")) {
    if (!$line -or $line.StartsWith('#')) { continue }
    $fields = $line.Split("`t")
    $name = $fields[0]
    if ($name -cnotmatch '^[a-z][a-z0-9_]*$' -or $name -in $names -or $fields[1] -cne "examples/$name.slop") {
        throw "Invalid or duplicate example $name"
    }
    $names += $name
    $exe = "$examples/$name.exe"
    Build-SlopProgram $fields[1] $exe -NoVerify -Flags '-O0'
    $arguments = @($fields | Select-Object -Skip 6)
    $data = Convert-SuiteBytes $fields[2]
    if ($unsupported.ContainsKey($name)) {
        $status, $stderr = $unsupported[$name]
        $stdout = Invoke-SlopProgram $exe $arguments $data $status $stderr
        Assert-Bytes $name $stdout @()
        $closed++
    } else {
        $stdout = Invoke-SlopProgram $exe $arguments $data $fields[5] ([regex]::Unescape($fields[4]))
        Assert-Bytes $name $stdout (Convert-SuiteBytes $fields[3])
        $passed++
    }
}
if ($passed -ne 36 -or $closed -ne 4) { throw "Unexpected example totals ($passed passed, $closed unsupported)" }
$list = Invoke-SlopProgram "$Build/slop-test.exe" @('--suite', 'examples/tests.tsv', '--list')
Assert-Bytes 'Native test list' $list $Utf8.GetBytes(($names -join "`n") + "`n")
Write-Output 'All 40 examples built. 36 passed and 4 rejected unsupported process isolation.'

# Exercise more than one 256 KiB chunk and check publication order.
$chunk = "ERROR`n" + ('x' * (262144 - 7)) + "`n"
$log = Invoke-SlopProgram "$examples/log_offsets.exe" -Data $Utf8.GetBytes($chunk * 3)
Assert-Bytes 'Ordered chunks' $log $Utf8.GetBytes("0`n262144`n524288`nerrors 3`n")
Build-SlopProgram 'examples/contracts/supervised_count.slop' "$Build/supervised.exe" -NoVerify
Assert-Bytes 'Empty supervised input' (Invoke-SlopProgram "$Build/supervised.exe") $Utf8.GetBytes("0`n")
$failed = Invoke-SlopProgram "$Build/supervised.exe" -Data @(10) -Status 1 -Stderr "incomplete`n"
Assert-Bytes 'Supervised launch failure' $failed @()

# The 32-bit compiler is only for the one certificate whose native usize is 32.
# All certificates go through the same 64-bit verifier, without a solver.
$slopc32 = "$Build/slopc32.exe"
Build-WindowsC "$Build/stage3.c" $slopc32 -Target 'x86-windows-gnu'
$verifier = "$Build/slop-verify.exe"
$proofs = Get-ChildItem -LiteralPath $Root -Directory |
    Where-Object { $_.Name -ne 'build' -and !$_.Name.StartsWith('.') } |
    ForEach-Object { Get-ChildItem -LiteralPath $_.FullName -Recurse -File -Filter '*.proof' }
$sources = @{}
# The translator's certificates cover std/bounds.slop and std/offsets.slop.
foreach ($folder in @("$Root/std") + @($proofs.DirectoryName | Sort-Object -Unique)) {
    foreach ($source in Get-ChildItem -LiteralPath $folder -File -Filter '*.slop') {
        $hash = (Get-FileHash -LiteralPath $source.FullName -Algorithm SHA256).Hash
        $sources[$hash] = $source.FullName
    }
}
$counts = @{ 'native/64' = 0; 'native/32' = 0; 'wasm32-wasi/32' = 0 }
$questions = 0
foreach ($proof in $proofs) {
    $cert = [IO.File]::ReadAllText($proof.FullName) | ConvertFrom-Json -AsHashtable -Depth 1024
    $unit = $cert.unit
    $kind = "$($unit.target)/$($unit.usize_bits)"
    $file = $sources[$unit.modules[0]]
    if (!$counts.ContainsKey($kind) -or !$file) { throw "Unknown target or missing source for $proof" }
    $tool = if ($kind -eq 'native/32') { $slopc32 } else { $Slopc }
    $mode = if ($unit.library) { '--proof-library' } else { '--proof-unit' }
    $subject = $unit.entry -creplace '^[0-9]+_', ''
    $tree = Invoke-SlopProgram $tool @('--project', $Root, '--focus', $subject, '--json',
                                       '--file', $file, '--target', $unit.target, $mode)
    $reply = Invoke-SlopProgram $verifier @('--target', $unit.target, '--verify-unit', '-', $proof.FullName) $tree
    $n = $cert.questions.Count
    Assert-Bytes $proof.Name $reply $Utf8.GetBytes("$n accepted, 0 rejected`n")
    $questions += $n
    $counts[$kind]++
}
if ($counts['native/64'] -ne 26 -or $counts['wasm32-wasi/32'] -ne 25 -or
    $counts['native/32'] -ne 1 -or $questions -ne 2079) {
    throw "Unexpected proof totals ($($proofs.Count) proofs, $questions questions)"
}
Write-Output 'Win64 verified 52 proofs and 2079 questions. Win64 generated 51 units and Win32 generated 1.'

$work = Join-Path $Build "Windows Δ $([guid]::NewGuid())"
[void][IO.Directory]::CreateDirectory($work)
try {
    # Cache requests must leave both the translation and the filesystem alone.
    $cache = "$work/cache"
    $stats = '{"cache":"bypass","reason":"unavailable","reused":0,"checked":1,"stored":false}'
    $uncached = Invoke-SlopProgram $Slopc @('--root', '.', '--file', 'examples\hello.slop', '--no-verify',
                                           '--cache-dir', $cache, '--cache-stats') -Stderr "$stats`n"
    Assert-Bytes 'Cache bypass' $uncached ([IO.File]::ReadAllBytes("$examples/hello.exe.c"))
    if (Test-Path -LiteralPath $cache) { throw 'An unavailable cache created a directory' }

    $cert = "$work/証明.proof"
    [IO.File]::Copy("$Root/examples/contracts/increment.proof", $cert)
    Assert-Bytes 'Unicode path' (Invoke-SlopProgram $verifier @('--parse-cert', $cert)) $Utf8.GetBytes("valid`n")
    [IO.File]::WriteAllBytes($cert, @(255))
    $rejected = Invoke-SlopProgram $verifier @('--parse-cert', $cert) -Status 1 -Stderr "invalid utf-8 in json`n"
    Assert-Bytes 'Malformed certificate' $rejected @()

    $spin = "fn spin()->usize = spin()`nfn main()->usize = spin()`n"
    [IO.File]::WriteAllBytes("$work/spin.c", (Invoke-SlopProgram $Slopc -Data $Utf8.GetBytes($spin)))
    Build-WindowsC "$work/spin.c" "$work/spin.exe"
    $stopped = Invoke-SlopProgram "$work/spin.exe" -Status 2 -Stderr "Slop runtime error: recursion limit exceeded in spin`n"
    Assert-Bytes 'Stack guard' $stopped @()

    # A junction needs no symlink privilege. An inspection must reject it
    # even when the final component is a regular file.
    [void][IO.Directory]::CreateDirectory("$work/real")
    $path = "$work/real/π.bin"
    [IO.File]::WriteAllBytes($path, @(0, 26, 255, 13, 10))
    $bytes = Invoke-SlopProgram "$examples/inspect_file.exe" @('file', $path)
    Assert-Bytes 'Binary read' $bytes @(0, 26, 255, 13, 10)
    $dest = [IO.Path]::GetRelativePath($Root, "$work/copy.bin")
    $copy = Invoke-SlopProgram "$examples/copy_file.exe" @($path, $dest) -Status 1 `
        -Stderr "create ${dest}: operation not supported on Windows`n"
    Assert-Bytes 'Staging unavailable' $copy @()
    if (Test-Path -LiteralPath "$work/copy.bin") { throw 'Failed copy published a file' }
    $junction = New-Item -ItemType Junction -Path "$work/link" -Target "$work/real"
    try {
        $blocked = Invoke-SlopProgram "$examples/inspect_file.exe" @('file', "$work/link/π.bin") `
            -Status 1 -Stderr 'wrong kind ' -Prefix
        Assert-Bytes 'Refused junction' $blocked @()
    } finally {
        [IO.Directory]::Delete($junction.FullName)
    }

    # Replace the name after open_regular succeeds but before reading.
    $reader = @'
use std.inspect.{open_regular}
fn main()->usize = match open_regular(arg(0)) {
  Err(e) => 1,
  Ok(file) => {
    print_line("ready")
    flush_stdout()
    if stdin_chunk(1)!="!" { return 2 }
    print_bytes(input_chunk(file,16))
    input_close(file)
    0
  }
}
'@
    [IO.File]::WriteAllText("$work/read.slop", $reader)
    Build-SlopProgram "$work/read.slop" "$work/read.exe" -NoVerify
    [IO.File]::WriteAllText($path, 'original')
    $child = Start-SlopProgram "$work/read.exe" @($path)
    try {
        $ready = $child.StandardOutput.ReadLineAsync()
        if (!$ready.Wait(30000) -or $ready.Result -cne 'ready') { throw 'Failed to open the original file' }
        [IO.File]::Move($path, "$work/original")
        [IO.File]::WriteAllText($path, 'replacement')
        $child.StandardInput.Write('!')
        $child.StandardInput.Close()
        if (!$child.WaitForExit(30000) -or $child.ExitCode -or
            $child.StandardOutput.ReadToEnd() -cne 'original' -or $child.StandardError.ReadToEnd()) {
            throw 'Inspection failed to keep the opened file'
        }
    } finally {
        if (!$child.HasExited) { $child.Kill($true) }
        $child.Dispose()
    }
} finally {
    [IO.Directory]::Delete($work, $true)
}
Write-Output 'Windows path, certificate, stack and file identity checks passed.'
