"""csv_total finds its column by the name in a header row, instead of by its number."""

from ..csv_total.cases import PLAIN, QUOTED, TOP, model as sum_column

KERNEL = "csv_total"

TASK = """
Let people choose the column by its name instead of its number. The first line of the input holds that name as it is, and any quotes there belong to it. The first row of the CSV is now a header with column names. Only the rows below it are added up, and without any the sum is 0.

A name in the header can be in quotes, like any other field. Those quotes don't belong to the name, and two quotes in a row inside them stand for one. Names must match exactly, including capital letters and spaces. The leftmost match counts.

If no column matches, or there is no header, print the line `no column named Price`, with the name from the first line, and exit with status 1, whatever the rows below contain.

The other errors stay the same, but the header is row 0 for them. If the input ends inside quotes in the header, print `open quote at row 0`, with or without a match.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
use std.arithmetic.{Overflow}

type Bad = MissingColumn(usize) | BadNumber(usize) | TooBig(usize) | OpenQuote(usize)
type State = Start | Plain | Quoted | Closed
=======
use std.arithmetic.{Overflow}
use std.option.{Option}

type Bad = NoColumn | MissingColumn(usize) | BadNumber(usize) | TooBig(usize) | OpenQuote(usize)
type State = Start | Plain | Quoted | Closed
type Header = {column:usize,end:usize}

// Read a name from the header without its quotes. Move to the comma, the newline or the end of the text after it.
fn read_name(src:Bytes,mut at:usize)->Result[Bytes,Bad] = {
  let mut name=byte_vec()
  let mut state=Start
  while at<src.len && (state==Quoted || (src[at]!=44 && src[at]!=10)) decreases src.len-at {
    let c=src[at]
    if state==Start && c==34 { state=Quoted }
    else if state==Quoted && c==34 { state=Closed }
    else {
      vec_push(mut name,c)
      if state==Closed && c==34 { state=Quoted }
      else if state!=Quoted { state=Plain }
    }
    at=at+1
  }
  if state==Quoted { return Err(OpenQuote(0)) }
  Ok(vec_bytes(name))
}

// Find the leftmost column with this name, and the end of the header.
fn find_column(src name:Bytes)->Result[Header,Bad] = {
  if src.len==0 { return Err(NoColumn) }
  let mut found:Option[usize]=None
  let mut field=0
  let mut at=0
  while true decreases src.len+1-at {
    let next=read_name(src,mut at)?
    if found==None && next==name { found=Some(field) }
    if at==src.len || src[at]==10 { break }
    at=at+1
    field=field+1
  }
  match found {
    Some(column) => Ok(Header(column,at)),
    None => Err(NoColumn)
  }
}
>>>>>>>
<<<<<<<
// Sum one column. An error carries the row of the first mistake.
=======
// Sum one column of the rows below the header. An error carries the row of the first mistake, and the header is row 0.
>>>>>>>
<<<<<<<
  let mut row=0
=======
  let mut row=1
>>>>>>>
<<<<<<<
// Program
=======
// Sum the column with this name.
fn named_total(src name:Bytes)->Result[u64,Bad] = {
  let header=find_column(src,name)?
  let start=if header.end<src.len then header.end+1 else header.end
  total(src[start..src.len],header.column)
}

// Program
>>>>>>>
<<<<<<<
  match total(src[start..src.len],parse_num(src[0..cut])) {
=======
  let name=src[0..cut]
  match named_total(src[start..src.len],name) {
>>>>>>>
<<<<<<<
    Err(bad) => match bad {
=======
    Err(bad) => match bad {
      NoColumn => {
        print_bytes("no column named ")
        print_line(name)
        1
      },
>>>>>>>
''',
}

CASES = {
    "last column": b"price\nitem,price\nlamp,20\nchair,55\n",
    "first column": b"price\nprice,item\n20,lamp\n55,chair",
    "middle column in rows of different lengths": b"price\nitem,price,note\nlamp,20\nchair,55,new,red\n",
    "quoted names": b'price\n"item","price"\nlamp,"20"\n',
    "comma in the name": b'price, net\nitem,"price, net"\nlamp,20\n',
    "quotes in the name": b'price "net"\nitem,"price ""net"""\nlamp,20\n',
    "quotes on the first line belong to the name": b'"price"\n"price",x\n20,1\n',
    "header name with quotes at both ends": b'"price"\nprice,"""price"""\n20,1\n',
    "line break in another name": b'price\n"item\nname",price\nlamp,20\nchair,x\n',
    "the leftmost of two": b"price\nitem,price,price\nlamp,20,300\n",
    "capital letters differ": b"Price\nitem,price\nlamp,20\n",
    "a space differs": b"price\nitem, price\nlamp,20\n",
    "parts of a name": b"price\npric,prices,price\n1,20,300\n",
    "quotes inside a name without quotes around it": b'5"" pipe\n5" pipe,5"" pipe\n1,20\n',
    "no match before a bad row": b'price\nitem\n"lamp',
    "no header": b"price\n",
    "only a name": b"price",
    "nothing below the header": b"price\nitem,price\n",
    "header without a newline": b"price\nitem,price",
    "bad number below the header": b"price\nitem,price\nlamp,free\n",
    "missing column in the second row": b"price\nitem,price\nlamp,20\nchair\n",
    "too big in the second row": b"price\nprice\n%d\n1\n" % TOP,
    "open quote in a row": b'price\nprice,item\n20,"lamp\n',
    "open quote after a match": b'price\nprice,"item\n20,lamp\n',
    "open quote without a match": b'tax\nprice,"item\n20,lamp\n',
}


