"""Add an option to sjq that leaves empty object members out of the printed results."""

TASK = """
Add an option `--omit-empty`. With it, every object in the printed results leaves out the members whose value is `null`, `""`, `[]` or `{}`. `0` and `false` stay. The rule works from the inside out. `{"a":{"b":null}}` prints as `{}`, because `a` would only hold `{}`. If the input repeats a key, only its last value counts, as before.

Array elements always stay, so `{"a":[null]}` doesn't change, and `{"a":[{"b":null}]}` prints as `{"a":[{}]}`. A result that is itself empty is still printed.

The rule covers every object that gets printed, at any depth, whether it comes from the input, an argument or the filter. It only affects printing. The filter still sees every member, so `length`, `keys`, comparisons, and strings made by `tojson`, `tostring` or `\\(...)` stay the same. So does the exit status. What remains is laid out as if the other members had never been there, and all other options still work. In the first line of `--help`, `[--omit-empty]` comes right after `[--unbuffered]`. The rest of the help stays the same.
"""

SOLUTION = r'''
=== apps/sjq.slop
<<<<<<<
 print_line("usage: sjq [-crjSMesRn] [--unbuffered] [--arg NAME VALUE] [-f FILTERFILE | FILTER] [FILE ...]")
=======
 print_line("usage: sjq [-crjSMesRn] [--unbuffered] [--omit-empty] [--arg NAME VALUE] [-f FILTERFILE | FILTER] [FILE ...]")
>>>>>>>
<<<<<<<
 let compact=f.compact && !f.raw && !f.sorted && word_len(q.code)==0 && !contains(s,127)
=======
 let compact=f.compact && !f.raw && !f.sorted && !f.omit && word_len(q.code)==0 && !contains(s,127)
>>>>>>>
<<<<<<<
 let mut unbuffered=false
=======
 let mut unbuffered=false
 let mut omit=false
>>>>>>>
<<<<<<<
  } else if flag=="--unbuffered" then { unbuffered=true }
=======
  } else if flag=="--unbuffered" then { unbuffered=true }
  else if flag=="--omit-empty" then { omit=true }
>>>>>>>
<<<<<<<
 let f=Output(buffer(),compact,raw,sorted,ending,unbuffered)
=======
 let f=Output(buffer(),compact,raw,sorted,ending,unbuffered,omit)
>>>>>>>
=== apps/json/output.slop
<<<<<<<
pub type Output = {b:Buffer,compact:Bool,raw:Bool,sorted:Bool,ending:usize,unbuffered:Bool}

// Intermediate results stay private even in unbuffered mode.
pub fn capture_output(b:Buffer,raw:Bool,ending:usize)->Output =
 Output(b,true,raw,false,ending,false)
=======
pub type Output = {b:Buffer,compact:Bool,raw:Bool,sorted:Bool,ending:usize,unbuffered:Bool,omit:Bool}

// Intermediate results stay private even in unbuffered mode, and complete
// even if the printed objects omit their empty members.
pub fn capture_output(b:Buffer,raw:Bool,ending:usize)->Output =
 Output(b,true,raw,false,ending,false,false)

// A place for the value of a computed member until we know if it's empty.
pub fn aside(f:Output)->Output =
 Output(buffer(),f.compact,f.raw,f.sorted,f.ending,f.unbuffered,f.omit)

pub fn empty_text(s:Bytes)->Bool = s=="null" || s=="\"\"" || s=="[]" || s=="{}"

// Would this value print as null, "", [] or {} without its empty members?
// Deleted nodes are never printed, and array elements always are.
fn empty_value(j:Json,id:usize)->Bool = {
 let c=kind(j,id)
 if c==110 { return true }
 if c==34 { return value(j,id).len==2 }
 if c!=91 && c!=123 { return false }
 let object=c==123
 let base=if object then object_keys(j,id,false) else id+5
 let end=if object then word_len(j.scratch) else children_end(j,id)
 let mut i=base
 let mut result=true
 while i<end && result decreases end-i {
  let child=if object then word_get(j.scratch,i) else i
  result=word_get(j.tape,child+1)==0 || (object && empty_value(j,child))
  i=if object then i+1 else children_end(j,child)
 }
 if object { word_truncate(j.scratch,base) }
 result
}
>>>>>>>
<<<<<<<
  if word_get(j.tape,child+1)==0 { continue }
=======
  if word_get(j.tape,child+1)==0 || (f.omit && braces && empty_value(j,child)) { continue }
>>>>>>>
<<<<<<<
 let count=map_len(entries)
 let order=if f.sorted then sorted_keys(entries) else j.scratch
 buf_push(f.b,123)
 for k in 0..count {
  let name=map_key(entries,if f.sorted then word_get(order,k) else k)
  separator(f,depth+1,k!=0)
  member_name(f,name)
  let status=show(f,j,map_get(entries,name),depth+1)
 }
=======
 let order=if f.sorted then sorted_keys(entries) else j.scratch
 let mut count=0
 buf_push(f.b,123)
 for k in 0..map_len(entries) {
  let name=map_key(entries,if f.sorted then word_get(order,k) else k)
  let val=map_get(entries,name)
  if f.omit && empty_value(j,val) { continue }
  separator(f,depth+1,count!=0)
  member_name(f,name)
  let status=show(f,j,val,depth+1)
  count=count+1
 }
>>>>>>>
<<<<<<<
  let child=word_get(w,k)
  separator(f,depth+1,k!=base)
  buf_push(f.b,123)
  line(f,depth+2)
  member_name(f,"key")
  if c==123 then quote(f.b,name_of(j,child)) else put_num(f.b,k-base)
  separator(f,depth+2,true)
  member_name(f,"value")
  let status=show(f,j,child,depth+2)
  line(f,depth+1)
  buf_push(f.b,125)
=======
  let child=word_get(w,k)
  let has_key=!f.omit || c==91 || name_of(j,child).len!=0
  let has_value=!f.omit || !empty_value(j,child)
  separator(f,depth+1,k!=base)
  buf_push(f.b,123)
  if has_key {
   line(f,depth+2)
   member_name(f,"key")
   if c==123 then quote(f.b,name_of(j,child)) else put_num(f.b,k-base)
  }
  if has_value {
   separator(f,depth+2,has_key)
   member_name(f,"value")
   let status=show(f,j,child,depth+2)
  }
  if has_key || has_value { line(f,depth+1) }
  buf_push(f.b,125)
>>>>>>>
=== apps/json/scan.slop
<<<<<<<
use apps.json.output.{Output,scalar}
=======
use apps.json.output.{Output,scalar,empty_text}
>>>>>>>
<<<<<<<
   if container(hit) { return Result(0,0) }
   buf_append(f.b,map_key(p.labels,k))
=======
   if container(hit) || (f.omit && empty_text(hit)) { return Result(0,0) }
   buf_append(f.b,map_key(p.labels,k))
>>>>>>>
=== apps/json/eval.slop
<<<<<<<
use apps.json.output.{Output,capture_output,publish,show,keys_of,type_name,scalar,line,member_name,separator,length,from_entries,to_entries}
=======
use apps.json.output.{Output,capture_output,aside,empty_text,publish,show,keys_of,type_name,scalar,line,member_name,separator,length,from_entries,to_entries}
>>>>>>>
<<<<<<<
 buf_push(f.b,123)
 for k in base..word_len(w) {
  let child=word_get(w,k)
  separator(f,depth+1,k>base)
  member_name(f,key_at(q,child))
  let status=eval(j,q,f,id,child+3,after(q,child),depth+1,0)
  if status==5 || status==0 {
   word_truncate(w,base)
   return status
  }
 }
 if pc!=start { line(f,depth) }
=======
 buf_push(f.b,123)
 let mut count=0
 for k in base..word_len(w) {
  let child=word_get(w,k)
  let before=buf_size(f.b)
  separator(f,depth+1,count>0)
  member_name(f,key_at(q,child))
  let member=if f.omit then aside(f) else f
  let status=eval(j,q,member,id,child+3,after(q,child),depth+1,0)
  if status==5 || status==0 {
   word_truncate(w,base)
   return status
  }
  if f.omit {
   let text=buf_take_bytes(member.b)
   if empty_text(text) {
    buf_truncate(f.b,before)
    continue
   }
   buf_append(f.b,text)
  }
  count=count+1
 }
 if count>0 { line(f,depth) }
>>>>>>>
'''

