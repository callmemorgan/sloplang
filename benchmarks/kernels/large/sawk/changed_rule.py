"""Let programs change NF, which cuts or extends the record."""

TASK = """
`NF` is read-only. Let programs assign it wherever they can assign other variables: with every assignment operator, `++` and `--`, as the target of `sub`, `gsub` and `getline`, and as the variable of a loop.

The value becomes a number and loses its fraction, and `NF` then reads as that whole number. The assignment itself still yields what was assigned, as for other variables. `NF = 2` keeps the first two fields. A larger value adds empty fields, and 0 leaves an empty record. Each assignment, even of the same number, rebuilds `$0` from the fields with `OFS` between them, as after a change to a field. The program sees the new record until it reads the next one, and also in `END`. `BEGIN` starts with an empty record.

A whole number below 0 or above 1048576 stops the program with status 2, like a field number out of range. Output printed before that stays.

`NF` stays read-only on the command line, in `-v` and between files, and can't be a function parameter. `NR`, `FNR` and `FILENAME` stay read-only everywhere.
"""

SOLUTION = r'''
=== apps/awk/plan.slop
<<<<<<<
pub fn readonly(name:Bytes)->Bool = name=="NR" || name=="FNR" || name=="NF" || name=="FILENAME"
=======
fn fixed(name:Bytes)->Bool = name=="NR" || name=="FNR" || name=="FILENAME"

// The program itself can assign NF. The command line can't.
pub fn readonly(name:Bytes)->Bool = fixed(name) || name=="NF"
>>>>>>>
<<<<<<<
  if readonly(name) then fail(g.p,"read-only record variable") else map_put(g.writes,name,1)
=======
  if fixed(name) then fail(g.p,"read-only record variable") else map_put(g.writes,name,1)
>>>>>>>
<<<<<<<
 if readonly(name) { fail(p,"read-only record variable") }
=======
 if fixed(name) { fail(p,"read-only record variable") }
>>>>>>>
=== apps/awk/state.slop
<<<<<<<
pub type Settings = {fs:usize,ofs:usize,ors:usize,ofmt:usize,convfmt:usize,rstart:usize,rlength:usize,result:usize}
=======
pub type Settings = {fs:usize,ofs:usize,ors:usize,ofmt:usize,convfmt:usize,rstart:usize,rlength:usize,result:usize,nf:usize}
>>>>>>>
<<<<<<<
  intern(p.pool,"OFMT"),intern(p.pool,"CONVFMT"),intern(p.pool,"RSTART"),intern(p.pool,"RLENGTH"),intern(p.pool,"@return"))
=======
  intern(p.pool,"OFMT"),intern(p.pool,"CONVFMT"),intern(p.pool,"RSTART"),intern(p.pool,"RLENGTH"),intern(p.pool,"@return"),
  intern(p.pool,"NF"))
>>>>>>>
<<<<<<<
// Changing FS applies to subsequent input. Retain the current fields for
// later actions, including END, until a new record replaces them.
pub fn set_variable(f:Frame,id:usize,v:Value)->Unit = {
 if id==f.s.options.fs && edited(f.s)==0 { materialize(f.s,f.row.line,f.fs) }
 store(f.s,id,v)
}
=======
// Changing FS applies to subsequent input. Retain the current fields for
// later actions, including END, until a new record replaces them.
pub fn set_variable(f:Frame,id:usize,v:Value)->Unit = {
 if id==f.s.options.nf {
  resize(f,v)
  return ()
 }
 if id==f.s.options.fs && edited(f.s)==0 { materialize(f.s,f.row.line,f.fs) }
 store(f.s,id,v)
}

// NF lives in the field table. Assigning it drops or adds fields at the
// end and always rebuilds $0.
fn resize(f:Frame,v:Value)->Unit = {
 let s=f.s
 let n=real_trunc(as_num(v))
 if !real_fits(n) || n>real(1048576) {
  fail(s.g.p,"NF out of range")
  return ()
 }
 let count=real_uint(n)
 if edited(s)==0 { materialize(s,f.row.line,f.fs) }
 for i in edited(s)..count+1 { text_set(s.fields,i,"") }
 let sep=ofs(s)
 buf_clear(s.scratch)
 for i in 1..count+1 {
  if i>1 { buf_append(s.scratch,sep) }
  text_append(s.scratch,s.fields,i)
 }
 text_set(s.fields,0,buf_bytes(s.scratch))
 word_set(s.control,1,count+1)
}
>>>>>>>
=== apps/awk/eval.slop
<<<<<<<
 if a.field then read_field(f,a.id) else load(f.s,a.id)
=======
 if a.field then read_field(f,a.id) else if a.id==f.s.options.nf then number(nf(f)) else load(f.s,a.id)
>>>>>>>
<<<<<<<
  let ascending=cmp.op=="<" || cmp.op=="<="
=======
  let ascending=cmp.op=="<" || cmp.op=="<="
  let counter=Address(false,cmd.a)
>>>>>>>
<<<<<<<
  while !failed(g.p) && relates(compare_num(as_num(load(s,cmd.a)),bound),cmp.op) decreases limit {
   let before=as_num(load(s,cmd.a))
=======
  while !failed(g.p) && relates(compare_num(as_num(read_at(f,counter)),bound),cmp.op) decreases limit {
   let before=as_num(read_at(f,counter))
>>>>>>>
<<<<<<<
   let order=compare_num(before,as_num(load(s,cmd.a)))
=======
   let order=compare_num(before,as_num(read_at(f,counter)))
>>>>>>>
=== apps/awk/fast.slop
<<<<<<<
pub fn compile_scan(s:State,base:usize)->Scan = {
 let g=s.g
=======
pub fn compile_scan(s:State,base:usize)->Scan = {
 let g=s.g
 // A scan never changes a record.
 if map_has(g.writes,"NF") { return fallback() }
>>>>>>>
=== apps/awk/batch.slop
<<<<<<<
 if map_has(s.g.writes,"CONVFMT") || map_has(s.g.writes,"OFMT") { return no_batch() }
=======
 if map_has(s.g.writes,"CONVFMT") || map_has(s.g.writes,"OFMT") { return no_batch() }
 // An assignment to NF changes the columns that a batch splits just once.
 if map_has(s.g.writes,"NF") { return no_batch() }
>>>>>>>
'''

