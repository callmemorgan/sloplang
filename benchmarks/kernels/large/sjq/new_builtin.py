"""Add foreach, which outputs every state of a running computation."""

TASK = """
Please add `foreach` to the filter language:

    foreach SOURCE as $x (INIT; UPDATE)
    foreach SOURCE as $x (INIT; UPDATE; EXTRACT)

It works like `reduce`, but it outputs the new state after each item, not just the last one. With EXTRACT, it outputs all results of EXTRACT instead, however many there are. EXTRACT gets the new state as input and can use `$x`, but doesn't change the state.

SOURCE, INIT and UPDATE accept what they accept in `reduce`, and a state has the same size limit. When UPDATE has no result, the state becomes `null` and nothing is output for that item. When INIT has no result, nothing is output at all.

`foreach` is allowed wherever a filter can have several results, such as inside `[...]`, before a pipe or on the left of an operator like `*`. Where only one result is allowed, as in an object member, it is an unsupported filter (exit status 3), just like `.[]`. An error in any part stops the program as usual, but the results before it are still printed.
"""

SOLUTION = r"""
=== apps/json/query.slop
<<<<<<<
// 89      isempty, whose argument may produce a stream.
=======
// 89      isempty, whose argument may produce a stream.
// 90      foreach. Its operand leads to the part that makes the results.
>>>>>>>
<<<<<<<
 if name=="reduce" { return reduction(q,i,depth) }
=======
 if name=="reduce" { return reduction(q,i,depth,63) }
 if name=="foreach" { return if many then reduction(q,i,depth,90) else 0 }
>>>>>>>
<<<<<<<
  if op==4 || op==39 || (code>140 && op!=73) { return true }
=======
  if op==4 || op==39 || op==90 || (code>140 && op!=73) { return true }
>>>>>>>
<<<<<<<
fn reduction(q:Builder,start depth:usize)->usize = {
 let s=q.src
 let pc=instruction(q,63,0)
=======
// Without a third part, foreach leaves an empty filter for the results.
// That is the identity, so it outputs the state itself.
fn reduction(q:Builder,start depth op:usize)->usize = {
 let s=q.src
 let pc=instruction(q,op,0)
>>>>>>>
<<<<<<<
 i=chain(nested,gap(s,i+1),depth+1,false,true)
 word_truncate(q.arena,nested.locals)
=======
 i=chain(nested,gap(s,i+1),depth+1,false,true)
 if op==90 {
  word_set(q.code,pc+2,word_len(q.code)-pc)
  if i!=0 && i<s.len && s[i]==59 { i=chain(nested,gap(s,i+1),depth+1,true,true) }
 }
 word_truncate(q.arena,nested.locals)
>>>>>>>
=== apps/json/eval.slop
<<<<<<<
  else if op==49 then { return branch(j,q,f,id,pc+3,next,stop,depth,mark) }
=======
  else if op==49 then { return branch(j,q,f,id,pc+3,next,stop,depth,mark) }
  else if op==90 then {
   let tmp=capture_output(buffer(),false,10)
   let status=each_state(j,q,tmp,id,pc,next)
   return drained(status,tmp.b,q,f,next,stop,depth,mark)
  }
>>>>>>>
<<<<<<<
  if !reduce_step(q,data,i,cache,slot,update,stop) { return Operand("",5) }
=======
  if reduce_step(q,data,i,cache,slot,update,stop)==5 { return Operand("",5) }
>>>>>>>
<<<<<<<
// iteration, including nested projections, is freed before the next step.
fn reduce_step(q:Query,j:Json,id:usize,cache:Json,slot:Strings,update stop:usize)->Bool = {
 scratch {
  let current=text_get(slot,0)
  let acc=Json(current,cache.tape,cache.scratch)
  if next_rendered(acc,0)!=current.len { return false }
  let nested=bound(q,j,id)
  if nested.scope.level==0 { return false }
  let result=resolve(acc,nested,1,update,stop)
  if result.status==5 || result.text.len>67108864 { return false }
  text_set(slot,0,if result.status==0 then "null" else result.text)
 }
 true
}
=======
// iteration, including nested projections, is freed before the next step.
// Return the status of the update, which is 0 if it had no result.
fn reduce_step(q:Query,j:Json,id:usize,cache:Json,slot:Strings,update stop:usize)->usize = {
 let mut status=0
 scratch {
  let current=text_get(slot,0)
  let acc=Json(current,cache.tape,cache.scratch)
  if next_rendered(acc,0)!=current.len { return 5 }
  let nested=bound(q,j,id)
  if nested.scope.level==0 { return 5 }
  let result=resolve(acc,nested,1,update,stop)
  if result.status==5 || result.text.len>67108864 { return 5 }
  text_set(slot,0,if result.status==0 then "null" else result.text)
  status=result.status
 }
 status
}

// Unlike reduce, foreach outputs results along the way. The items before an
// error in the source still count, so read the source as separate rows.
// Status 5 is an error in any part. The caller reads all results either way.
fn each_state(j:Json,q:Query,f:Output,id pc stop:usize)->usize = {
 let initial=after(q,pc+3)
 let update=after(q,initial)
 let results=pc+word_get(q.code,pc+2)
 let current=resolve(j,q,id,initial+3,update)
 if current.status==0 || current.status==5 { return current.status }
 if current.text.len>67108864 { return 5 }
 let slot=strings()
 text_set(slot,0,current.text)
 let tmp=capture_output(buffer(),false,10)
 let status=eval(j,q,tmp,id,pc+6,initial,0,0)
 let rows=json(buf_take_bytes(tmp.b))
 let cache=json("")
 let mut i=0
 while i<rows.src.len decreases rows.src.len-i {
  let end=next_rendered(rows,i)
  if end==0 { return 5 }
  let step=reduce_step(q,rows,1,cache,slot,update,results)
  if step==5 { return 5 }
  if step!=0 {
   scratch {
    let text=text_get(slot,0)
    let state=Json(text,cache.tape,cache.scratch)
    if next_rendered(state,0)!=text.len { return 5 }
    if eval(state,bound(q,rows,1),f,1,results,stop,0,0)==5 { return 5 }
   }
  }
  i=skip_space(rows.src,end)
 }
 status
}
>>>>>>>
"""

