"""Find why $0 is wrong after a field has changed."""

TASK = r"""
`$0` is sometimes wrong after a program changes a field. Three examples with the input lines `a b c` and `d    e`:

- `NR==1 { $2="x"; OFS="-"; print }` prints `a-x-c` instead of `a x c`.
- `NR==1 { $2="x"; $0="p   q" } /p   q/` prints nothing instead of `p   q`.
- `{ $2="x"; getline; print }` prints `d e` instead of `d    e`.

It should work as in gawk. Any assignment to a field joins all fields with the value that `OFS` has at that moment. No later change to `OFS`, by the program or by an argument such as `OFS=:`, affects `$0` until the next assignment to a field, which joins them all again.

When `$0` is set as a whole, it keeps exactly that text, spacing included, until the next assignment to a field. That goes for every record that is read, a plain `getline`, an assignment to `$0`, and `sub` and `gsub` on `$0`.

The same holds in `END`, which still sees the last record. The fields themselves, `NF` and `print $1, $2` are already right.
"""

PLANTED = r'''
=== apps/awk/state.slop
<<<<<<<
 let s=State(g,words(n*3),word_map(),words(5),words(n),words(word_len(g.nodes)),
  buffer(),buffer(),strings(),strings(),names,words(5),Cursor(open_input("-"),strings(),buffer(),words(8)))
=======
 let s=State(g,words(n*3),word_map(),words(5),words(n),words(word_len(g.nodes)),
  buffer(),buffer(),strings(),strings(),names,words(6),Cursor(open_input("-"),strings(),buffer(),words(8)))
>>>>>>>
<<<<<<<
// A zero in control[1] means all fields still refer to the input. After a
// write, it holds NF + 1 and slots 0..NF retain the materialized fields.
pub fn edited(s:State)->usize !{state} = word_get(s.control,1)
=======
// A zero in control[1] means all fields still refer to the input. After a
// write, it holds NF + 1 and slots 0..NF retain the materialized fields.
// control[5] is set while slot 0 is behind the other slots.
pub fn edited(s:State)->usize !{state} = word_get(s.control,1)
>>>>>>>
<<<<<<<
 let count=edited(f.s)
 if count==0 { return source(field(f.row.line,f.fs,n)) }
 if n>=count then source("") else source(text_get(f.s.fields,n))
}
=======
 let count=edited(f.s)
 if count==0 { return source(field(f.row.line,f.fs,n)) }
 if n==0 { rejoin(f.s) }
 if n>=count then source("") else source(text_get(f.s.fields,n))
}
>>>>>>>
<<<<<<<
// Assignment to $0 resplits the record with the current FS. Rebuilding
// after a field write uses OFS. Keep one table of replaceable snapshots
// so a long succession of unrelated records does not grow the symbol pool.
pub fn write_field(f:Frame,n:usize,text:Bytes)->Unit = {
 let s=f.s
 if n==0 then materialize(s,text,current_fs(s))
 else {
  let sep=ofs(s)
  let v=s.fields
  let buf=s.scratch
  buf_clear(buf)
  let mut count=edited(s)
  if count==0 then {
   let line=f.row.line
   count=1
   let mut pos=first_cell(line,f.fs)
   while pos<=line.len decreases line.len+1-pos {
    let part=cell(line,f.fs,pos)
    let value=if n==count then text else part.text
    text_set(v,count,value)
    if count>1 { buf_append(buf,sep) }
    buf_append(buf,value)
    pos=part.next
    count=count+1
   }
  } else {
   if n<count { text_set(v,n,text) }
   for i in 1..count {
    if i>1 { buf_append(buf,sep) }
    text_append(buf,v,i)
   }
  }
  for i in count..n+1 {
   if i>1 { buf_append(buf,sep) }
   let value=if i==n then text else ""
   text_set(v,i,value)
   buf_append(buf,value)
  }
  word_set(s.control,1,if count>n then count else n+1)
  text_set(v,0,buf_bytes(buf))
 }
}
=======
// Join the fields with OFS. A rule can write many columns of a wide record
// before anything needs $0, so this waits for the first read of $0.
fn rejoin(s:State)->Unit = {
 if word_get(s.control,5)==0 { return () }
 let sep=ofs(s)
 let buf=s.scratch
 buf_clear(buf)
 for i in 1..edited(s) {
  if i>1 { buf_append(buf,sep) }
  text_append(buf,s.fields,i)
 }
 text_set(s.fields,0,buf_bytes(buf))
 word_set(s.control,5,0)
}

// Assignment to $0 resplits the record with the current FS. Keep one table
// of replaceable snapshots so a long succession of unrelated records does
// not grow the symbol pool.
pub fn write_field(f:Frame,n:usize,text:Bytes)->Unit = {
 let s=f.s
 if n==0 then materialize(s,text,current_fs(s))
 else {
  if edited(s)==0 { materialize(s,f.row.line,f.fs) }
  let count=edited(s)
  for i in count..n { text_set(s.fields,i,"") }
  text_set(s.fields,n,text)
  if n>=count { word_set(s.control,1,n+1) }
  word_set(s.control,5,1)
 }
}
>>>>>>>
=== apps/awk/eval.slop
<<<<<<<
  if x.op=="field" && x.b!=0 && edited(f.s)!=0 then {
=======
  if x.op=="field" && x.b>1 && edited(f.s)!=0 then {
>>>>>>>
'''