HELP = b"""usage: sjq [-crjSMesRn] [--unbuffered] [--omit-empty] [--arg NAME VALUE] [-f FILTERFILE | FILTER] [FILE ...]
bindings: --arg, --argjson, --slurpfile, --rawfile, --args, --jsonargs
paths, slices, select, map, keys, length, type, from_entries, sort, group_by, unique
arithmetic, add, min, max, floor, ceil, round, reduce, as, del, assignments and updates
tonumber, test, strings, split, join, @csv, @tsv
"""

CASES = {
    "compact objects": (("-c", "--omit-empty", "."), b'{"a":null,"b":1,"c":"","d":[],"e":{},"f":"x"}\n{"a":2}\n', b'{"b":1,"f":"x"}\n{"a":2}\n', 0),
    "the usual layout": (("--omit-empty", "."), b'{"a":1,"b":null,"c":{"d":"","e":2},"f":[]}\n', b'{\n  "a": 1,\n  "c": {\n    "e": 2\n  }\n}\n', 0),
    "zero and false stay": (("-c", "--omit-empty", "."), b'{"a":0,"b":false,"c":"0","d":" ","e":"null","f":-0.0}\n', b'{"a":0,"b":false,"c":"0","d":" ","e":"null","f":-0.0}\n', 0),
    "from the inside out": (("--omit-empty", "."), b'{"a":{"b":null,"c":{"d":[ ],"e":{ }}}}\n', b"{}\n", 0),
    "array elements stay": (("-c", "--omit-empty", "."), b'{"a":[null,"",[],{}],"b":[[]],"c":[]}\n', b'{"a":[null,"",[],{}],"b":[[]]}\n', 0),
    "objects inside arrays": (("-c", "--omit-empty", "."), b'{"a":[{"b":null}],"c":[[{"d":"","e":3}]]}\n[{"f":null},4]\n', b'{"a":[{}],"c":[[{"e":3}]]}\n[{},4]\n', 0),
    "empty results are printed": (("-c", "--omit-empty", ".a"), b'{"a":null}{"a":""}{"a":[]}{"a":{}}{"a":{"b":null}}{}\n', b'null\n""\n[]\n{}\n{}\nnull\n', 0),
    "selected members": (("-c", "--omit-empty", "{a, b, c}"), b'{"a":1,"b":2,"c":3}\n{"a":4,"b":"","c":5}\n{"a":null,"b":"","c":3}\n{"b":2}\n{"a":{"x":[]},"c":false}\n', b'{"a":1,"b":2,"c":3}\n{"a":4,"c":5}\n{"c":3}\n{"b":2}\n{"c":false}\n', 0),
    "selected members in the usual layout": (("--omit-empty", "{a, b: .b.c}"), b'{"b":{"c":5}}\n{"b":{"c":""}}\n', b'{\n  "b": 5\n}\n{}\n', 0),
    "computed members": (("-c", "--omit-empty", "{n: (.a // null), same: (.a == 1), k: (.o|keys), l: (.o|length), s: (.s + \"\")}"), b'{"o":{},"s":""}\n{"a":1,"o":{"x":null}}\n', b'{"same":false,"l":0}\n{"n":1,"same":true,"k":["x"],"l":1}\n', 0),
    "calculated numbers": (("-c", "--omit-empty", ". + {c: (.a / 100000)}, {d: (.a / 100000), e: .b, f: .a}"), b'{"a":3.0,"b":[]}\n', b'{"a":3.0,"c":3e-05}\n{"d":3e-05,"f":3.0}\n', 0),
    "nested objects made by the filter": (("--omit-empty", "{x: {y: .a, z: {w: .b}}, v: [{u: .a}]}"), b'{"b":[]}\n', b'{\n  "v": [\n    {}\n  ]\n}\n', 0),
    "entries of an object": (("-c", "--omit-empty", "to_entries"), b'{"a":null,"b":2,"c":{"d":""}}\n', b'[{"key":"a"},{"key":"b","value":2},{"key":"c"}]\n', 0),
    "an entry with an empty key": (("--omit-empty", "to_entries"), b'{"":1," ":0}\n{"":null}\n["x"]\n', b'[\n  {\n    "value": 1\n  },\n  {\n    "key": " ",\n    "value": 0\n  }\n]\n[\n  {}\n]\n[\n  {\n    "key": 0,\n    "value": "x"\n  }\n]\n', 0),
    "an object from entries": (("-c", "--omit-empty", "from_entries"), b'[{"key":"a","value":null},{"key":"b","value":[{"c":""}]},{"key":"d"},{"key":"","value":false}]\n[{"key":"a","value":{"b":[]}}]\n', b'{"b":[{}],"":false}\n{}\n', 0),
    "the filter sees every member": (("-c", "--omit-empty", "length, keys, .a == null, (.b == {}), [.[]]"), b'{"a":null,"b":{"c":null}}\n', b'2\n["a","b"]\ntrue\nfalse\n[null,{}]\n', 0),
    "strings keep every member": (("-r", "--omit-empty", "tojson, tostring, \"<\\(.)>\", {t: (.b|tojson)}"), b'{"a":null,"b":{}}\n', b'{"a":null,"b":{}}\n{"a":null,"b":{}}\n<{"a":null,"b":{}}>\n{\n  "t": "{}"\n}\n', 0),
    "the last value of a repeated key": (("-c", "--omit-empty", "."), b'{"a":1,"b":2,"a":null}\n{"a":null,"b":2,"a":1}\n{"o":{"a":1,"\\u0061":""}}\n', b'{"b":2}\n{"a":1,"b":2}\n{}\n', 0),
    "members that become empty": (("-c", "--omit-empty", "del(.a.b, .l[0]), (.c = \"\"), (.a.b |= null)"), b'{"a":{"b":1},"c":2,"l":[3]}\n', b'{"c":2}\n{"a":{"b":1},"l":[3]}\n{"c":2,"l":[3]}\n', 0),
    "sorted keys": (("-S", "--omit-empty", "., {z: .c, a: .b}"), b'{"d":4,"c":{"z":1,"y":null,"x":2},"b":null,"a":[]}\n', b'{\n  "c": {\n    "x": 2,\n    "z": 1\n  },\n  "d": 4\n}\n{\n  "z": {\n    "x": 2,\n    "z": 1\n  }\n}\n', 0),
    "slurped input": (("-cs", "--omit-empty", "., {n: length, last: (map(.b)|max), all: map(.a)}"), b'{"a":null}\n{"a":[],"b":""}\n', b'[{},{}]\n{"n":2,"all":[null,[]]}\n', 0),
    "values from arguments": (("-nc", "--omit-empty", "--argjson", "x", '{"a":null,"b":[{"c":""}]}', "--arg", "e", "", "$x, {$x, $e}"), b"", b'{"b":[{}]}\n{"x":{"b":[{}]}}\n', 0),
    "exit status": (("-ce", "--omit-empty", "."), b'null\n{"a":null}\n', b"null\n{}\n", 0),
    "joined output after the filter": (("-j", ".[]", "--omit-empty"), b'["",{"a":""},{"a":"x","b":null}]\n', b'{}{\n  "a": "x"\n}', 0),
    "an error after some results": (("-c", "--omit-empty", ".[] | {a, b: (.b + 1)}"), b'[{"a":"","b":1},{"b":null},{"b":"x"}]\n', b'{"b":2}\n{"b":1}\n', 5),
    "many levels": (("-c", "--omit-empty", ".", "--unbuffered"), b'{"a":' * 80 + b"[]" + b"}" * 80 + b"\n", b"{}\n", 0),
    "help": (("--help",), b"", HELP, 0),
}

