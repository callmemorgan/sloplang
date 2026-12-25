"""Leave out the zeros at the end of a number's fraction, however it is printed."""

TASK = """
Two exports of the same data often differ only in `2.50` and `2.5`, and that makes our diffs noisy. Please change how numbers print. Where a number prints with zeros at the end of its fraction today, leave those zeros out. If no digit is left after the point, leave out the point too. So `2.50` becomes `2.5`, `10.0` becomes `10`, `-0.00` becomes `-0` and `1.50E+300` becomes `1.5E+300`.

Nothing else about the printed form changes. In particular, zeros before the point stay, and the choice between plain and scientific notation is the same as today.

The rule holds for every number, whether it comes from the input, from an argument or from the filter itself, and with every output option. It also holds wherever a number turns into text, as in `tostring`, `tojson`, `@csv`, `join` or a string interpolation. Strings that merely look like numbers stay as they are. Comparisons and calculations work as before.
"""

SOLUTION = r"""
=== apps/json/numbers.slop
<<<<<<<
// Does a source number already have its display spelling? An exponent has
// the only bytes in a number that sort after the digits.
pub fn plain_number(s:Bytes)->Bool = {
 for i in 0..s.len {
  if s[i]>57 { return false }
 }
 !starts_with(s,0,"0.000000") && !starts_with(s,0,"-0.000000")
}
=======
// Does a source number already have its display spelling? An exponent has
// the only bytes in a number that sort after the digits.
pub fn plain_number(s:Bytes)->Bool = {
 for i in 0..s.len {
  if s[i]>57 { return false }
 }
 if s[s.len-1]==48 && contains(s,46) { return false }
 !starts_with(s,0,"0.000000") && !starts_with(s,0,"-0.000000")
}
>>>>>>>
<<<<<<<
  let bias=1100000000
  if d.power+1>bias+d.n || d.power<bias-6 then {
   buf_push(b,digit(d,0))
   if d.n>1 { buf_push(b,46) }
   for i in 1..d.n { buf_push(b,digit(d,i)) }
=======
  let bias=1100000000
  let scientific=d.power+1>bias+d.n || d.power<bias-6
  // All digits choose the notation, but zeros that end the fraction are
  // not printed. A zero such as 0.00 has no other digit after its point.
  let whole=if scientific then 1 else if d.power<bias then 0 else d.power-bias+1
  let mut n=d.n
  while n>whole && digit(d,n-1)==48 decreases n { n=n-1 }
  if n==0 then { buf_push(b,48) }
  else if scientific then {
   buf_push(b,digit(d,0))
   if n>1 { buf_push(b,46) }
   for i in 1..n { buf_push(b,digit(d,i)) }
>>>>>>>
<<<<<<<
   for i in 0..d.n {
    if bias+i==d.power+1 && d.power>=bias { buf_push(b,46) }
=======
   for i in 0..n {
    if bias+i==d.power+1 && d.power>=bias { buf_push(b,46) }
>>>>>>>
=== apps/json/scan.slop
<<<<<<<
use apps.json.output.{Output,scalar}
=======
use apps.json.numbers.{plain_number,put_number}
use apps.json.output.{Output,scalar}
>>>>>>>
<<<<<<<
// on duplicate keys, uncommon numeric forms or a possible syntax error.
=======
// on duplicate keys or a possible syntax error.
>>>>>>>
<<<<<<<
 if (s[i]>=48 && s[i]<=57) || s[i]==45 {
  if find_any(s[i..end],0,"eE")!=end-i || starts_with(s,i,"0.000000") ||
     starts_with(s,i,"-0.000000") { return 0 }
 }
 end
=======
 if ((s[i]>=48 && s[i]<=57) || s[i]==45) && !plain_number(s[i..end]) {
  buf_append(b,s[word_get(marks,0)..i])
  put_number(b,s[i..end])
  word_set(marks,0,end)
 }
 end
>>>>>>>
"""

