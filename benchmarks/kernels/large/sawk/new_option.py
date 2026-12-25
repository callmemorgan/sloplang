"""Add --ignore-case, which reaches every pattern and string comparison."""

TASK = r"""
Add an option `--ignore-case`. Like the others, it can stand anywhere before the program, also together with `--posix`. As with `IGNORECASE=1` in gawk, it has three effects. Only the case of the letters A to Z is ignored.

- Every regular expression ignores case, whether it is written between slashes or comes from a string. This includes field separators of more than one character, for records and for `split`. A separator string of one character still matches only itself.
- When `==`, `!=`, `<`, `<=`, `>` or `>=` compares two values as strings, all letters count as lowercase. The choice between comparing strings and comparing numbers stays the same.
- `index` ignores case.

Everything else still depends on case, such as array subscripts and `in`. `&` in a replacement still stands for the match as it was written. Without the option, nothing changes.

Add `[--ignore-case]` to the usage line, right after `[--posix]`. In the output of `--help`, add this line below the one for `--posix`:

`  --ignore-case  Ignore the case of letters in regular expressions and string comparisons.`
"""

SOLUTION = r'''
=== apps/sawk.slop
<<<<<<<
fn usage()->Bytes = "usage: sawk [--posix] [-safe] [-F fs] [-v name=value] [-f script | program] [file ...]"
=======
fn usage()->Bytes = "usage: sawk [--posix] [--ignore-case] [-safe] [-F fs] [-v name=value] [-f script | program] [file ...]"
>>>>>>>
<<<<<<<
 let mut posix=false
=======
 let mut posix=false
 let mut fold=false
>>>>>>>
<<<<<<<
   print_line("  --posix        Treat -F t literally and collapse paired backslashes in sub and gsub.")
=======
   print_line("  --posix        Treat -F t literally and collapse paired backslashes in sub and gsub.")
   print_line("  --ignore-case  Ignore the case of letters in regular expressions and string comparisons.")
>>>>>>>
<<<<<<<
   posix=true
   i=i+1
=======
   posix=true
   i=i+1
  } else if opt=="--ignore-case" then {
   fold=true
   i=i+1
>>>>>>>
<<<<<<<
 let p=Reader(program,vars.state,vars.pool,vars.bindings,posix)
=======
 let p=Reader(program,vars.state,vars.pool,vars.bindings,posix,fold)
>>>>>>>
=== apps/awk/reader.slop
<<<<<<<
pub type Reader = {src:Bytes,state:Words,pool:WordMap,bindings:WordMap,posix:Bool}

pub fn reader(src:Bytes)->Reader = Reader(src,words(7),word_map(),word_map(),false)
=======
pub type Reader = {src:Bytes,state:Words,pool:WordMap,bindings:WordMap,posix:Bool,fold:Bool}

pub fn reader(src:Bytes)->Reader = Reader(src,words(7),word_map(),word_map(),false,false)
>>>>>>>
=== apps/awk/plan.slop
<<<<<<<
use apps.awk.pattern.{analyze}
=======
use apps.awk.pattern.{Literal,analyze}
>>>>>>>
<<<<<<<
  let literal=analyze(text)
=======
  // A literal search is exact. Only the regex engine can ignore case.
  let literal=if p.fold then Literal(0,"") else analyze(text)
>>>>>>>
=== apps/awk/fields.slop
<<<<<<<
pub fn separator(s:Bytes)->Separator =
 Separator(s==" ",s.len==1,if s.len==1 then s[0] else narrow(0),
  s.len>1,regex_compile(if s.len>1 then s else "",false))
=======
pub fn separator(s:Bytes,fold:Bool)->Separator =
 Separator(s==" ",s.len==1,if s.len==1 then s[0] else narrow(0),
  s.len>1,regex_compile(if s.len>1 then s else "",fold))
>>>>>>>
=== apps/awk/values.slop
<<<<<<<
pub fn byte_code(x:f64)->usize !{} = {
=======
// Lower the ASCII letters of a string that --ignore-case compares or searches.
pub fn folded(s:Bytes)->Bytes !{alloc,state} = {
 let mut result=byte_vec()
 for i in 0..s.len {
  let c=s[i]
  vec_push(mut result,if c>=65 && c<=90 then narrow(widen(c)+32) else c)
 }
 vec_bytes(result)
}

pub fn byte_code(x:f64)->usize !{} = {
>>>>>>>
=== apps/awk/state.slop
<<<<<<<
use apps.awk.values.{read_number,numeric_text,compare_num,scalar_text,append_number}
=======
use apps.awk.values.{read_number,numeric_text,compare_num,scalar_text,append_number,folded}
>>>>>>>
<<<<<<<
pub fn compare(s:State,a b:Value)->usize =
 if numeric_value(a) && numeric_value(b) then compare_num(as_num(a),as_num(b))
 else compare_bytes(as_text(s,a),as_text(s,b))
=======
pub fn compare_text(s:State,a b:Bytes)->usize =
 if s.g.p.fold then compare_bytes(folded(a),folded(b)) else compare_bytes(a,b)

pub fn compare(s:State,a b:Value)->usize =
 if numeric_value(a) && numeric_value(b) then compare_num(as_num(a),as_num(b))
 else compare_text(s,as_text(s,a),as_text(s,b))
>>>>>>>
<<<<<<<
pub fn current_fs(s:State)->Separator = separator(as_text(s,load(s,s.options.fs)))
=======
pub fn current_fs(s:State)->Separator = separator(as_text(s,load(s,s.options.fs)),s.g.p.fold)
>>>>>>>
<<<<<<<
  materialize(s,row.line,separator(text_get(s.values,0)))
=======
  materialize(s,row.line,separator(text_get(s.values,0),s.g.p.fold))
>>>>>>>
=== apps/awk/eval.slop
<<<<<<<
use apps.awk.values.{byte_code,compare_num}
=======
use apps.awk.values.{byte_code,compare_num,folded}
>>>>>>>
<<<<<<<
 match pattern(regex_text(f,id),false) {
=======
 match pattern(regex_text(f,id),f.s.g.p.fold) {
>>>>>>>
<<<<<<<
  match pattern(regex_text(f,arg),false) {
=======
  match pattern(regex_text(f,arg),s.g.p.fold) {
>>>>>>>
<<<<<<<
  fs=Separator(false,false,0,true,regex_compile(symbol(s.g,arg3.a),false))
=======
  fs=Separator(false,false,0,true,regex_compile(symbol(s.g,arg3.a),s.g.p.fold))
>>>>>>>
<<<<<<<
  fs=separator(sep)
=======
  fs=separator(sep,s.g.p.fold)
>>>>>>>
<<<<<<<
 else match pattern(source_pattern,false) {
=======
 else match pattern(source_pattern,f.s.g.p.fold) {
>>>>>>>
<<<<<<<
   let pos=find_bytes(text,0,needle)
=======
   let pos=if f.s.g.p.fold then find_bytes(folded(text),0,folded(needle)) else find_bytes(text,0,needle)
>>>>>>>
<<<<<<<
 if x.op=="==" || x.op=="!=" {
=======
 if (x.op=="==" || x.op=="!=") && !g.p.fold {
>>>>>>>
=== apps/awk/fast.slop
<<<<<<<
fn regex(index:usize,pattern:Bytes,invert:Bool)->Filter = {
 let re=regex_compile(pattern,false)
=======
fn regex(index:usize,pattern:Bytes,invert fold:Bool)->Filter = {
 let re=regex_compile(pattern,fold)
 if fold { return Filter("regex",index,"",pattern,0,0,re,invert,word_map()) }
>>>>>>>
<<<<<<<
 if x.op=="regex" { return regex(0,symbol(g,x.a),invert) }
=======
 if x.op=="regex" { return regex(0,symbol(g,x.a),invert,g.p.fold) }
>>>>>>>
<<<<<<<
  return regex(n,symbol(g,rhs.a),invert!=(x.op=="!~"))
=======
  return regex(n,symbol(g,rhs.a),invert!=(x.op=="!~"),g.p.fold)
>>>>>>>
<<<<<<<
 if n!=usize_max() && rhs.op=="string" && (x.op=="==" || x.op=="!=") {
=======
 if n!=usize_max() && rhs.op=="string" && (x.op=="==" || x.op=="!=") && !g.p.fold {
>>>>>>>
=== apps/awk/batch.slop
<<<<<<<
use apps.awk.state.{State,Frame,Row,Value,source,string,append_value,load,store,slot,member,numeric,number,as_num,as_text,compare,current_fs,refresh_fs,changed_fs,ofs,ors,reset_fields,sync}
=======
use apps.awk.state.{State,Frame,Row,Value,source,string,append_value,load,store,slot,member,numeric,number,as_num,as_text,compare,compare_text,current_fs,refresh_fs,changed_fs,ofs,ors,reset_fields,sync}
>>>>>>>
<<<<<<<
     if op==3 || (op==4 && !numeric_text(x)) then { order=compare_bytes(x,symbol(s.g,c)) }
=======
     if op==3 || (op==4 && !numeric_text(x)) then { order=compare_text(s,x,symbol(s.g,c)) }
>>>>>>>
'''