def model(data):
    name, _, src = data.partition(b"\n")
    names, at = [], 0
    while src:
        quoted = src.startswith(b'"', at)
        found = (QUOTED if quoted else PLAIN).match(src, at)
        body, closing, rest = found.groups()
        if quoted and not closing:
            return "open quote at row 0\n", 1
        names.append(body.replace(b'""', b'"') + rest if quoted else body)
        at = found.end() + 1
        if src[at - 1:at] != b",":
            break
    if name not in names:
        return f"no column named {name.decode()}\n", 1
    # Replace the header with a row of zeros. It keeps the row numbers and adds nothing.
    column = names.index(name)
    return sum_column(b"%d\n%s\n%s" % (column, b",".join([b"0"] * (column + 1)), src[at:]))


COLUMNS = ["price", "price", "Price", "price ", "prices", "tax", "7", "net, price", '"price"', 'price "net"']


def field(rng, text):
    """Quote a field if it has to be, and sometimes if it doesn't."""
    if any(c in text for c in ',"\n') or rng.random() < 0.3:
        return '"' + text.replace('"', '""') + '"'
    return text


def random_case(rng):
    fault = rng.choice([None, None, None, "name", "name", "number", "column", "column", "big", "big", "header", "quote"])
    # A row can only miss the column if it isn't the first one.
    names = rng.choices(COLUMNS, k=rng.randint(2 if fault == "column" else 1, 4))
    column = rng.randrange(fault == "column", len(names))
    name = rng.choice(COLUMNS) if fault == "name" else names[column]
    others = [i for i in range(len(names)) if i != column]
    if others and rng.random() < 0.2:
        names[rng.choice(others)] = "two\nlines"
    rows = []
    for _ in range(rng.randrange(0 if fault in (None, "name", "header") else 2 if fault == "big" else 1, 5)):
        row = [field(rng, rng.choice(["", "a", "12", "b, c", 'd "e"', "f\ng"])) for _ in names]
        row[column] = field(rng, str(rng.randrange(100)))
        rows.append(row)
    if fault == "number":
        rng.choice(rows)[column] = rng.choice(["", "x", "1.5", "-2", '""', "4 "])
    if fault == "column":
        del rng.choice(rows)[rng.randint(1, column):]
    if fault == "big":
        rng.choice(rows)[column] = str(TOP - rng.randrange(20))
    header = [field(rng, each) for each in names]
    if fault == "header":
        header[-1] = '"' + rng.choice(["tax", "price", "a, b"])
        rows = [[str(rng.randrange(100)) for _ in names] for _ in rows]
    lines = [",".join(row) for row in [header, *rows]]
    if fault == "quote":
        lines[-1] += ',"' + rng.choice(["", "a", "b\n1,2"])
    return "\n".join([name, *lines]).encode() + rng.choice([b"", b"\n"])
