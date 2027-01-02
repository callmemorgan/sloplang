#Requires -Version 7.4
# Bundle is a library from "slop wasm --certified". One of the folders in Libraries
# has to hold PCRE2, and one has to hold zlib.
param([string] $Zig = $env:ZIG, [string] $Bundle = 'build/bytes.wasm',
      [string[]] $Libraries = @('C:/msys64/ucrt64/bin', 'C:/msys64/mingw64/bin', "$env:ProgramFiles/Git/mingw64/bin"))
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

Build-SlopProgram 'tools/windows_runtime.slop' "$Build/windows_runtime.exe" -NoVerify
$Wine = Test-Path -LiteralPath 'HKCU:\Software\Wine'
$work = Join-Path $Build "Windows Δ $([guid]::NewGuid())"
[void][IO.Directory]::CreateDirectory($work)
try {
    # A private cache serves the same bytes as a fresh translation. A changed
    # source or a damaged record never does.
    function Assert-Cache([string] $Label, [string] $State, [byte[]] $Expected) {
        $code = Invoke-SlopProgram $Slopc @('--file', "$work/cached.slop", '--no-verify', '--cache-dir', "$work/cache", '--cache-stats') `
            -Stderr "{$State}`n"
        Assert-Bytes $Label $code $Expected
    }
    function Get-Fresh { Invoke-SlopProgram $Slopc @('--file', "$work/cached.slop", '--no-verify') }
    [IO.File]::WriteAllText("$work/cached.slop", "fn main()->Unit = print_line(`"one`")`n")
    $one = Get-Fresh
    Assert-Cache 'Empty cache' '"cache":"miss","reason":"empty","reused":0,"checked":1,"stored":true' $one
    Assert-Cache 'Cache hit' '"cache":"hit","reason":"identical","reused":1,"checked":0,"stored":false' $one
    [IO.File]::WriteAllText("$work/cached.slop", "fn main()->Unit = print_line(`"two`")`n")
    $two = Get-Fresh
    if ([Linq.Enumerable]::SequenceEqual[byte]($one, $two)) { throw 'The cache test needs two different programs' }
    Assert-Cache 'Changed source' '"cache":"miss","reason":"bodies","reused":0,"checked":1,"stored":true' $two
    $records = @(Get-ChildItem -LiteralPath "$work/cache" -Force)
    if ($records.Count -ne 1) { throw "Expected one cache record, found $($records.Name)" }
    $data = [IO.File]::ReadAllBytes($records[0].FullName)
    $data[$data.Length - 9] = $data[$data.Length - 9] -bxor 1
    [IO.File]::WriteAllBytes($records[0].FullName, $data)
    Assert-Cache 'Damaged record' '"cache":"miss","reason":"corrupt","reused":0,"checked":1,"stored":true' $two
    Assert-Cache 'Replaced record' '"cache":"hit","reason":"identical","reused":1,"checked":0,"stored":false' $two
    # Another process may hold the record while a build replaces it. Each build
    # still has to give the right answer, and a reader never sees a mixture.
    $record = $records[0].FullName
    function Set-Cached([string] $Word) {
        [IO.File]::WriteAllText("$work/cached.slop", "fn main()->Unit = print_line(`"$Word`")`n")
        Get-Fresh
    }
    $edited = '"cache":"miss","reason":"bodies","reused":0,"checked":1,"stored":'
    $same = '"cache":"hit","reason":"identical","reused":1,"checked":0,"stored":false'
    $old = [IO.File]::ReadAllBytes($record)
    $three = Set-Cached 'three'
    $reader = [IO.File]::Open($record, 'Open', 'Read', 'ReadWrite, Delete')
    try {
        $seen = [byte[]]::new($old.Length)
        $reader.ReadExactly($seen, 0, 100)
        if ($Wine) {
            Write-Output 'Skipped replacing an open record, which Wine cannot do.'
            Assert-Cache 'Open record under Wine' "${edited}false" $three
        } else {
            Assert-Cache 'Replacement under a reader' "${edited}true" $three
            Assert-Cache 'New record beside an open reader' $same $three
        }
        $reader.ReadExactly($seen, 100, $old.Length - 100)
        Assert-Bytes 'Record of the open reader' $seen $old
    } finally { $reader.Dispose() }
    # A backup tool can forbid changes. Whether or not Windows then lets a build
    # replace the record, the name leads to the whole old one or the whole new one.
    $old = [IO.File]::ReadAllBytes($record)
    $four = Set-Cached 'four'
    $reader = [IO.File]::Open($record, 'Open', 'Read', 'Read')
    try {
        $code = Invoke-SlopProgram $Slopc @('--file', "$work/cached.slop", '--no-verify', '--cache-dir', "$work/cache", '--cache-stats') `
            -Stderr "{$edited" -Prefix
        Assert-Bytes 'Record that a reader protects' $code $four
    } finally { $reader.Dispose() }
    $kept = [Linq.Enumerable]::SequenceEqual[byte]([IO.File]::ReadAllBytes($record), $old)
    Assert-Cache 'Record after the reader' $(if ($kept) { "${edited}true" } else { $same }) $four
    # Several compilers race to replace one record. One that arrives while another
    # still has the new record open reports a bypass.
    $five = Set-Cached 'five'
    $racers = foreach ($i in 1..8) {
        $child = Start-SlopProgram $Slopc @('--file', "$work/cached.slop", '--no-verify', '--cache-dir', "$work/cache", '--cache-stats')
        $output = [IO.MemoryStream]::new()
        @{ Child = $child; Output = $output; Read = $child.StandardOutput.BaseStream.CopyToAsync($output); Stats = $child.StandardError.ReadToEndAsync() }
    }
    try {
        $stored = 0
        foreach ($racer in $racers) {
            if (!$racer.Child.WaitForExit(120000)) { throw 'Timed out waiting for a compiler with a shared cache' }
            $racer.Read.Wait()
            $stats = $racer.Stats.GetAwaiter().GetResult()
            if ($racer.Child.ExitCode -or $stats -cnotmatch '^\{"cache":"(hit|miss|bypass)",[^\n]*\}\n$') { throw "A shared cache gave $($racer.Child.ExitCode) and $stats" }
            Assert-Bytes 'Shared cache' $racer.Output.ToArray() $five
            if ($stats.Contains('"stored":true')) { $stored++ }
        }
    } finally {
        foreach ($racer in $racers) {
            if (!$racer.Child.HasExited) { $racer.Child.Kill($true) }
            $racer.Child.Dispose()
        }
    }
    if (!$stored) { throw 'None of the compilers stored its record' }
    Assert-Cache 'Record after the race' $same $five
    $records = @(Get-ChildItem -LiteralPath "$work/cache" -Force)
    if ($records.Count -ne 1) { throw "Expected one cache record after the race, found $($records.Name)" }
    Write-Output 'The cache kept working with open readers and 8 compilers at once.'
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User
    foreach ($path in "$work/cache", $records[0].FullName) {
        $access = (Get-Acl -LiteralPath $path).GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
        # The system itself always keeps access.
        $others = @($access | Where-Object { $_.IdentityReference.Value -notin $me.Value, 'S-1-5-18' })
        if (!$access.Count -or $others.Count) { throw "Others can use ${path}: $($others.IdentityReference)" }
    }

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
    Assert-Bytes 'Copy' (Invoke-SlopProgram "$examples/copy_file.exe" @($path, $dest)) @()
    Assert-Bytes 'Copied bytes' ([IO.File]::ReadAllBytes("$work/copy.bin")) $bytes
    $again = Invoke-SlopProgram "$examples/copy_file.exe" @($path, $dest) -Status 1 -Stderr "create ${dest}: File exists`n"
    Assert-Bytes 'Refused copy' $again @()
    $staged = @(Get-ChildItem -LiteralPath $work -Force -Filter '.slop*')
    if ($staged) { throw "A copy left $($staged.Name)" }

    # A tree with ignore rules at two levels, and a junction out of it.
    foreach ($name in 'tree/src/lib', 'tree/src/out', 'tree/a/b', 'tree/.git', 'outside') {
        [void][IO.Directory]::CreateDirectory("$work/$name")
    }
    foreach ($name in 'src/main.txt', 'src/lib/π.txt', 'src/lib/x.log', 'src/lib/keep.log', 'src/out/o.txt', 'a/secret', 'a/b/secret.txt', 'a/b/c.txt') {
        [IO.File]::WriteAllText("$work/tree/$name", "hello $name`nfoo 42`n")
    }
    [IO.File]::WriteAllText("$work/outside/far.txt", "hello far`n")
    [IO.File]::WriteAllText("$work/tree/.gitignore", "*.log`n!keep.log`n/src/out/`n")
    [IO.File]::WriteAllText("$work/tree/a/.gitignore", "secret*`n")
    function Assert-App([string] $App, [string[]] $Arguments, [string] $Expected, [int] $Status = 0, [string] $Stderr = '', [byte[]] $Data = @()) {
        $reply = Invoke-SlopProgram "$Build/$App.exe" $Arguments $Data $Status $Stderr -Directory "$work/tree"
        Assert-Bytes "$App $Arguments" $reply $Utf8.GetBytes($Expected)
    }
    $seen = "a/b/c.txt`nsrc/lib/keep.log`nsrc/lib/π.txt`nsrc/main.txt`n"
    Assert-App sgrep @('--files', '--sort', 'path') $seen
    Assert-App sfd @('-t', 'f', '-j1', 'keep', 'src\lib\') "src/lib/keep.log`n"
    Assert-App sfd @('π') "src/lib/π.txt`n"
    Assert-App sdu @('-b', 'src\lib') "$(3 * 7 + [Text.Encoding]::UTF8.GetByteCount('hello src/lib/π.txthello src/lib/x.loghello src/lib/keep.log') + 3)`tsrc/lib`n"
    if ($Wine) { Write-Output 'Skipped junctions, which Wine cannot create.' }
    else {
        $junctions = @("$work/link", "$work/real"), @("$work/tree/src/link", "$work/outside"), @("$work/tree/src/up", "$work/tree") |
            ForEach-Object { New-Item -ItemType Junction -Path $_[0] -Target $_[1] }
        try {
            $blocked = Invoke-SlopProgram "$examples/inspect_file.exe" @('file', "$work/link/π.bin") `
                -Status 1 -Stderr 'wrong kind ' -Prefix
            Assert-Bytes 'Refused junction' $blocked @()
            # A walk reports the junctions and stays inside the tree.
            Assert-App sgrep @('--files', '--sort', 'path') $seen
            Assert-App sgrep @('-c', 'far', '.') '' -Status 1
            Assert-App sfd @('-t', 'l', 'link') "src/link`n"
            Assert-App sfd @('far') ''
            # A search that follows links leaves through one and detects the other as a loop.
            Assert-App sfd @('-L', 'far') "src/link/far.txt`n"
            $blocked = Invoke-SlopProgram "$examples/copy_file.exe" @($path, "$work/link/new.bin") -Status 1 -Stderr 'create ' -Prefix
            Assert-Bytes 'Copy through a junction' $blocked @()
            if (Test-Path -LiteralPath "$work/real/new.bin") { throw 'A copy went through a junction' }
        } finally {
            foreach ($junction in $junctions) { [IO.Directory]::Delete($junction.FullName) }
        }
        Write-Output 'Junctions were reported and not followed.'
    }

    # Patterns, captures and refusals without any library.
    Assert-App sgrep @('-o', '(foo|bar) [[:digit:]]{2}$', '-r', '$1', 'src/main.txt') "foo`n"
    Assert-App sgrep @('-l', '--sort', 'path', '-g', '*.txt', 'hello (src|a)/(main|b/c)[.]txt$', 'a', 'src/main.txt') "a/b/c.txt`nsrc/main.txt`n"
    Assert-App sgrep @('-i', 'HELLO SRC.MAIN', 'src\main.txt') "hello src/main.txt`n"
    Assert-App sgrep @('a(b', 'src') '' -Status 2 -Stderr "sgrep: Unmatched ( or \(`n"
    Assert-App sgrep @('a{2,1}', 'src') '' -Status 2 -Stderr "sgrep: Invalid content of \{\}`n"
    Assert-App sgrep @('[z-a]', 'src') '' -Status 2 -Stderr "sgrep: Invalid range end`n"
    Assert-App sawk @('match($0,/o+/){print NR,RSTART,RLENGTH}', 'src/main.txt') "1 5 1`n2 2 2`n"
    Assert-App sjq @('-r', '.a[1:]|map(.+1)|tostring') "[3,4]`n" -Data $Utf8.GetBytes('{"a":[1,2,3]}')
    Assert-App scsv @('select', 'n') "n`n3`n" -Data $Utf8.GetBytes("name,n`n`"a,b`",3`n")
    Assert-App sdiff @('-q', 'src/main.txt', 'src\lib\π.txt') "Files src/main.txt and src/lib/π.txt differ`n" -Status 1

    # Commands, pools and files. The program runs itself as the child, through
    # a name that no other process has.
    $name = "slop-$([guid]::NewGuid())"
    $self = "$work/$name.exe"
    [IO.File]::Copy("$Build/windows_runtime.exe", $self)
    [void][IO.Directory]::CreateDirectory("$work/run")
    Assert-Bytes 'Commands' (Invoke-SlopProgram $self @('commands', "$work/run")) $Utf8.GetBytes("ok`n")
    Assert-Bytes 'Pools' (Invoke-SlopProgram $self @('pool') $Utf8.GetBytes('hello')) $Utf8.GetBytes("ok`n")
    Assert-Bytes 'Files' (Invoke-SlopProgram $self @('files', "$work/run")) $Utf8.GetBytes("ok`n")
    function Assert-NoneLeft([string] $When) {
        for ($i = 0; $i -lt 100; $i++) {
            $left = @(Get-Process -Name $name -ErrorAction Ignore)
            if (!$left) { return }
            Start-Sleep -Milliseconds 50
        }
        throw "$($left.Count) processes outlived their parent after $When"
    }
    Assert-NoneLeft 'timeouts and cancellation'
    Assert-Bytes 'Open pool' (Invoke-SlopProgram $self @('abandon')) $Utf8.GetBytes("abandoned`n")
    Assert-NoneLeft 'a normal exit'
    $child = Start-SlopProgram $self @('abandon', 'stay')
    try {
        $ready = $child.StandardOutput.ReadLineAsync()
        if (!$ready.Wait(30000) -or $ready.Result -cne 'abandoned') { throw 'Failed to start a job' }
        if (@(Get-Process -Name $name).Count -ne 3) { throw 'Expected a parent, a child and a grandchild' }
        $child.Kill()
        Assert-NoneLeft 'a forced exit'
    } finally {
        if (!$child.HasExited) { $child.Kill($true) }
        $child.Dispose()
    }

    # A command may exit and leave a process behind that holds its pipes. Both
    # kinds of launch return at once. A capture stops what is left, and a pool
    # lets it run, as on other systems.
    # The empty argument is the title that start expects before a quoted name.
    $leave = @("$env:SystemRoot\System32\cmd.exe", '/c', 'start', '', '/b', $self, 'hang')
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $reply = $Utf8.GetString((Invoke-SlopProgram "$Build/windows_runtime.exe" (@('capture') + $leave)))
    if (!$reply.StartsWith('exit ')) { throw "Capture gave $reply" }
    Assert-NoneLeft 'a capture'
    [void](Invoke-SlopProgram "$Build/sparallel.exe" ($leave + @(':::', '1')))
    if ($clock.Elapsed.TotalSeconds -gt 60) { throw 'A process left behind held up its parent' }
    $left = @(Get-Process -Name $name -ErrorAction Ignore)
    $left | Stop-Process -Force
    if ($left.Count -ne 1) { throw "Expected one process to outlive its job, found $($left.Count)" }

    # Codes above 255 never look like success, and no batch file runs.
    [IO.File]::WriteAllText("$work/run.bat", "@echo batch`n")
    [IO.File]::WriteAllText("$work/text.exe", 'text')
    $launch = 'cannot launch command: '
    foreach ($row in @(@("$env:SystemRoot\System32\cmd.exe", '/c', 'exit', ':::', '256'), 'status 255'), @(@("$env:SystemRoot\System32\cmd", '/c', 'exit', ':::', '7'), 'status 7'),
                     @(@("$work/run.bat", ':::', '1'), "${launch}operation not supported on Windows"), @(@("$work/run.BAT.", ':::', '1'), "${launch}Invalid argument"),
                     @(@("$work/text.exe", ':::', '1'), $launch)) {
        $child = Start-SlopProgram "$Build/sparallel.exe" $row[0]
        $out = $child.StandardOutput.ReadToEndAsync()
        $message = $child.StandardError.ReadToEnd()
        $child.WaitForExit()
        if (!$child.ExitCode -or $out.Result -or !$message.Contains($row[1])) { throw "$($row[0]) gave $($child.ExitCode), $($out.Result) and $message" }
        $child.Dispose()
    }
    # PATH lookup skips the working directory and adds .exe.
    [void][IO.Directory]::CreateDirectory("$work/bin dir")
    [IO.File]::Copy($self, "$work/bin dir/slop-tool.exe")
    [IO.File]::WriteAllText("$work/run/slop-tool.exe", 'not a program')
    $paths = @{ PATH = "$work\none;`"$work\bin dir`";$env:SystemRoot" }
    $reply = Invoke-SlopProgram "$Build/sparallel.exe" @('-k', 'slop-tool', 'argv', '{}', 'c d', ':::', 'a "b"', '\') `
        -Directory "$work/run" -Environment $paths
    Assert-Bytes 'Command lookup' $reply $Utf8.GetBytes("a `"b`"`0c d`0\`0c d`0")
    Assert-Bytes 'Missing command' (Invoke-SlopProgram "$Build/sparallel.exe" @('slop-none', ':::', '1') -Directory "$work/run" `
        -Environment $paths -Status 1 -Stderr "sparallel: job 1 ${launch}No such file or directory`n") @()

    # Only the folder of the program and System32 may supply a library.
    [IO.File]::WriteAllText("$work/planted.c", @'
#include <windows.h>
BOOL WINAPI DllMain(HINSTANCE self, DWORD why, LPVOID unused) {
    wchar_t path[32768];
    (void)self; (void)unused;
    if (why == DLL_PROCESS_ATTACH && GetEnvironmentVariableW(L"SLOP_PLANTED", path, 32768))
        CloseHandle(CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL));
    return TRUE;
}
'@)
    foreach ($name in 'app', 'planted') { [void][IO.Directory]::CreateDirectory("$work/$name") }
    & $Zig cc -target x86_64-windows-gnu -shared -O1 "$work/planted.c" -o "$work/planted.dll"
    if ($LASTEXITCODE) { throw 'Failed to build the planted library' }
    [IO.File]::Copy("$Build/sgrep.exe", "$work/app/sgrep.exe")
    [IO.File]::WriteAllText("$work/planted/text", "ab`n")
    $codecs = 'pcre2-8.dll', 'libpcre2-8.dll', 'libpcre2-8-0.dll', 'zlib1.dll', 'z.dll', 'libzstd.dll', 'zstd.dll'
    foreach ($name in $codecs) { [IO.File]::Copy("$work/planted.dll", "$work/planted/$name") }
    [IO.File]::WriteAllBytes("$work/planted/text.gz", @(31, 139, 8, 0, 0, 0, 0, 0, 0, 3, 75, 76, 226, 2, 0, 62, 152, 74, 1, 3, 0, 0, 0))
    $planted = @{ PATH = "$work\planted"; SLOP_PLANTED = "$work\loaded" }
    $perl = @('-P', 'a(?=b)', 'text')
    $none = Invoke-SlopProgram "$work/app/sgrep.exe" $perl -Status 2 -Stderr "sgrep: PCRE2 unavailable`n" -Directory "$work/planted" -Environment $planted
    Assert-Bytes 'Without PCRE2' $none @()
    # Wine has a zlib of its own in System32.
    $status, $stderr = if (Test-Path -LiteralPath "$env:SystemRoot/System32/zlib1.dll") { 0, '' } else { 2, 'Slop runtime error: gzip decoder unavailable' }
    [void](Invoke-SlopProgram "$work/app/sgrep.exe" @('-z', 'ab', 'text.gz') -Status $status -Stderr $stderr -Prefix `
        -Directory "$work/planted" -Environment $planted)
    if (Test-Path -LiteralPath "$work/loaded") { throw 'A search loaded a library from the working directory or PATH' }
    # The same file does load from the folder of the program, so the check above can fail.
    [IO.File]::Copy("$work/planted.dll", "$work/app/libpcre2-8-0.dll")
    $none = Invoke-SlopProgram "$work/app/sgrep.exe" $perl -Status 2 -Stderr 'sgrep: ' -Prefix -Directory "$work/planted" -Environment $planted
    if (!(Test-Path -LiteralPath "$work/loaded")) { throw 'The planted library never loads' }
    [IO.File]::Delete("$work/app/libpcre2-8-0.dll")
    foreach ($names in @('pcre2-8.dll', 'libpcre2-8.dll', 'libpcre2-8-0.dll'), @('zlib1.dll', 'z.dll')) {
        $files = foreach ($folder in $Libraries) { foreach ($name in $names) { "$folder/$name" } }
        $file = $files | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        if (!$file) { throw "Found none of these: $($files -join ', ')" }
        [IO.File]::Copy($file, "$work/app/$([IO.Path]::GetFileName($file))")
    }
    $found = Invoke-SlopProgram "$work/app/sgrep.exe" $perl -Directory "$work/planted"
    Assert-Bytes 'PCRE2' $found $Utf8.GetBytes("ab`n")
    $found = Invoke-SlopProgram "$work/app/sgrep.exe" @('-z', 'ab', 'text.gz') -Directory "$work/planted"
    Assert-Bytes 'zlib' $found $Utf8.GetBytes("ab`n")
    Write-Output 'All 8 apps, processes, patterns and library lookups passed.'

    # Check a library with its proof. There is no Python, Z3 or Zig on PATH.
    $wasm = [IO.File]::ReadAllBytes([IO.Path]::Combine($Root, $Bundle))
    $n = 0
    function Invoke-Bundle([byte[]] $Data, [int] $Status, [string] $Stderr) {
        $script:n++
        [IO.File]::WriteAllBytes("$work/library.wasm", $Data)
        [void][IO.Directory]::CreateDirectory("$work/bundle $n")
        Invoke-SlopProgram $verifier @('--verify-bundle', "$work/library.wasm", '--work-dir', "$work\bundle $n", '--project', $Root, '--slopc', $Slopc) `
            -Status $Status -Stderr $Stderr -Prefix -Environment @{ PATH = '' }
    }
    $report = $Utf8.GetString((Invoke-Bundle $wasm 0 ''))
    if (!$report.Contains('locate')) { throw "Unexpected report: $report" }
    $text = [Text.Encoding]::Latin1.GetString($wasm)
    $evidence = $text.IndexOf('slop.evidence', [StringComparison]::Ordinal)
    $lemma = $text.IndexOf('lower_bound', $evidence, [StringComparison]::Ordinal)
    if ($evidence -lt 100 -or $lemma -lt 0) { throw 'Unexpected library layout' }
    # A changed instruction needs Python to explain it, and is never accepted.
    foreach ($row in @(($evidence - 40), 2, "unsupported_native_verify`n"), @($lemma, 1, '')) {
        $bad = [byte[]] $wasm.Clone()
        $bad[$row[0]] = $bad[$row[0]] -bxor 1
        Assert-Bytes 'Changed library' (Invoke-Bundle $bad $row[1] $row[2]) @()
    }
    Write-Output 'The certified library passed, and two changed copies were refused.'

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
& "$PSScriptRoot/test_windows_cli.ps1" -Zig $Zig -Bundle $Bundle
