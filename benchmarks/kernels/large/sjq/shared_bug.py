"""Find out why filters with more than one variable go wrong in sjq."""

TASK = """
Filters with two or more variables can print wrong results or fail. With one variable, they always work.

- With `-c`, `.n as $n | .m as $m | [$n, $m]` turns `{"n":1.25e2,"m":2}` into `[1.25e2,2]`. It should be `[125,2]`, which is what `[.n, .m]` prints. Two function parameters, as in `def pair($a; $b):`, have the same problem.
- With `-s`, `. as $all | .[] as $x | $x + ($all|length)` prints no result and exits with status 5. For the input `1 2`, it should print 3 and 4. A `reduce` after `. as $all |` fails too.
- A filter passed to a function can read the wrong variable. For `{"a":3}`, `def f(g): 10 as $k | g + $k; f(.a as $v | $v)` prints 20. It should be 13.

Other filters go wrong for the same reasons. As in jq, a variable keeps its value and prints the same way, however many others there are. A name always refers to the innermost variable with that name around the place where it's written.
"""

PLANTED = r'''
=== apps/json/eval.slop
<<<<<<<
   append_node(b,previous.data,local_id(previous,k+1))
   buf_push(b,44)
  }
  append_node(b,j,id)
  buf_push(b,93)
=======
   buf_append(b,value(previous.data,local_id(previous,k+1)))
   buf_push(b,44)
  }
  buf_append(b,value(j,id))
  buf_push(b,93)
>>>>>>>
=== apps/json/query.slop
<<<<<<<
// The call frame saves the caller's definitions, parameters and bindings,
// followed by the source range of each argument. Compile a filter where
// the body uses it so its input is the current value at that point.
=======
// The call frame saves the caller's definitions, parameters, bindings and
// binding level, followed by the source range of each argument. Compile a
// filter where the body uses it so its input is the current value there.
>>>>>>>
<<<<<<<
 let caller=context(q,word_get(w,p+1),word_get(w,p+2),word_get(w,p+3),q.level,false)
 let arg0=p+4+index*2
=======
 let caller=context(q,word_get(w,p+1),word_get(w,p+2),word_get(w,p+3),word_get(w,p+4),false)
 let arg0=p+5+index*2
>>>>>>>
<<<<<<<
 word_push(w,q.locals)
 let mut i=start
=======
 word_push(w,q.locals)
 word_push(w,q.level)
 let mut i=start
>>>>>>>
<<<<<<<
 let d=find_def(q,name,(word_len(w)-frame-4)/2)
=======
 let d=find_def(q,name,(word_len(w)-frame-5)/2)
>>>>>>>
'''

SOLUTION = r'''
=== apps/json/eval.slop
<<<<<<<
   buf_append(b,value(previous.data,local_id(previous,k+1)))
=======
   append_node(b,previous.data,local_id(previous,k+1))
>>>>>>>
<<<<<<<
  buf_append(b,value(j,id))
  buf_push(b,93)
=======
  append_node(b,j,id)
  buf_push(b,93)
>>>>>>>
=== apps/json/query.slop
<<<<<<<
// The call frame saves the caller's definitions, parameters, bindings and
// binding level, followed by the source range of each argument. Compile a
// filter where the body uses it so its input is the current value there.
=======
// The call frame saves the caller's definitions, parameters and bindings,
// followed by the source range of each argument. Compile a filter where
// the body uses it so its input is the current value at that point. Its own
// bindings come after those of the body.
>>>>>>>
<<<<<<<
 let caller=context(q,word_get(w,p+1),word_get(w,p+2),word_get(w,p+3),word_get(w,p+4),false)
 let arg0=p+5+index*2
=======
 let caller=context(q,word_get(w,p+1),word_get(w,p+2),word_get(w,p+3),q.level,false)
 let arg0=p+4+index*2
>>>>>>>
<<<<<<<
 word_push(w,q.locals)
 word_push(w,q.level)
 let mut i=start
=======
 word_push(w,q.locals)
 let mut i=start
>>>>>>>
<<<<<<<
 let d=find_def(q,name,(word_len(w)-frame-5)/2)
=======
 let d=find_def(q,name,(word_len(w)-frame-4)/2)
>>>>>>>
'''

