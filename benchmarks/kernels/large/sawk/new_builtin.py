"""Sort the values or the subscripts of an array with asort and asorti."""

TASK = """
Add two functions, `asort` and `asorti`. `asort(a)` sorts the values of the array `a`, stores them under the subscripts 1 to n, drops the old subscripts and returns n, the element count. `asort(a, b)` leaves `a` alone and replaces everything in `b` with the sorted values. `asorti` does the same with the subscripts instead of the values.

`asort` puts numbers first, by value, and then strings, byte by byte. As in a comparison, input that looks like a number is one. An element without a value sorts as 0 and stays empty. Equal numbers are ordered by their text. A value keeps its type and spelling. Subscripts are strings, so `10` comes before `9`.

Calls can be statements, like `split`. Arguments are array names, and `asort(a, a)` means `asort(a)`. Any other call is an error before anything runs, with status 2. So is a function definition with either name. The array that gets the result counts as filled. One that is only read must be filled elsewhere, as for `length(a)`. Sorting 200,000 elements should take about a second.
"""

SOLUTION = r'''
=== apps/awk/plan.slop
<<<<<<<
 name=="gsub" || name=="match" || name=="sprintf" || name=="toupper" || name=="tolower" || name=="int"

=======
 name=="gsub" || name=="match" || name=="sprintf" || name=="toupper" || name=="tolower" || name=="int" ||
 name=="asort" || name=="asorti"

>>>>>>>
<<<<<<<
   let second=name=="split" && count==1
   let arg=if second then build(g,"array",array_id(g,take(p),true),0,0)
    else expr(g,0,depth+1)
=======
   let split=name=="split" && count==1
   let arg=if split || name=="asort" || name=="asorti" then build(g,"array",array_id(g,take(p),split),0,0)
    else expr(g,0,depth+1)
>>>>>>>
<<<<<<<
  if count==0 { fail(p,"sprintf needs a format string") }
=======
  if count==0 { fail(p,"sprintf needs a format string") }
 } else if name=="asort" || name=="asorti" then {
  if count!=1 && count!=2 { fail(p,"expected one or two arrays") }
  // The last array receives the result.
  map_put(g.arrays,symbol(g,node(g,last).a),2)
>>>>>>>
<<<<<<<
   op!="split" && op!="sub" && op!="gsub" && op!="match" && op!="call" && op!="getline" { fail(p,"unsupported statement") }
=======
   op!="split" && op!="sub" && op!="gsub" && op!="match" && op!="call" && op!="getline" &&
   op!="asort" && op!="asorti" { fail(p,"unsupported statement") }
>>>>>>>
=== apps/awk/state.slop
<<<<<<<
 else compare_bytes(as_text(s,a),as_text(s,b))

=======
 else compare_bytes(as_text(s,a),as_text(s,b))

// Sorting puts numbers before strings. The text decides between equal numbers.
pub fn before(s:State,a b:Value)->Bool = {
 let numbers=numeric_value(a)
 if numbers!=numeric_value(b) { return numbers }
 let order=if numbers then compare_num(as_num(a),as_num(b)) else 1
 (if order==1 then compare_bytes(as_text(s,a),as_text(s,b)) else order)==0
}

>>>>>>>
<<<<<<<
pub fn clear_array(s:State,owner:usize)->Unit = {
=======
// List the values of the elements, or their subscripts as strings.
pub fn elements(s:State,owner:usize,keys:Bool)->Vec[Value] = {
 let mut items=Vec[Value]()
 let mut link=word_get(s.heads,owner)
 while link!=0 decreases link {
  let id=word_get(s.links,link+4)
  if present(s,id) {
   items.push(if keys then string(map_key(s.keys,word_get(s.links,link+1))) else load(s,id))
  }
  link=word_get(s.links,link+3)
 }
 move(items)
}

pub fn clear_array(s:State,owner:usize)->Unit = {
>>>>>>>
=== apps/awk/eval.slop
<<<<<<<
use apps.awk.state.{State,Frame,Value,append_value,erase,present,ofs,ors,sync,blank,number,numeric,string,source,as_text,as_num,truth,compare,load,store,set_variable,slot,member,array_length,clear_array,current_fs,edited,nf,read_field,write_field}
=======
use apps.awk.state.{State,Frame,Value,append_value,erase,present,ofs,ors,sync,blank,number,numeric,string,source,as_text,as_num,truth,compare,before,load,store,set_variable,slot,member,array_length,elements,clear_array,current_fs,edited,nf,read_field,write_field}
>>>>>>>
<<<<<<<
fn replacement(buf:Buffer,by matched:Bytes,posix:Bool)->Unit = {
=======
// Sort both halves, then merge them.
fn sorted(s:State,in items:[Value])->Vec[Value] = {
 let mut result=Vec[Value]()
 if items.len<2 {
  if items.len==1 { result.push(items[0]) }
  return move(result)
 }
 let middle=items.len/2
 let low=sorted(s,items[0..middle])
 let high=sorted(s,items[middle..items.len])
 let mut i=0
 let mut j=0
 while i+j<items.len decreases items.len-i-j {
  if j==high.len || (i<low.len && !before(s,high[j],low[i])) then {
   result.push(low[i])
   i=i+1
  } else {
   result.push(high[j])
   j=j+1
  }
 }
 move(result)
}

// Read every element before clearing the target. It can be the same array.
fn sort(f:Frame,id:usize,keys:Bool)->Value = {
 let s=f.s
 let array=node(s.g,id)
 let target=if array.tail==0 then array.a else node(s.g,array.tail).a
 let items=elements(s,array.a,keys)
 let result=sorted(s,items)
 clear_array(s,target)
 for i in 0..result.len { store(s,slot(s,target,number_text(i+1)),result[i]) }
 number(result.len)
}

fn replacement(buf:Buffer,by matched:Bytes,posix:Bool)->Unit = {
>>>>>>>
<<<<<<<
 if op=="split" { return split(f,x.a) }
=======
 if op=="split" { return split(f,x.a) }
 if op=="asort" || op=="asorti" { return sort(f,x.a,op=="asorti") }
>>>>>>>
'''