KEPT = {
    "compact objects": (("-c", "."), b'{"a": null, "b": [ ], "c": { }, "d": ""}\n'),
    "the usual layout": ((".",), b'{"a":null,"b":[],"c":{"d":{},"e":""}}\n'),
    "selected members": (("-c", "{a, b: .b.c}"), b'{"a":null,"b":{"c":""}}\n{}\n'),
    "selected members in the usual layout": (("{a, b}",), b'{"a":[],"b":{}}\n{"a":""}\n'),
    "no members": (("-c", "{}, {a: {}}"), b"null\n"),
    "computed members": (("{a: (.a // null), b: (.a|length), c: [.a], d: {e: .a}}",), b"{}\n"),
    "entries of an object": (("-c", "to_entries"), b'{"a":null,"":{}}\n'),
    "entries of an array": (("to_entries",), b"[null,[]]\n"),
    "an object from entries": (("from_entries",), b'[{"key":"a"},{"key":"b","value":{}},{"key":"a","value":""}]\n[]\n'),
    "sorted entries": (("-cS", "from_entries"), b'[{"key":"b","value":null},{"key":"a","value":[]}]\n'),
    "keys": (("-c", "keys, keys_unsorted, length"), b'{"b":null,"a":{},"":[]}\n[null,"",{}]\n'),
    "deleted members": (("-c", "del(.a), del(.b.c), del(.l[0]), ."), b'{"a":null,"b":{"c":null},"l":[null,null]}\n'),
    "a repeated key": (("-c", "."), b'{"a":1,"b":null,"a":null}\n'),
    "sorted keys": (("-cS", "., {b, a}"), b'{"b":{"d":null,"c":""},"a":null}\n'),
    "strings": (("-r", "tojson, \"\\(.)\", (.a|tostring)"), b'{"a":null,"b":{}}\n'),
    "slurped input": (("-cs", "{n: length, last: (map(.b)|max), all: map(.a)}"), b'{"a":null}\n{"a":[],"b":null}\n'),
    "exit status of null": (("-e", ".a"), b'{"a":null}\n'),
    "exit status of a made object": (("-ce", "{a}"), b'{"a":null}\n'),
    "an optional field that yields nothing": (("-c", "{a: .a.b?, c: .c}"), b'{"a":1,"c":null}\n{"a":{"b":null}}\n'),
    "an array of objects": (("-c", "[.[] | {a, b: (.b == null)}], map({a})"), b'[{"a":null},{"a":1,"b":2}]\n'),
    "updates": (("-c", ".a = null, (.b.c |= \"\"), (. * {b: {d: null}})"), b'{"a":1,"b":{"c":2}}\n'),
    "objects between zero bytes": (("-c", "--raw-output0", "."), b'{"a":null}\n""\n'),
    "an unknown option": (("--omit-null", "."), b'{"a":null}\n'),
    "an unknown letter": (("-co", "."), b'{"a":null}\n'),
}