CASES = {
    "a running total": (("-c", "foreach .[] as $x (0; . + $x)"), b"[1,2,3]\n[]\n[5]", b"1\n3\n6\n5\n", 0),
    "a third part": (("foreach .[] as $r (0; . + $r.n; {id: $r.id, total: .})",), b'[{"id":"a","n":2},{"id":"b","n":5}]',
                     b'{\n  "id": "a",\n  "total": 2\n}\n{\n  "id": "b",\n  "total": 7\n}\n', 0),
    "collected": (("[foreach .[] as $x (0; . + $x)]",), b"[1,2]", b"[\n  1,\n  3\n]\n", 0),
    "several results per item": (("-c", "foreach .[] as $x (0; . + $x; ., [$x, .])"), b"[1,2]", b"1\n[1,1]\n3\n[2,3]\n", 0),
    "some items without a result": (("-c", "[foreach .[] as $x (0; . + $x; select(. % 2 == 0))]"), b"[1,3,2,5,1]", b"[4,6,12]\n", 0),
    "before a pipe and a comma": (("-c", "0, foreach .[] as $x (0; . + $x), 7 | [.]"), b"[1,2]", b"[0]\n[1]\n[3]\n[7]\n", 0),
    "left of an operator": (("-c", "foreach .[] as $x (0; . + $x) * 10"), b"[1,2]", b"10\n30\n", 0),
    "left of a comparison": (("-c", "[(foreach .[] as $x (0; . + $x; .)) > 2]"), b"[1,2,3]", b"[false,true,true]\n", 0),
    "one item left of an operator": (("-c", "[foreach .[] as $x (1; . + $x; ., $x) - 1]"), b"[4]", b"[4,3]\n", 0),
    "source of a reduction": (("-c", "reduce foreach .[] as $x (0; . + $x) as $t (0; . + $t)"), b"[1,2,3]", b"10\n", 0),
    "nested with outer variables": (("-c", "[.[] as $k | foreach (1, 2) as $x (0; . + $x * $k; foreach (., $k) as $y (0; . + $y; [$k, $x, $y, .]))]"), b"[3,4]",
                                    b"[[3,1,3,3],[3,1,3,6],[3,2,9,9],[3,2,3,12],[4,1,4,4],[4,1,4,8],[4,2,12,12],[4,2,4,16]]\n", 0),
    "variable for each result": (("-c", "foreach .[] as $x (0; . + $x; $x, .) as $y | $y * 2"), b"[1,2]", b"2\n2\n4\n6\n", 0),
    "an update without a result": (("-c", "foreach .[] as $x (10; if $x == 2 then $x.a? else . + $x end; [$x, .])"), b"[1,2,3]", b"[1,11]\n[3,3]\n", 0),
    "a last update without a result": (("-c", "foreach .[] as $x (10; if $x == 3 then $x.a? else . + $x end)"), b"[1,2,3]", b"11\n13\n", 0),
    "a start without a result": (("-c", "foreach .[] as $x (.a?; . + $x)"), b"[1,2,3]", b"", 0),
    "null and false are states too": (("-ce", "foreach .[] as $x (0; $x)"), b"[1,null,false]", b"1\nnull\nfalse\n", 1),
    "exit status without a result": (("-e", "foreach .[] as $x (0; $x; empty)"), b"[1]", b"", 4),
    "source numbers keep their digits": (("-c", "[foreach .[] as $x (0; . + $x; [$x, .])]"), b"[1.10,2.50]", b"[[1.10,1.1],[2.50,3.6]]\n", 0),
    "calculated numbers": (("-c", "[foreach (.[] / 100000) as $x (0; . + $x; ., $x)]"), b"[3,5]", b"[3e-05,3e-05,8e-05,5e-05]\n", 0),
    "an error in an update": (("-c", "foreach .[] as $x (0; . + $x)"), b'[1,2,"x",4]', b"1\n3\n", 5),
    "an error in the source": (("-c", "foreach (.[] | tonumber) as $x (0; . + $x)"), b'["1","2","x","4"]', b"1\n3\n", 5),
    "an error in the third part": (("-c", "foreach .[] as $x (0; . + 1; ., ($x | tonumber))"), b'["1","x"]', b"1\n1\n2\n", 5),
    "isempty stops at the first result": (("-c", "isempty(foreach (.[] | tonumber) as $x (0; . + $x))"), b'["1","x"]\n["1"]\n[]', b"false\nfalse\ntrue\n", 0),
    "all inputs together": (("-sc", "foreach .[] as $x (0; . + $x.n; {n: $x.n, sum: .})"), b'{"n":1}{"n":2}', b'{"n":1,"sum":1}\n{"n":2,"sum":3}\n', 0),
    "inside a definition": (("-c", "def running(f): foreach f as $x (0; . + $x); [running(.[].n)], [running(.[].m)]"), b'[{"n":1,"m":4},{"n":2,"m":5}]', b"[1,3]\n[4,9]\n", 0),
    "raw text": (("-r", r'foreach split(" ")[] as $w (""; . + $w; "\($w):\(length)")'), b'"ab c de"', b"ab:2\nc:3\nde:5\n", 0),
    "an object member takes one result": (("-c", "{a: foreach .[] as $x (0; . + $x)}"), b"[1]", b"", 3),
    "a right side takes one result": (("-c", "1 + foreach .[] as $x (0; . + $x)"), b"[1]", b"", 3),
    "a state over the size limit": (("-nc", 'foreach (1, 2) as $x ("a"; if $x == 1 then . * 40000000 else [., .] end; length)'), b"", b"40000000\n", 5),
    "a start over the size limit": (("-nc", 'foreach 1 as $x ("a" * 40000000 | [., .]; 0)'), b"", b"", 5),
}