SOLUTION = r'''
=== apps/awk/state.slop
<<<<<<<
pub fn store(s:State,id:usize,v:Value)->Unit = {
 let i=id*3
=======
pub fn store(s:State,id:usize,v:Value)->Unit = {
 let i=id*3
 // Join the fields of the last write before the text of OFS can change.
 if id==s.options.ofs || id==s.options.convfmt { rejoin(s) }
>>>>>>>
<<<<<<<
 text_set(s.fields,0,line)
 let mut count=1
=======
 text_set(s.fields,0,line)
 word_set(s.control,5,0)
 let mut count=1
>>>>>>>
'''

# The expected answers agree with gawk 5.4 in the C locale.
CASES = {
    "a new OFS after a field": (('NR==1 { $2="x"; OFS="-"; print }',), b"a b c\nd    e\n", b"a x c\n", 0),
    "a pattern after a new record text": (('NR==1 { $2="x"; $0="p   q" } /p   q/',), b"a b c\nd    e\n", b"p   q\n", 0),
    "getline after a field": (('{ $2="x"; getline; print }',), b"a b c\nd    e\n", b"d    e\n", 0),
    "gsub on the record after a field": (('{ $1=$1; gsub(/ /,"  "); print }',), b"a b c\n", b"a  b  c\n", 0),
    "every field write joins again": (('{ $1="x"; OFS="-"; $2="y"; OFS="+"; print; print $1, $2 }',), b"a   b c\n", b"x-y-c\nx+y\n", 0),
    "a read between two changes": (('{ $1="x"; print; OFS="-"; print; $2="y"; print }',), b"a b c\n", b"x b c\nx b c\nx-y-c\n", 0),
    "sub on the record": (('{ $1=toupper($1); sub(/ /,"   "); print length(), $0 }',), b"a b c\n", b"7 A   b c\n", 0),
    "sub without a match": (('{ $1="x"; sub(/q/,"r"); OFS="-"; print }',), b"a   b c\n", b"x b c\n", 0),
    "fields after getline": (('{ $1="x"; getline; print; print NF }',), b"a b\nc    d\n", b"c    d\n2\n", 0),
    "a record appended to itself": (('{ $1="x"; $0=$0 "   z"; print; print NF }',), b"a  b c\n", b"x b c   z\n4\n", 0),
    "an empty record text": (('{ $1="x"; $0=""; print length($0), NF; print }',), b"a b c\n", b"0 0\n\n", 0),
    "blanks as the record text": (('{ $3="x"; $0="   "; print; print NF }',), b"a\n", b"   \n0\n", 0),
    "OFS as an argument before END": (('{ $1=$1 } END { print; print $1, $2 }', "-", "OFS=:"), b"a   b\nc    d\n", b"c d\nc:d\n", 0),
    "OFS set in END": (('{ $1="z" } END { OFS="-"; print; print $1, $2 }',), b"a   b\nc    d\n", b"z d\nz-d\n", 0),
    "a new record text in END": (('{ $1="x"; $0="m   n"; next } END { print; print NF }',), b"a b c\n", b"m   n\n2\n", 0),
    "a new FS on a later record": (
        ('NR==1 { $1="x" } NR==2 { FS=":"; print; print NF } NR==3 { print $1 }',), b"a  b\nc   d\ne  f:g\n", b"c   d\n2\ne  f\n", 0),
    "FS as an argument before END": (('NR==1 { $1="x" } END { print; print $1 }', "-", "FS=:"), b"a  b\nc   d:e\n", b"c   d:e\nc\n", 0),
    "a new text on a later record": (('NR==1 { $1="x" } NR==2 { $0="p   " $2; print }',), b"a  b\nc   d\n", b"p   d\n", 0),
    "OFS in a loop over keys": (('{ n["-"]=1; $1="x"; for (OFS in n) print; print $1, $2 }',), b"a b c\n", b"x b c\nx-b\n", 0),
    "OFS changed by gsub": (('{ $1="x"; gsub(/ /,"+",OFS); print; print $1, $2 }',), b"a b c\n", b"x b c\nx+b\n", 0),
    "OFS read by getline": (('NR==1 { $1="x"; getline OFS; print; print $1, $2 }',), b"a b\n-\n", b"x b\nx-b\n", 0),
    "OFS changed in a function": (('function f(s) { OFS=s } { $1="x"; f(":"); print; print $1, $2 }',), b"a b c\n", b"x b c\nx:b\n", 0),
    "OFS changed inside an expression": (('{ $1="x"; print (OFS="-") $0; printf "%s|%s\\n", OFS="+", $0 }',), b"a b c\n", b"-x b c\n+|x b c\n", 0),
    "functions of the record": (('{ $1="xy"; OFS="--"; print length($0), match($0,/b/), index($0,"c") }',), b"a b c\n", b"6--4--6\n", 0),
    "fields past the end": (('{ $5="e"; OFS=","; print; print NF; $6="f"; print }',), b"a b c\n", b"a b c  e\n5\na,b,c,,e,f\n", 0),
    "a comma as separator": (("-F,", "-vOFS=,", '{ $2+=1; OFS=";"; print; print $1, $2 }'), b"a,1,b\nc,4,d\n", b"a,2,b\na;2\nc;5;d\nc;5\n", 0),
    "without input": (('BEGIN { $3="x"; OFS="-"; print; $0="a   b"; print; print NF }',), b"", b"  x\na   b\n2\n", 0),
}