SHOW = "for (i = 1; i <= n; i++) print i, a[i]"
WORDS = b"pear 4\nfig 10\napple 3\nfig 2\n"

CASES = {
    "numbers from the input": (("{a[NR] = $1} END {n = asort(a); " + SHOW + "}",), b"10\n9\n33\n2\n", b"1 2\n2 9\n3 10\n4 33\n", 0),
    "words from the input": (("{a[$2] = $1} END {n = asort(a); " + SHOW + "}",), WORDS, b"1 apple\n2 fig\n3 fig\n4 pear\n", 0),
    "numbers before strings": (('{n = split($0, a); asort(a); ' + SHOW + "}",), b"pear 10 9 apple 007 -1 2.5\n", b"1 -1\n2 2.5\n3 007\n4 9\n5 10\n6 apple\n7 pear\n", 0),
    "the subscripts": (("{count[$1]++} END {asorti(count); for (i = 1; i <= length(count); i++) print count[i]}",), WORDS, b"apple\nfig\npear\n", 0),
    "the subscripts in another array": (("{sum[$1] += $2} END {n = asorti(sum, k); for (i = 1; i <= n; i++) print k[i], sum[k[i]]}",), WORDS, b"apple 3\nfig 12\npear 4\n", 0),
    "the values in another array": (('BEGIN {a["x"] = 3; a["y"] = 1; b[2] = "old"; b[3] = "old"; b["z"] = "old"; print asort(a, b), length(a), length(b); print a["x"], a["y"], b[1], b[2]}',), b"", b"2 2 2\n3 1 1 3\n", 0),
    "the old subscripts are gone": (('BEGIN {a["x"] = 2; a["y"] = 1; a[7] = 5; print asort(a), length(a), ("x" in a), (7 in a), (3 in a)}',), b"", b"3 3 0 0 1\n", 0),
    "strings that look like numbers": (('BEGIN {a[1] = "10"; a[2] = "9"; a[3] = 11; a[4] = "x"; n = asort(a); ' + SHOW + "}",), b"", b"1 11\n2 10\n3 9\n4 x\n", 0),
    "equal numbers": (("{n = split($0, a); asort(a); " + SHOW + "}",), b"7.0 007 8 +7 07 7 6\n", b"1 6\n2 +7\n3 007\n4 07\n5 7\n6 7.0\n7 8\n", 0),
    "an element without a value": (('BEGIN {a[1] = 1; a[2] = -1; a[3] = "s"; if (a["q"] == "") n = asort(a); for (i = 1; i <= n; i++) print i "<" a[i] ">"; print (a[2] == 0), (a[2] == "")}',), b"", b"1<-1>\n2<>\n3<1>\n4<s>\n1 1\n", 0),
    "a deleted element": (('BEGIN {split("c b a", v); delete v[2]; n = asort(v); print n, v[1], v[2], (3 in v); delete v[1]; print asorti(v), v[1]}',), b"", b"2 a c 0\n1 2\n", 0),
    "an array sorted into itself": (('BEGIN {a["p"] = 5; a["q"] = 4; print asort(a, a), a[1], a[2], length(a); print asorti(a, a), a[1], a[2], length(a)}',), b"", b"2 4 5 2\n2 1 2 2\n", 0),
    "subscripts are strings": (("BEGIN {a[10] = 1; a[9] = 1; a[100] = 1; n = asorti(a); " + SHOW + "; print (a[1] < 9)}",), b"", b"1 10\n2 100\n3 9\n1\n", 0),
    "values keep their types": (('{split($0, a); asort(a); print (a[1] < a[2]), (a[1] < 10); b[1] = "9"; b[2] = "10"; asort(b); print (b[1] < b[2]), (b[2] < 10); c[1] = 1 / 3; asort(c); print (c[1] * 3 == 1), c[1]}',), b"10 9\n", b"1 1\n1 0\n1 0.333333\n", 0),
    "bytes, not letters": (("{a[NR] = $0} END {n = asort(a); " + SHOW + "}",), b"b\n\xc3\xa9\nabc\nZ\nab\n", b"1 Z\n2 ab\n3 abc\n4 b\n5 \xc3\xa9\n", 0),
    "an empty string is not a number": (('BEGIN {n = split(",2,b,-3,", a, ","); asort(a); for (i = 1; i <= n; i++) print i "<" a[i] ">"}',), b"", b"1<-3>\n2<2>\n3<>\n4<>\n5<b>\n", 0),
    "a pattern on every record": (("{v[NR] = $1} asort(v) >= 2 {print v[1], v[NR]}",), b"5\n3\n9\n1\n", b"3 5\n3 9\n1 9\n", 0),
    "inside a function": (("function smallest(x) {seen[++m] = x; asort(seen, low); return low[1]} {print smallest($1)}",), b"5\n7\n3\n4\n", b"5\n5\n3\n3\n", 0),
    "together with getline": (("BEGIN {while (getline line) a[++m] = line; n = asort(a); " + SHOW + "}",), b"20\nx\n3\n", b"1 3\n2 20\n3 x\n", 0),
    "empty arrays": (('BEGIN {b[1] = 1; split("", a); print asort(a, b), length(b), asorti(a), length(a); print asort(c), asorti(d), asort(e, e)}',), b"", b"0 0 0 0\n0 0 0\n", 0),
    "an array that nothing fills": (('BEGIN {print "x"; n = asort(a, b)}',), b"", b"", 2),
    "a joined subscript": (("{a[$1, $2] = 1} END {n = asorti(a, k); for (i = 1; i <= n; i++) {split(k[i], p, SUBSEP); print p[1] p[2]}}",), b"b 1\na 2\na 10\nab 1\n", b"a10\na2\nab1\nb1\n", 0),
    "200,000 numbers": (("BEGIN {for (i = 0; i < 200000; i++) a[i] = i * 7919 % 200003; n = asort(a); bad = 0; for (i = 2; i <= n; i++) if (a[i - 1] > a[i]) bad++; print n, bad, a[1], a[n]}",), b"", b"200000 0 0 200002\n", 0),
    "200,000 falling strings": (('BEGIN {for (i = 200000; i > 0; i--) a[i] = "k" (1000000 + i); n = asort(a); print n, a[1], a[2], a[n]}',), b"", b"200000 k1000001 k1000002 k1200000\n", 0),
    "no argument": (('BEGIN {print "x"; asort()}',), b"", b"", 2),
    "a third argument": (('BEGIN {print "x"; a[1] = b[1] = c[1] = 1; asort(a, b, c)}',), b"", b"", 2),
    "an element instead of an array": (('BEGIN {print "x"; a[1] = 1; asorti(a[1])}',), b"", b"", 2),
    "a scalar variable": (('BEGIN {print "x"; b = 1; a[1] = 1; asort(a, b)}',), b"", b"", 2),
    "a parameter of a function": (('function f(x) {return asort(x)} BEGIN {print "x"; print f(1)}',), b"", b"", 2),
    "a function with the name": (("function asorti(x) {return x} BEGIN {print 1}",), b"", b"", 2),
}