KEPT = {
    "a reduction": (("-c", "reduce .[] as $x (0; . + $x)"), b"[1,2,3]\n[]"),
    "a reduction in a member": (("-c", "{sum: reduce .[] as $x (0; . + $x), n: length}"), b"[1,2,3]"),
    "a reduction right of an operator": (("-c", "1 + reduce .[] as $x (0; . + $x)"), b"[1,2,3]"),
    "a reduction left of an operator": (("-c", "reduce .[] as $x (0; . + $x) * 2"), b"[1,2,3]"),
    "a reduction takes no third part": (("-c", "reduce .[] as $x (0; . + $x; .)"), b"[1,2,3]"),
    "a reduced state without a result": (("-c", "reduce .[] as $x (5; if $x == 2 then $x.a? else . + $x end)"), b"[1,2,3]\n[1,2]"),
    "a reduction that can't start": (("-c", "reduce .[] as $x (.a?; . + $x)"), b"[1,2,3]"),
    "an error in the source of a reduction": (("-c", "reduce (.[] | tonumber) as $x (0; . + $x)"), b'["1","x"]'),
    "an error in a reduced state": (("-c", "0, reduce .[] as $x (0; . + $x)"), b'[1,"x"]'),
    "a reduction with a comma inside": (("-c", "reduce .[] as $x (0; ., 1)"), b"[1]"),
    "nested reductions": (("-c", "reduce .[] as $x (0; reduce $x[] as $y (.; . + $y))"), b"[[1,2],[3]]"),
    "a reduction over members": (("-c", "reduce .[] as $x ([]; . + [$x])"), b'{"a":1,"b":2.50,"a":3}'),
    "a reduced state over the size limit": (("-nc", 'reduce (1, 2) as $x ("a"; if $x == 1 then . * 40000000 else [., .] end) | length'), b""),
    "a key with that name": (("-c", ".foreach, {foreach}, {foreach: 1}"), b'{"foreach":[1]}'),
    "a variable with that name": (("-c", ". as $foreach | $foreach[0]"), b"[1,2]"),
    "a member with several results": (("-c", "{a: .[]}"), b"[1]"),
    "several results left of an operator": (("-c", "[.[] * 10], [(.[], 5) > 2]"), b"[1,2,3]"),
    "one result left of an operator": (("-c", "[.[0] + 1], ([.[] | . + 1] == [2,3,4])"), b"[1,2,3]"),
    "several bindings": (("-c", "[.[] as $x | (1, 2) as $y | $x * $y]"), b"[1,2,3]"),
    "an error after some results": (("-c", ".[] | tonumber"), b'["1","2","x","4"]'),
    "isempty with an error": (("-c", "isempty(.[] | tonumber)"), b'["1","x"]\n[]\n["x"]'),
    "a conditional with several results": (("-c", "[if length > 1 then .[] else 0 end * 2]"), b"[1,2]\n[1]"),
}