LETTERS = b"a b c d\ne f\n"

CASES = {
    "cut the record": (("{NF = 2; print; print NF, $1 $3}",), b"a b c d\ne f\ng\n", b"a b\n2 a\ne f\n2 e\ng \n2 g\n", 0),
    "add empty fields": (("-v", "OFS=:", "{NF = 5; print; print NF, $1, $5}",), LETTERS, b"a:b:c:d:\n5:a:\ne:f:::\n5:e:\n", 0),
    "assign the same number": (("-v", "OFS=-", "{NF = NF; print}",), b" a  b \nc\td\n\n", b"a-b\nc-d\n\n", 0),
    "a count from a field": (('{NF = $1; print $3 "|"}',), b"2 b c\n3 b c\n", b"|\nc|\n", 0),
    "drop the last field": (("{NF--; print}",), LETTERS, b"a b c\ne\n", 0),
    "add a field without printing": (('{NF++} END {print NF, $0 "|"}',), LETTERS, b"3 e f |\n", 0),
    "other assignment operators": (('{NF += 2; print NF, $0 "|"; NF -= 3; print NF, $0; NF *= 2; NF /= 3; NF ^= 2; print NF; NF %= 3; print NF, $0}',), LETTERS, b"6 a b c d  |\n3 a b c\n4\n1 a\n4 e f  |\n1 e\n0\n0 \n", 0),
    "before and after": (("{print NF--, NF, $0; print --NF, $0; print NF++, NF; print ++NF}",), b"a b c d\n", b"4 3 a b c\n2 a b\n2 3\n4\n", 0),
    "a count from the last record in END": (("{n[NF--] = $1} END {print n[3], NF, $0; NF = 1; print NF, $0}",), b"a b c\nd e f\n", b"d 2 d e\n1 d\n", 0),
    "only in END": (("END {NF = 1; print $0, NF, $2}",), LETTERS, b"e 1 \n", 0),
    "later rules": (('{NF = 2} NF == 2 {print "two", $0} /c/ {print "c"} $3 == "" {print "short"}',), b"a b c d\n", b"two a b\nshort\n", 0),
    "only some records": (('$1 == "a" {NF = 1} {print $2 "|"; print NF}',), b"a b c\nb c d\n", b"|\n1\nc|\n3\n", 0),
    "a pattern that assigns": (("-F,", "-v", "OFS=;", "NF = 4"), b"a,,b\n,\n", b"a;;b;\n;;;\n", 0),
    "a pattern that counts down": (("NF-- > 2 {print NF, $0}",), LETTERS, b"3 a b c\n", 0),
    "in BEGIN": (('BEGIN {OFS = "-"; NF = 3; print; print NF; $2 = "x"; print} {print NF, $0}',), b"a b\n", b"--\n3\n-x-\n2-a b\n", 0),
    "a loop over the fields": (('{while (NF) {printf "%s ", $NF; NF--} print NF}',), LETTERS, b"d c b a 0\nf e 0\n", 0),
    "a counting loop": (('{for (NF = 1; NF < 4; NF++) print $0 "|"; print NF}',), b"a b\n", b"a|\na |\na  |\n4\n", 0),
    "a loop over subscripts": (('{a["2"] = 1; for (NF in a) print; print NF + 0}',), b"a b c\n", b"a b\n2\n", 0),
    "fractions, text and the value of the assignment": (
        ('{x = NF = 2.9; print x, NF, $0; print (NF = "1x"), NF, $0; print (NF += 1.5), NF; NF = -0.5; print NF, $0 "|"}',),
        b"a b c\n", b"2.9 2 a b\n1x 1 a\n2.5 2\n0 |\n", 0),
    "nothing left": (('{NF = 0; print "[" $0 "]", NF, length(), "[" $NF $1 "]"; NF = 2; print "[" $0 "]"}',), b"a b c\n", b"[] 0 0 []\n[ ]\n", 0),
    "substitution": (("-v", "OFS=-", "{print gsub(/9/, 1, NF), $0; print sub(/4/, 2, NF), $0; print NF}"), b"a b c d\n", b"0-a b c d\n1-a-b\n2\n", 0),
    "getline": (("{getline NF; print NF, $0; print NR}",), b"a b c\n2\nd e\n4\n", b"2 a b\n2\n4 d e  \n4\n", 0),
    "in a function": (("function cut(n) {NF = n} {cut(2); print; print NF}",), b"a b c d\n", b"a b\n2\n", 0),
    "after a change to a field": (('{$6 = "f"; NF = 3; NF = 7; print $0 "|"; $2 = ""; print NF, $0 "|"}',), b"a b c\n", b"a b c    |\n7 a  c    |\n", 0),
    "the separator at that moment": (('{OFS = ":"; NF = 3; OFS = "-"; print $1, $0, NF}',), b"a b c d\n", b"a-a:b:c-3\n", 0),
    "a new separator for the next record": (('{FS = ":"; NF = 2; print}',), b"a:b c d:e\nf:g h:i\n", b"a:b c\nf g h\n", 0),
    "a new separator after the last record": (("{getline v; NF = 2; print}", "-", "FS=:"), b"a:b c d\n", b"a:b c\n", 0),
    "after a new record text": (('{NF = 1; $0 = "p q r"; print NF, $3; NF = 2; print}',), b"a b\n", b"3 r\np q\n", 0),
    "a negative number": (('{print "x"; NF = $1; print NF} END {print "end"}',), b"0\n-1 b\n", b"x\n0\nx\n", 2),
    "the largest number": (("{NF = 1048576; print length(), NF; NF++; print NF}",), b"a\n", b"1048576 1048576\n", 2),
}