CASES = {
    "two variables print like the fields": (("-c", ".n as $n | .m as $m | [$n, $m]"), b'{"n":1.25e2,"m":2}\n', b"[125,2]\n", 0),
    "two parameters print like the fields": (("-c", "def pair($a; $b): [$a, $b]; pair(.n; .m)"), b'{"n":1.25e2,"m":2}\n', b"[125,2]\n", 0),
    "the whole input next to each item": (("-s", ". as $all | .[] as $x | $x + ($all|length)"), b"1 2\n", b"3\n4\n", 0),
    "a reduce after the whole input": (("-s", ". as $all | reduce .[] as $x (0; . + $x * ($all|length))"), b"1 2 3\n", b"18\n", 0),
    "a passed filter with its own variable": (("def f(g): 10 as $k | g + $k; f(.a as $v | $v)",), b'{"a":3}\n', b"13\n", 0),
    "a passed filter next to a parameter": (("def f($n; g): g + $n; f(5; .a as $v | $v * 2)",), b'{"a":3}\n', b"11\n", 0),
    "a second parameter with its own variable": (("-c", "def f($n; $m): [$n, $m]; f(.a; .b as $v | $v * 2)"), b'{"a":3,"b":4}\n', b"[3,8]\n", 0),
    "a passed filter with two variables": (("-c", "def f(g): 10 as $k | g; f(.a as $v | .b as $w | [$v, $w])"), b'{"a":3,"b":4}\n', b"[3,4]\n", 0),
    "the same name inside and outside a function": (("-c", "def f(g): 10 as $v | [$v, g]; 7 as $v | f(.a as $v | $v)"), b'{"a":3}\n', b"[10,3]\n", 0),
    "a passed filter that also reads an outer variable": (("def f(g): 10 as $k | g; 7 as $z | f(.a as $v | $v * $z)",), b'{"a":3}\n', b"21\n", 0),
    "a passed filter inside a reduce step": (("def f(g): reduce (1, 2) as $x (0; . + $x + g); f(5 as $v | $v)",), b"null\n", b"13\n", 0),
    "a function that passes its filter on": (("-c", "def h(k): 2 as $y | [$y, k]; def f(g): 1 as $x | h($x, g); f(.a as $v | $v)"), b'{"a":3}\n', b"[2,1,3]\n", 0),
    "a passed filter with a reduce": (("def f(g): 10 as $k | g; f(reduce .[] as $v (0; . + $v))",), b"[3,4]\n", b"7\n", 0),
    "a passed filter inside isempty": (("def f(g): isempty(.a[] as $x | select(g)); f(.a as $v | $v == [3,4])",), b'{"a":[3,4]}\n', b"false\n", 0),
    "an object with a decimal and an exponent": (("-c", ". as $o | .k as $k | {k: $k, o: $o}"), b'{"k":"x","v":[0.5E+1,-2.50e1]}\n', b'{"k":"x","o":{"k":"x","v":[5,-25.0]}}\n', 0),
    "a small number in a string": ((". as $o | .m as $m | \"\\($o.n) and \\($m)\"",), b'{"n":0.00000012,"m":3e2}\n', b'"1.2E-7 and 3E+2"\n', 0),
    "a key from a second variable": ((".a as $a | .k as $k | $a[$k]",), b'{"k":"b","a":{"b":31.4e1}}\n', b"314\n", 0),
    "three variables": (("-c", ".[0] as $a | .[1] as $b | .[2] as $c | [$c, $b, $a]"), b"[1.5e1,2.5e1,3.5e1]\n", b"[35,25,15]\n", 0),
    "an outer number inside a reduce": (("-c", ".n as $n | reduce .a[] as $x ([]; . + [$x, $n])"), b'{"n":1.25e2,"a":[1,1.5e1]}\n', b"[1,125,15,125]\n", 0),
    "the whole input as the second variable": (("-cs", "length as $n | . as $all | [$n, $all]"), b"[1] 2.5e1\n", b"[2,[[1],25]]\n", 0),
    "two parameters with the whole input": (("-cs", "def f($all; $x): $all[$x]; f(.; 1)"), b'{"a":1}\n{"a":2}\n', b'{"a":2}\n', 0),
    "isempty with the whole input": (("-s", "isempty(. as $all | .[] as $x | $all[] | select($x > 2))"), b"1 2\n", b"true\n", 0),
    "an empty slurped input": (("-cs", ". as $all | 1 as $x | [$all, $x]"), b"", b"[[],1]\n", 0),
    "a row for each of several inputs": (("-r", ".n as $n | .m as $m | [$n, $m] | @csv"), b'{"n":1.25e2,"m":"a"}\n{"n":2,"m":7.5e1}\n', b'125,"a"\n2,75\n', 0),
}