CASES = {
    "a price": ((".",), b'{"price":2.50,"count":10}', b'{\n  "price": 2.5,\n  "count": 10\n}\n', 0),
    "compact rows": (("-c", "."), b'{"id":100,"price":2.50}\n{ "id": 200, "price": 10.0, "note": "2.50" }\n', b'{"id":100,"price":2.5}\n{"id":200,"price":10,"note":"2.50"}\n', 0),
    "one field": ((".price",), b'{"price":2.50}\n{"price":10.00}\n{"price":0.05}', b"2.5\n10\n0.05\n", 0),
    "a projection": (("-c", "select(.n >= 1.0) | {n, id}"), b'{"n":1.00,"id":7.0}\n{"n":0.90,"id":8}', b'{"n":1,"id":7}\n', 0),
    "one compact number": (("-c", "."), b"12.3400", b"12.34\n", 0),
    "zeros": (("-c", "."), b"[0.0,-0.00,0.000000,-0.0,0,0.10,-3.0]", b"[0,-0,0,-0,0,0.1,-3]\n", 0),
    "zeros in an indented array": ((".",), b"[0.00,-0.0,0.0000010]", b"[\n  0,\n  -0,\n  0.000001\n]\n", 0),
    "scientific notation": (("-c", "."), b"[1.50e300,-2.00E-9,1.0e2,0.00000010]", b"[1.5E+300,-2E-9,1E+2,1E-7]\n", 0),
    "zeros that only the notation puts after the point": (("-c", "."), b"[10e5,120e10,1200e-9]", b"[1E+6,1.2E+12,0.0000012]\n", 0),
    "zeros that an exponent moves": (("-c", ".[]"), b"[1.0e1,1.500e1,12.000e3,100e-1,1000e-2]", b"10\n15\n12000\n10\n10\n", 0),
    "text": (("-r", "[tostring, tojson, @text, @html, \"<\\(.)>\"] | join(\" \")"), b"2.50", b"2.5 2.5 2.5 2.5 <2.5>\n", 0),
    "nested text": (("-r", "tojson, \"\\(.a)\""), b'{"a":[1.0,"1.0"]}', b'{"a":[1,"1.0"]}\n[1,"1.0"]\n', 0),
    "rows": (("-r", "@csv, @tsv, join(\" \")"), b'[2.50,"2.50",10.0,1.0e1,20]', b'2.5,"2.50",10,10,20\n2.5\t2.50\t10\t10\t20\n2.5 2.50 10 10 20\n', 0),
    "arguments": (("-nc", "--argjson", "x", "[1.0,20]", "--arg", "y", "1.0", "$x, $y, $ARGS.positional", "--jsonargs", "7.10", "80"), b"", b'[1,20]\n"1.0"\n[7.1,80]\n', 0),
    "numbers in the filter": (("-nc", "3.00, [1.10, .50, -4.0], {a: 1.50e20}, -(2.0)"), b"", b'3\n[1.1,0.5,-4]\n{"a":1.5E+20}\n-2\n', 0),
    "numbers read from text": (("-c", "[.[] | tonumber], (.[0] | fromjson)"), b'["2.50","+003.0","7.",".10"]', b"[2.5,3,7,0.1]\n2.5\n", 0),
    "smallest and largest": (("-sc", "min, max, [length]"), b"3 1.0 9.90", b"1\n9.9\n[3]\n", 0),
    "largest field": (("-s", "map(.n) | max"), b'{"n":3}{"n":7.50}', b"7.5\n", 0),
    "a sum of one number": (("-sc", "[add, (map(select(. > 2)) | add)]"), b"2.0 4.0", b"[6,4]\n", 0),
    "sorted and grouped": (("-c", "sort, unique, group_by(.)"), b"[2.0,1.50,2,1.5]", b"[1.5,1.5,2,2]\n[1.5,2]\n[[1.5,1.5],[2,2]]\n", 0),
    "an assignment": (("-c", ".a = 1.0 | .b[1] |= ."), b'{"a":0,"b":[5.50,6.0],"c":7.70}', b'{"a":1,"b":[5.5,6],"c":7.7}\n', 0),
    "variables and reductions": (("-c", ".[0] as $x | [$x, -$x], (reduce .[] as $y (null; $y))"), b"[1.0,2.20]", b"[1,-1]\n2.2\n", 0),
    "pairs": (("-c", "to_entries, del(.a), .a"), b'{"a":1.0,"b":[2.0]}', b'[{"key":"a","value":1},{"key":"b","value":[2]}]\n{"b":[2]}\n1\n', 0),
    "sorted keys in slurped input": (("-csS", "."), b'{"b":1.0,"a":2.50} 0.0', b'[{"a":2.5,"b":1},0]\n', 0),
    "without line breaks": (("-j", ".[]"), b'[1.0,"1.0",2.50]', b"11.02.5", 0),
}

KEPT = {
    "zeros before the point": (("-c", "."), b"[0,-0,10,100,2000000000000000000000,-30]"),
    "zeros inside a fraction": (("-c", "."), b"[1.05,1.005,100.001,-0.01,0.000001]"),
    "indented whole numbers": ((".",), b'{"a":100,"b":[0,20]}'),
    "zeros in text": (("-c", "."), b'{"1.0":"2.50","a":"1.0e5","b":"0.00"}'),
    "zeros in raw text": (("-r", ".[], (.[0] | length)"), b'["2.50","10.0"]'),
    "text put together": (("-r", "\"\\(.a).\\(.b)\", ([.a, .b] | join(\".\"))"), b'{"a":1,"b":"50"}'),
    "large whole numbers": (("-c", "."), b"[1e2,1e1000,5E5,7e0,1e-3,2e-9]"),
    "notation without a fraction": (("-c", ".[]"), b"[0e5,0e-9,20e0,35e-1]"),
    "tiny digits": (("-c", "."), b"[0.0000001,0.00000012,0.0000012,-0.0000003,0.0000000]"),
    "many digits": (("-c", "."), b"[100000000000000000001,1.23456789012345678901]"),
    "calculated numbers": (("-c", "[.[] + 0], [.[] * 10], [.[] / 4]"), b"[1,2.5,10,1e3]"),
    "calculated notation": (("-c", "[.[] * 1], [.[] | floor]"), b"[1e15,1e17,1e18,1e300,1.5e-7]"),
    "equal numbers": (("-c", ".[0] == .[1], (.[0] < .[1]), (unique | length), index(1)"), b"[1.0,1]"),
    "order of equal numbers": (("-c", "sort_by(.n) | map(.id)"), b'[{"n":2.0,"id":1},{"n":2,"id":2},{"n":1.9,"id":3}]'),
    "a comparison in a selection": (("-c", "select(.n == 2.50) | .id"), b'{"n":2.5,"id":1}\n{"n":2.50,"id":2}\n{"n":2.05,"id":3}'),
    "lengths": (("-c", ".[] | length"), b"[-2.50,10.0,0.0,-100,0.0000000,1e3]"),
    "rounded numbers": (("-c", "map([floor, ceil, round, abs])"), b"[1.5,-1.5,20]"),
    "an index with a fraction": (("-c", ".[.[0]], has(2.0)"), b"[1.0,20,30]"),
    "a string with escapes": (("-c", "."), b'{"a":"\\u0031.0","b":[ 10 , 1.5 ]}'),
    "a bad number": (("-c", "."), b"[1.0,2.]"),
    "a leading zero": (("-c", "."), b"[1,00.10]"),
    "text to a number": (("-c", "map(tonumber)"), b'["100","-5","0.5","1e3"]'),
}