LOG = b"Error one\nerror two\nWARN three\nother\n"
ON = "--ignore-case"

# The expected answers agree with gawk 5.4 and IGNORECASE=1 in the C locale, apart from --posix, which turns IGNORECASE off there.
CASES = {
    "a pattern": ((ON, "/error/"), LOG, b"Error one\nerror two\n", 0),
    "a comparison": ((ON, '$1 == "ERROR"'), LOG, b"Error one\nerror two\n", 0),
    "patterns and comparisons that fail": ((ON, '!/ERROR/ { print $1 } $1 != "warn" { print NR }'), LOG, b"1\n2\nWARN\nother\n4\n", 0),
    "a choice of whole words": ((ON, "$1 ~ /^(ERROR|warn)$/ { print NR, $1 }"), LOG, b"1 Error\n2 error\n3 WARN\n", 0),
    "a pattern from a string": ((ON, 'BEGIN { re="^ERR" } $0 ~ re { print $2 } $1 !~ "R$" { print NR }'), LOG, b"one\ntwo\n3\n", 0),
    "match": ((ON, '{ print match($0,/ONE|TWO/), RLENGTH, match($0,"T[H]") }'), LOG, b"7 3 0\n7 3 0\n0 -1 6\n0 -1 2\n", 0),
    "sub and gsub keep the text": ((ON, '{ sub(/ERROR/,"[&]"); n=gsub("O","<&>"); print n, $0 }'), LOG,
                                   b"2 [Err<o>r] <o>ne\n2 [err<o>r] tw<o>\n0 WARN three\n1 <o>ther\n", 0),
    "gsub on a variable": ((ON, '{ x=$1; gsub(/R/,"-",x); print x, $2 }'), LOG, b"E--o- one\ne--o- two\nWA-N three\nothe- \n", 0),
    "split": ((ON, '{ print split($0,a,/R/), split($0,b,"RR"), split($0,c,"R"), a[1] b[1] c[1] }'), LOG,
              b"4 2 1 EEError one\n4 2 1 eeerror two\n3 1 2 WAWARN threeWA\n2 1 1 otheotherother\n", 0),
    "a long separator": (("-F", "OR", ON, "{ print NF, $1 }"), LOG, b"2 Err\n2 err\n1 WARN three\n1 other\n", 0),
    "a separator of one letter": (("-F", "R", ON, "{ print NF, $1 }"), LOG, b"1 Error one\n1 error two\n2 WA\n1 other\n", 0),
    "a separator set by the program": ((ON, 'BEGIN { FS="R." } { print NF, $NF; $1=$1; print }'), LOG,
                                       b"3 one\nE o one\n3 two\ne o two\n3 e\nWA  th e\n1 other\nother\n", 0),
    "an old separator in END": ((ON, "-F", "OR", "{ n++ } END { print $1, NF, n }", "-", "FS=:"), LOG + b"x:yoRz\n", b"x:y 2 5\n", 0),
    "order": ((ON, 'BEGIN { print ("a"<"B"), ("B"<"a"), ("b">="B"), ("A_"<"ab"), ("a_"<"AB"), ("Z">"_") }'), b"", b"1 0 1 1 1 1\n", 0),
    "order of fields": ((ON, "$1 < $2"), b"a B\nb A\nA_ ab\nx X\n10 9\n10 9x\n", b"a B\nA_ ab\n10 9x\n", 0),
    "order against a constant": ((ON, '$1 <= "M" { n++; print $1 } END { print n }'), b"a B\nb A\nz ab\nN X\nm X\nM X\n10 9\n", b"a\nb\nm\nM\n10\n5\n", 0),
    "a value from the command line": ((ON, "-v", "w=ERROR", "$1 == w { c++ } END { print c }"), LOG, b"2\n", 0),
    "both branches": ((ON, '{ if ($1 == "error") { n++; print $2 } else m++ } END { print n, m }'), LOG, b"one\ntwo\n2 2\n", 0),
    "a value from an array": ((ON, 'BEGIN { k[1]="ERROR" } $1 == k[1] { print $2 }'), LOG, b"one\ntwo\n", 0),
    "subscripts keep their case": ((ON, '$1 <= "ERROR" { c[$1]++ } END { print c["Error"], c["error"], ("ERROR" in c), length(c) }'), LOG, b"1 1 0 2\n", 0),
    "index": ((ON, '{ print index($0,"R"), index($0,"NE"), index($0,"") }'), LOG, b"2 8 1\n2 0 1\n3 0 1\n5 0 1\n", 0),
    "numbers and strings": ((ON, '$1 == "1E2" { print NR } $1 == 100 { print "n" NR }'), b"1e2\n100\n1E2\n", b"1\nn1\nn2\n3\nn3\n", 0),
    "a changed field": ((ON, '$1 == "ERROR" { $1=toupper($1); print }'), LOG, b"ERROR one\nERROR two\n", 0),
    "with getline": ((ON, '$1 == "ERROR" { getline; print } /WARN/ { print index($2,"HR") }'), b"Error one\nerror two\nwarn three\n", b"error two\n2\n", 0),
    "a range and two conditions": ((ON, '/ERROR/,/warn/ { print NR } $1 == "OTHER" || $2 == "ONE" { print $1 }'), LOG, b"1\nError\n2\n3\nother\n", 0),
    "conditions inside expressions": (
        (ON, 'function f(s) { return s "x" == "ERRORX" } { print f($1), ($1 == "WARN" ? "y" : "n"), $1 ~ "[A-E]R" }'), LOG,
        b"1 n 1\n1 n 1\n0 y 1\n0 n 1\n", 0),
    "only A to Z": ((ON, '$0 == "É" { print NR } /É$/ { print "r" NR } $0 == "xÉ" { print; print ("@"=="`"), ("["=="{") }'), "é\nÉ\nXÉ\n".encode(),
                    "2\nr2\nr3\nXÉ\n0 0\n".encode(), 0),
    "together with --posix": (("--posix", ON, "-Ft", r'{ sub(/B/,"[\\\\]"); print $1; print NF }'), b"abTct\n", b"a[\\]Tc\n2\n", 0),
    "the help text": (("--help",), b"", b"""\
usage: sawk [--posix] [--ignore-case] [-safe] [-F fs] [-v name=value] [-f script | program] [file ...]
AWK subset with BEGIN, END, ranges, loops, arrays, match, arithmetic, print and printf.
  --posix        Treat -F t literally and collapse paired backslashes in sub and gsub.
  --ignore-case  Ignore the case of letters in regular expressions and string comparisons.
  -safe, --safe  Read only command-line inputs and stdin. This restriction is always active.
""", 0),
}