KEPT = {
    "split and its count": (('{n = split($0, a); print n, a[1], a[n]; print split("a:b", b, ":"), b[2]}',), b"x y z\n"),
    "split needs two arguments": (('BEGIN {print "x"; split("a b")}',), b""),
    "split into a scalar": (('BEGIN {print "x"; a = 1; split("a b", a)}',), b""),
    "split clears the array": (('BEGIN {a["x"] = 1; split("p q", a); print length(a), ("x" in a), a[2]}',), b""),
    "the length of an array that nothing fills": (('BEGIN {print "x"; print length(a)}',), b""),
    "the length of a filled array": (("{a[$1]++} END {print length(a), length}",), WORDS),
    "a pure call as a statement": (('BEGIN {print "x"; length("abc")}',), b""),
    "an array as an argument": (('function f(x) {return x} BEGIN {a[1] = 1; print f(a)}',), b""),
    "a variable called asort": (("BEGIN {asort = 3; asorti = asort + 1; print asort, asorti}",), b""),
    "a function called sorted": (("function sorted(x) {return x \"!\"} BEGIN {print sorted(2)}",), b""),
    "a function called split": (('function split(x) {return x} BEGIN {print split(2)}',), b""),
    "too many arguments for a function": (('function f(x) {return x} BEGIN {print "x"; print f(1, 2)}',), b""),
    "numbers and strings in comparisons": (('{print ($1 < $2), ($1 < "9"), ($1 < $3), ("10" < 9), (x < 1), (x < "a")}',), b"10 9 a\n10 0x9 -1\n"),
    "a loop over subscripts": (("{n[$1] += $2} END {for (k in n) s += n[k]; print s, length(n)}",), WORDS),
    "a deleted element comes back": (('BEGIN {a["k"] = 1; delete a["k"]; print ("k" in a), length(a); a["k"]++; print a["k"], length(a)}',), b""),
    "reading creates an element": (('BEGIN {a[1] = 1; if (a["q"] == 0) print length(a), ("q" in a), ("r" in a)}',), b""),
    "counts by key": (("{count[$1]++} END {print count[\"fig\"], count[\"pear\"]}",), WORDS),
    "a match and its position": (('{print match($0, /[0-9]+/), RSTART, RLENGTH}',), WORDS),
    "a composite subscript": (("{a[$1, $2] = NR} END {print a[\"fig\", 2], (\"fig\", 10) in a, (\"fig\", 11) in a}",), WORDS),
}