KEPT = {
    "one variable": (("-c", ".n as $n | [$n, .m]"), b'{"n":1.25e2,"m":2}\n'),
    "one variable with the whole input": (("-cs", ". as $all | [$all, ($all|length)]"), b"1 2.5e1\n"),
    "two plain variables": (("-c", ".a as $a | .b as $b | {b: $b, a: $a}"), b'{"a":"x\\u00e9","b":[true,null,{"c":-1.50}]}\n'),
    "a computed small number": (("-c", "(.a / 100000) as $x | 1 as $y | [$x, $y]"), b'{"a":3}\n'),
    "a computed large number": (("(.a * 1000000) as $x | 1 as $y | $x",), b'{"a":1e15}\n'),
    "a computed number passed to a function": (("-c", "def f($a; $b): [$a, $b, ($a|tojson)]; f(.a / 100000; .a)"), b'{"a":3}\n'),
    "many digits": ((".a as $a | .b as $b | $a",), b'{"a":12345678901234567890.1234567890,"b":1}\n'),
    "an inner variable hides an outer one": (("-c", "1 as $x | (2 as $x | $x) as $y | [$x, $y]"), b"null\n"),
    "every pair": (("-c", ".[] as $x | .[] as $y | select($x < $y) | [$x, $y]"), b"[1,2,3]\n"),
    "a passed filter without a variable": (("def f(g): 10 as $k | g + $k; f(.a)",), b'{"a":3}\n'),
    "a passed outer variable": (("def f(g): 10 as $v | g + $v; .a as $v | f($v)",), b'{"a":3}\n'),
    "a passed filter with a variable alone": (("def f(g): g + g; f(.a as $v | $v * 2)",), b'{"a":3}\n'),
    "a passed stream": (("-c", "def f(g): [g as $x | $x + 1]; f(.a, .b)"), b'{"a":3,"b":4}\n'),
    "a parameter that hides an outer variable": (("-c", "def f($n): [$n]; 1 as $n | f(2) + [$n]"), b"null\n"),
    "a function with several arities": (("-c", "def f: 1; def f(g): g + 1; def f(g; $n): g + $n; [f, f(2), f(3; 4)]"), b"null\n"),
    "a stream passed to a parameter": (("-c", "def f($a; $b): [$a, $b]; f(.[]; 0, 1)"), b"[1,2]\n"),
    "a variable from the command line": (("-c", "--argjson", "limit", "1.25e2", ".a as $a | $limit as $b | [$a < $b, $limit]"), b'{"a":3}\n'),
    "a command-line variable hidden by a local one": (("--arg", "x", "outside", "def f(g): g; 1 as $x | f($x)"), b"null\n"),
    "a reduce inside another": (("reduce .[] as $row (0; . + reduce $row[] as $x (0; . + $x))",), b"[[1,2],[3]]\n"),
    "a variable that isn't defined": ((".a as $a | $b",), b'{"a":1}\n'),
    "a variable of the function isn't visible outside": (("def f(g): 1 as $k | g; f($k)",), b"null\n"),
    "a wrong number of arguments": (("def f(g; h): g; f(1)",), b"null\n"),
    "isempty with nested variables": (("isempty(.[] as $x | .[] as $y | select($x + $y > 5))",), b"[1,2,3]\n"),
    "isempty with a variable inside a source": (("isempty((.a as $v | $v * 2) as $x | 1 as $y | select($x + $y == 7))",), b'{"a":3}\n{"a":6}\n'),
    "an error with two variables": ((".a as $a | .b as $b | $a + $b",), b'{"a":1,"b":2}\n{"a":1,"b":"x"}\n'),
}