KEPT = {
    "one changed field": (('{ $2="x"; print }',), b"a   b c\nd e  f g\n"),
    "OFS from the start": (("-vOFS=-", "{ $1=$1 } 1",), b"a   b c\n\n d e \n"),
    "OFS before the field": (('{ OFS="-"; $2="x"; print; print $1, $3 }',), b"a b c\n"),
    "an untouched record": (('{ OFS="-"; print; print $1, $2 }',), b"a   b  c\n"),
    "a new text first": (('{ $0="p   q"; print; print $2, NF; $1="r"; print }',), b"a b c\n"),
    "gsub on an untouched record": (('{ gsub(/ /,"  "); print; print NF }',), b"a b c\nd\n"),
    "sub on a field": (('{ n=gsub(/a/,"b",$2); print n, $0 }',), b"a  a  aa\nx  aaa y\nq\n"),
    "a gap of empty fields": (('NR==1 { $6="z" } NR==2 { $5="y"; print $3 "|" $4 "|" NF } { print }',), b"a b c d e\nf g\n"),
    "a field past the end": (('{ $3="x"; print $3, $4 "|", NF, $(NF) }',), b"a\nb c d e\n"),
    "a new FS keeps the fields": (('{ FS=":"; print $1; $2="x"; print; print $1 }',), b"a:b c\nd:e f\n"),
    "a new text uses the new FS": (('{ $1="x"; FS=":"; $0="p  q:r"; print $1; print NF }',), b"a b c\n"),
    "a changed field in a condition": (('{ $1="x" } $1=="x" && /^x b/ { print "yes", $2 }',), b"a b c\nd e\n"),
    "a pattern on the joined record": (('{ $2="q" } /a q c/ { n++ } !/a q c/ { print } END { print n }',), b"a   b   c\nd e f\na b c\n"),
    "END sees the changed record": (("{ $2=toupper($2) } END { print; print $2, NF }",), b"a  b\nc   d\n"),
    "END sees the last record": (("{ n+=NF } END { print; print n, $2 }", "-", "FS=:"), b"a  b\nc   d:e f\n"),
    "getline into a variable": (('{ $1="x"; getline v; print; print v }',), b"a   b\nc   d\n"),
    "fields of a shorter record": (('{ $2=$2 "!"; print $4 "|" NF; print }',), b"a b c d\ne f\n"),
    "counters in fields": (('{ $1++; $2+=$1; print; print $1+$2 }',), b"1 2 3\n4 x 5\n"),
    "a loop over the fields": (('{ i=1; while (i<=NF) { $i=$i i; i++ } print }',), b"a  b c\n\nd\n"),
    "an empty separator": (("-F", "", "-vOFS=.", '{ $2="-"; print; print NF }'), b"abc\nd\n"),
    "a pattern as separator": (("-F, *", '{ $1=$1; print; print $NF }'), b"a,  b,c\nd\n"),
    "the record as a key": (('{ $1=$1; seen[$0]++ } END { print seen["a b"], length(seen) }',), b"a  b\na b\nb  a\n"),
}