KEPT = {
    "a pattern": (("/error/",), LOG),
    "a comparison": (('$1 == "error" { print $2 } $1 != "Error" { n++ } END { print n }',), LOG),
    "a choice of whole words": (("$1 ~ /^(Error|WARN)$/ { print NR }",), LOG),
    "a choice of parts": (("/ONE|two|warn/",), LOG),
    "single letters": (("!/W|x/ { print NR }",), LOG),
    "a pattern from a string": (('$0 ~ "^Err" { print $2 } $1 !~ "R$" { print NR }',), LOG),
    "both ends": (("/^error|three$/",), LOG),
    "an escaped point": (('/\\.txt$/ { print NR }',), b"a.txt\nb.TXT\nctxt\n"),
    "match": (('{ print match($0,/One|t[wh]/), RSTART, RLENGTH }',), LOG),
    "sub and gsub": (('{ sub(/E/,"[&]"); n=gsub(/R/,"-",$1); print n, $0 }',), LOG),
    "gsub on a variable": (('{ x=$1; gsub(/r/,"-",x); print x }',), LOG),
    "split": (('{ print split($0,a,/r/), split($0,b,"rr"), split($0,c,"R"), a[1] b[1] c[1] }',), LOG),
    "a long separator": (("-F", "or", "{ print NF, $NF }"), LOG),
    "an old separator in END": (("-F", "or", "{ n++ } END { print $1, NF, n }", "-", "FS=:"), LOG + b"x:yorz\n"),
    "order": (('BEGIN { print ("a"<"B"), ("B"<"a"), ("b">="B"), ("a_"<"AB"), ("Z"<"_") }',), b""),
    "order against a constant": (('$1 <= "M" { n++; print $1 } END { print n }',), b"a\nN\nm\nM\n10\n\n"),
    "both branches": (('{ if ($1 == "Error") { n++; print $2 } else m++ } END { print n, m }',), LOG),
    "a value from the command line": (("-v", "w=error", "$1 == w"), LOG),
    "subscripts": (('{ c[$1]++ } END { print c["Error"], ("ERROR" in c), length(c) }',), LOG),
    "index": (('{ print index($0,"R"), index($0,"or"), index($0,"") }',), LOG),
    "with getline": (('$1 == "error" { getline; print } /warn/ { print "no" }',), LOG),
    "numbers and words": (('$1 < 5 { print "a" NR } $1 == 10 { print "b" NR }',), b"10\n4x\n4\n1E1\n\nx\n"),
    "posix": (("--posix", "-Ft", r'{ sub(/b/,"[\\\\]"); print $1 }'), b"abTct\n"),
    "an unknown option": (("--ignore", "/a/"), b"a\n"),
    "after two dashes": (("--", "/error/", "-", "x=1"), LOG),
}