KEPT = {
    "read the count": (('{print NF, $NF, $(NF - 1)} NF > 2 {print "long"}',), LETTERS),
    "count by NF": (("{count[NF]++; sum += NF} END {print count[2], count[4], sum, NF}",), LETTERS),
    "print only NF": (("{print NF}",), b"a b\n\n c \n"),
    "change the last field": (("-v", "OFS=-", '{$NF = "x"; print; print NF}'), LETTERS),
    "add a field by number": (('{$(NF + 2) = "x"; print NF, $0}',), LETTERS),
    "a field number below 0": (('{print "x"; print $(0 - NF)}',), LETTERS),
    "a field number too large": (('{print $1048576 "|"; print $(NF + 1048573)}',), LETTERS),
    "assign NR": (('{print "x"; NR = 1}',), LETTERS),
    "count FNR down": (('{print "x"; FNR--}',), LETTERS),
    "substitute in FILENAME": (('{print "x"; sub(/a/, "b", FILENAME)}',), LETTERS),
    "a loop with NR": (('{for (NR = 1; NR < 3; NR++) print}',), LETTERS),
    "a loop over subscripts with NR": (('{print "x"; a[1] = 1; for (NR in a) print}',), LETTERS),
    "read into NR": (('{print "x"; getline NR}',), LETTERS),
    "NF as an option": (("-v", "NF=2", "{print}"), LETTERS),
    "NF between the files": (("{print}", "NF=2", "-"), LETTERS),
    "NF as a parameter": (('function f(NF) {return NF} BEGIN {print f(1)}',), b""),
    "a variable called NF2": (("{NF2 = 1; print; print NF2, NF}",), LETTERS),
    "a variable before the output": (("{n = NF; m = 1; print n, m, $1}",), LETTERS),
    "a loop up to NF": (('{for (i = NF; i > 0; i--) printf "%s ", $i; print i}',), LETTERS),
    "assign the record": (('{$0 = $2 " z"; print NF, $2} END {print NF, $0}',), LETTERS),
    "change the separator": (('{FS = ":"; $1 = $1; print NF, $0}',), b"a b:c\nd e:f\n"),
}
