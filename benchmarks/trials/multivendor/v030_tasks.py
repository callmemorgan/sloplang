"""Paired v0.2.0 vs v0.3.0 diagnostic and ergonomics cold-start trial tasks.

Strictly separate from the frozen v0.2.0 Arm A (`benchmarks/trials/`) and
Arm B (`benchmarks/bend/trials/`) suites, and strictly separate from
whole-source token counts, language-only comparisons, and editing costs.

Three task groups (14 tasks total, all paired across Slop v0.2.0 `564099c0`
and Slop v0.3.0 `8abeb3ff`):
  1. `diagnostics` (6 tasks): repair realistic multi-bug Slop programs given
     only the compiler output from v0.2.0 vs v0.3.0 (missing match cases,
     bad call signatures/arities, builtin/generic/callback signatures, and
     use-after-move owner naming).
  2. `owning_unions` (4 tasks): from-scratch programs storing and transferring
     heterogeneous owned payloads (`ByteVec`, `Vec[i64]`, owning records,
     generic containers), solved with v0.3.0 owning tagged unions vs v0.2.0
     workarounds under the exact same behavioral tests.
  3. `linear_newfile` (4 tasks): 2 lifecycle-bug repair tasks + 2 from-scratch
     staged-file tasks exercising `std.fs.{create_new,write_chunk,finish_new,
     cancel_new}` with filesystem postcondition checks on both success and
     abort paths.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE_CARD_PATH = ROOT / "benchmarks/trials/cards/program-slop.md"

V020_COMMIT = "564099c032e2d25c783102dde6c76449ea69208e"
V030_COMMIT = "8abeb3ff8b67b7ba86f9d6b8f319be321983a974"

# Short version-accurate notes appended ONLY to the owning_unions and
# linear_newfile groups so each version sees its actual supported features
# (both stay well under the 2,000-token card budget).
OWNING_UNION_NOTE = {
    "v0.2.0": """
## Version notes: owned payloads in heterogeneous data
- Tagged unions in this Slop version hold plain copyable values only (`Vec`, `ByteVec`, and owning records cannot be union payloads).
- To hold heterogeneous owned values in a `Vec`, use a record with a tag field and owned fields (for example `type Entry = {kind:usize, text:ByteVec, nums:Vec[i64], val:i64}`), or parallel vectors.
- Remember: `move(x)` transfers an owned value, and a `Vec` of owning records supports `v.push(move(e))`, `v.pop()`, and `in e:Entry` borrows.
""".strip(),
    "v0.3.0": """
## Version notes: owning tagged unions
- A tagged union can directly own a `Vec`, `ByteVec`, or an owning record, including through a generic union such as `type Slot[T] = Empty | Full(T)`.
- Write `match p { ... }` to borrow the active payload without consuming `p`.
- Write `match move(p) { ... }` to transfer ownership of the active payload out of `p` (for example `Rows(xs) => move(xs)`).
- Pass an owning union to a helper as `in p:Packet` to borrow it. Slop frees the active payload automatically if you leave it in the union.
""".strip(),
}

NEWFILE_NOTE = {
    "v0.2.0": """
## Version notes: staged new files (`std.fs`)
Import `use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}`:
- `create_new(path:Bytes)->Result[NewFile,FileError]` stages a new file; the destination stays absent until published.
- `write_chunk(file:NewFile,data:Bytes)->Result[Unit,FileError]` writes bytes to the staged file.
- `finish_new(file:NewFile)->Result[Unit,CreateError]` publishes the file atomically (`CreateError = NotCreated(FileError) | CreationUnknown(FileError)`).
- `cancel_new(file:NewFile)->Result[Unit,FileError]` discards the staged file without publishing it.
- Be careful on error and early-return paths: call `cancel_new(file)` when aborting, and never write or finish after closing a `NewFile`.
""".strip(),
    "v0.3.0": """
## Version notes: linear staged new files (`std.fs`)
Import `use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}`:
- `create_new(path:Bytes)->Result[NewFile,FileError]` stages a new file; the destination stays absent until published.
- `write_chunk(in file:NewFile,data:Bytes)->Result[Unit,FileError]` borrows `file` (call as `write_chunk(file,data)`).
- `finish_new(file:NewFile)->Result[Unit,CreateError]` consumes and publishes `file` (`CreateError = NotCreated(FileError) | CreationUnknown(FileError)`).
- `cancel_new(file:NewFile)->Result[Unit,FileError]` consumes and discards `file`.
- `NewFile` is checked linearly at compile time: every control-flow path after `Ok(file)` must call `finish_new(file)`, `cancel_new(file)`, or pass `file` to a helper taking `file:NewFile` (use `in file:NewFile` for helpers that only write). After closing or transferring `file`, it cannot be used again.
""".strip(),
}


def base_card():
    return BASE_CARD_PATH.read_text(encoding="utf-8").strip()


def card_for(group, version):
    text = base_card()
    if group == "owning_unions":
        return text + "\n\n" + OWNING_UNION_NOTE[version]
    if group == "linear_newfile":
        return text + "\n\n" + NEWFILE_NOTE[version]
    return text


# ---------------------------------------------------------------------------
# Group 1: Diagnostics & Repair (6 paired tasks, identical card & starter)
# ---------------------------------------------------------------------------

D01_STARTER = """type OrderState = Draft | Quoted(usize) | Approved(usize) | Packed(usize) | Shipped(usize) | Delivered(usize) | Cancelled

fn parse_state(line:Bytes)->OrderState = {
  if line=="draft" { return Draft }
  if line=="cancelled" { return Cancelled }
  let sp=find_byte(line,0,32)
  if sp==line.len { return Draft }
  let tag=line[0..sp]
  let n=parse_num(line[sp+1..line.len])
  if tag=="quoted" { return Quoted(n) }
  if tag=="approved" { return Approved(n) }
  if tag=="packed" { return Packed(n) }
  if tag=="shipped" { return Shipped(n) }
  if tag=="delivered" { return Delivered(n) }
  Draft
}

fn fee_amount(base rate cap rush_bonus:usize)->usize = {
  let raw=(base*rate)/100+rush_bonus
  if raw>cap then cap else raw
}

fn state_code(s:OrderState)->usize = match s {
  Draft => 0,
  Approved(n) => 2,
  Delivered(n) => 5
}

fn billable(s:OrderState)->usize = match s {
  Draft => 0,
  Quoted(n) => n,
  Cancelled => 0
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut total_code=0
  let mut total_fee=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let st=parse_state(line)
      total_code=total_code+state_code(st)
      let b=billable(st)
      let f=fee_amount(b,10,50,b>100)
      total_fee=total_fee+f
    }
    pos=if end<src.len then end+1 else end
  }
  print_num(total_code)
  print_num(total_fee)
}
"""

D01_REF = """type OrderState = Draft | Quoted(usize) | Approved(usize) | Packed(usize) | Shipped(usize) | Delivered(usize) | Cancelled

fn parse_state(line:Bytes)->OrderState = {
  if line=="draft" { return Draft }
  if line=="cancelled" { return Cancelled }
  let sp=find_byte(line,0,32)
  if sp==line.len { return Draft }
  let tag=line[0..sp]
  let n=parse_num(line[sp+1..line.len])
  if tag=="quoted" { return Quoted(n) }
  if tag=="approved" { return Approved(n) }
  if tag=="packed" { return Packed(n) }
  if tag=="shipped" { return Shipped(n) }
  if tag=="delivered" { return Delivered(n) }
  Draft
}

fn fee_amount(base rate cap rush_bonus:usize)->usize = {
  let raw=(base*rate)/100+rush_bonus
  if raw>cap then cap else raw
}

fn state_code(s:OrderState)->usize = match s {
  Draft => 0,
  Quoted(n) => 1,
  Approved(n) => 2,
  Packed(n) => 3,
  Shipped(n) => 4,
  Delivered(n) => 5,
  Cancelled => 6
}

fn billable(s:OrderState)->usize = match s {
  Draft => 0,
  Quoted(n) => n,
  Approved(n) => n,
  Packed(n) => n,
  Shipped(n) => n,
  Delivered(n) => n,
  Cancelled => 0
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut total_code=0
  let mut total_fee=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let st=parse_state(line)
      total_code=total_code+state_code(st)
      let b=billable(st)
      let f=fee_amount(b,10,50,if b>100 then 5 else 0)
      total_fee=total_fee+f
    }
    pos=if end<src.len then end+1 else end
  }
  print_num(total_code)
  print_num(total_fee)
}
"""

D02_STARTER = """fn clamp_window(lo hi val step bonus:usize)->usize = {
  let a=if val<lo then lo else val
  let b=if a>hi then hi else a
  b*step+bonus
}

fn tag_match(line prefix:Bytes)->Bool = starts_with(line,prefix,0)

fn split_pair(line:Bytes,mut a:usize,mut b:usize)->Bool = {
  let col=find_byte(line,0,58)
  if col==line.len { return false }
  a=parse_num(line[0..col])
  b=parse_num(line[col+1..line.len])
  true
}

fn score_line(line:Bytes)->usize = {
  if tag_match(line,"fast:") {
    let mut x=0
    let mut y=0
    if split_pair(line[5..line.len],mut x,mut y) {
      return clamp_window(10,100,x,y)
    }
    return 0
  }
  if tag_match(line,"slow:") {
    let mut x=0
    let mut y=0
    if split_pair(line[5..line.len],mut x,mut y) {
      return clamp_window(5,50,x>20,y,1)
    }
    return 0
  }
  0
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut acc=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 { acc=acc+score_line(line) }
    pos=if end<src.len then end+1 else end
  }
  print_num(acc)
}
"""

D02_REF = """fn clamp_window(lo hi val step bonus:usize)->usize = {
  let a=if val<lo then lo else val
  let b=if a>hi then hi else a
  b*step+bonus
}

fn tag_match(line prefix:Bytes)->Bool = starts_with(line,0,prefix)

fn split_pair(line:Bytes,mut a:usize,mut b:usize)->Bool = {
  let col=find_byte(line,0,58)
  if col==line.len { return false }
  a=parse_num(line[0..col])
  b=parse_num(line[col+1..line.len])
  true
}

fn score_line(line:Bytes)->usize = {
  if tag_match(line,"fast:") {
    let mut x=0
    let mut y=0
    if split_pair(line[5..line.len],mut x,mut y) {
      return clamp_window(10,100,x,y,5)
    }
    return 0
  }
  if tag_match(line,"slow:") {
    let mut x=0
    let mut y=0
    if split_pair(line[5..line.len],mut x,mut y) {
      return clamp_window(5,50,x,y,1)
    }
    return 0
  }
  0
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut acc=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 { acc=acc+score_line(line) }
    pos=if end<src.len then end+1 else end
  }
  print_num(acc)
}
"""

D03_STARTER = """type EntryKind = Credit | Debit | Hold | Refund | Fee

fn parse_kind(s:Bytes)->EntryKind = {
  if s=="C" { return Credit }
  if s=="D" { return Debit }
  if s=="H" { return Hold }
  if s=="R" { return Refund }
  Fee
}

fn sign_of(k:EntryKind)->i64 = match k {
  Credit => 1,
  Debit => -1
}

fn sum_vec(in xs:[i64])->i64 = {
  let mut s:i64=0
  for i in 0..xs.len { s=s+xs[i] }
  s
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut credits=Vec[i64]()
  let mut debits=Vec[i64]()
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>2 {
      let k=parse_kind(line[0..1])
      let amt=i64(parse_num(line[2..line.len]))
      let signed=sign_of(k)*amt
      if signed>=0 { credits.push(signed) } else { debits.push(-signed) }
    }
    pos=if end<src.len then end+1 else end
  }
  let archived_credits=move(credits)
  let archived_debits=move(debits)
  let net=sum_vec(archived_credits)-sum_vec(archived_debits)
  print_num(net)
  print_num(credits.len+debits.len)
}
"""

D03_REF = """type EntryKind = Credit | Debit | Hold | Refund | Fee

fn parse_kind(s:Bytes)->EntryKind = {
  if s=="C" { return Credit }
  if s=="D" { return Debit }
  if s=="H" { return Hold }
  if s=="R" { return Refund }
  Fee
}

fn sign_of(k:EntryKind)->i64 = match k {
  Credit => 1,
  Debit => -1,
  Hold => 0,
  Refund => 1,
  Fee => -1
}

fn sum_vec(in xs:[i64])->i64 = {
  let mut s:i64=0
  for i in 0..xs.len { s=s+xs[i] }
  s
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut credits=Vec[i64]()
  let mut debits=Vec[i64]()
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>2 {
      let k=parse_kind(line[0..1])
      let amt=i64(parse_num(line[2..line.len]))
      let signed=sign_of(k)*amt
      if signed>=0 { credits.push(signed) } else { debits.push(-signed) }
    }
    pos=if end<src.len then end+1 else end
  }
  let archived_credits=move(credits)
  let archived_debits=move(debits)
  let net=sum_vec(archived_credits)-sum_vec(archived_debits)
  print_num(net)
  print_num(archived_credits.len+archived_debits.len)
}
"""

D04_STARTER = """type Adjust = fn(i64,usize)->i64 !{}

fn pick[T](use_first:Bool,a b:T)->T = if use_first then a else b

fn scale_step(v:i64,idx:usize)->i64 !{} = v+i64(idx)*2

fn apply_all(in xs:[i64],step:Adjust)->i64 = {
  let mut total:i64=0
  for i in 0..xs.len {
    total=total+step(xs[i])
  }
  total
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut vals=Vec[i64]()
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let raw=i64(parse_num(line))
      let chosen=pick(raw>10,raw)
      vals.push(chosen)
    }
    pos=if end<src.len then end+1 else end
  }
  let sum=apply_all(vals,scale_step)
  let bonus=pick(vals.len>2,sum,true)
  print_num(bonus)
}
"""

D04_REF = """type Adjust = fn(i64,usize)->i64 !{}

fn pick[T](use_first:Bool,a b:T)->T = if use_first then a else b

fn scale_step(v:i64,idx:usize)->i64 !{} = v+i64(idx)*2

fn apply_all(in xs:[i64],step:Adjust)->i64 = {
  let mut total:i64=0
  for i in 0..xs.len {
    total=total+step(xs[i],i)
  }
  total
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut vals=Vec[i64]()
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let raw=i64(parse_num(line))
      let chosen=pick(raw>10,raw,10)
      vals.push(chosen)
    }
    pos=if end<src.len then end+1 else end
  }
  let sum=apply_all(vals,scale_step)
  let bonus=pick(vals.len>2,sum,0)
  print_num(bonus)
}
"""

D05_STARTER = """type Frame = Ping | Pong | Data(usize) | Ack(usize) | Reset | Close | Error(usize)

fn parse_frame(line:Bytes)->Frame = {
  if line=="PING" { return Ping }
  if line=="PONG" { return Pong }
  if line=="RESET" { return Reset }
  if line=="CLOSE" { return Close }
  let sp=find_byte(line,32)
  if sp==line.len { return Error(0) }
  let head=line[0..sp]
  let n=parse_num(line[sp+1..line.len])
  if head=="DATA" { return Data(n) }
  if head=="ACK" { return Ack(n) }
  Error(n)
}

fn frame_weight(f:Frame)->usize = match f {
  Ping => 1,
  Data(n) => n
}

fn is_control(f:Frame)->Bool = match f {
  Ping | Pong => true,
  Data(n) => false
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut ctrl=0
  let mut weight=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let f=parse_frame(line)
      if is_control(f) { ctrl=ctrl+1 }
      weight=weight+frame_weight(f)
    }
    pos=if end<src.len then end+1 else end
  }
  print_num(ctrl)
  print_num(weight)
}
"""

D05_REF = """type Frame = Ping | Pong | Data(usize) | Ack(usize) | Reset | Close | Error(usize)

fn parse_frame(line:Bytes)->Frame = {
  if line=="PING" { return Ping }
  if line=="PONG" { return Pong }
  if line=="RESET" { return Reset }
  if line=="CLOSE" { return Close }
  let sp=find_byte(line,0,32)
  if sp==line.len { return Error(0) }
  let head=line[0..sp]
  let n=parse_num(line[sp+1..line.len])
  if head=="DATA" { return Data(n) }
  if head=="ACK" { return Ack(n) }
  Error(n)
}

fn frame_weight(f:Frame)->usize = match f {
  Ping => 1,
  Pong => 1,
  Data(n) => n,
  Ack(n) => n,
  Reset => 0,
  Close => 0,
  Error(n) => n
}

fn is_control(f:Frame)->Bool = match f {
  Ping | Pong | Reset | Close => true,
  Data(n) => false,
  Ack(n) => false,
  Error(n) => false
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut ctrl=0
  let mut weight=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let f=parse_frame(line)
      if is_control(f) { ctrl=ctrl+1 }
      weight=weight+frame_weight(f)
    }
    pos=if end<src.len then end+1 else end
  }
  print_num(ctrl)
  print_num(weight)
}
"""

D06_STARTER = r"""type Severity = Info | Warn | Error | Critical | Audit

fn parse_sev(s:Bytes)->Severity = {
  if s=="INFO" { return Info }
  if s=="WARN" { return Warn }
  if s=="ERROR" { return Error }
  if s=="CRIT" { return Critical }
  Audit
}

fn weight_of(sev:Severity)->usize = match sev {
  Info => 1,
  Error => 5
}

fn append_tag(mut buf:ByteVec,label:Bytes,count:usize)->Unit = {
  vec_extend(mut buf,label)
  vec_extend(mut buf,":")
  vec_extend(mut buf,number_text(count))
  vec_extend(mut buf,"\n")
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut score=0
  let mut count=0
  let mut report=byte_vec()
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let sp=find_byte(line,0,32)
      let tag=line[0..sp]
      let sev=parse_sev(tag)
      score=score+weight_of(sev)
      count=count+1
    }
    pos=if end<src.len then end+1 else end
  }
  append_tag(mut report,"score",score>0)
  let final_report=move(report)
  append_tag(mut report,"count",count)
  print_bytes(vec_bytes(final_report))
}
"""

D06_REF = r"""type Severity = Info | Warn | Error | Critical | Audit

fn parse_sev(s:Bytes)->Severity = {
  if s=="INFO" { return Info }
  if s=="WARN" { return Warn }
  if s=="ERROR" { return Error }
  if s=="CRIT" { return Critical }
  Audit
}

fn weight_of(sev:Severity)->usize = match sev {
  Info => 1,
  Warn => 2,
  Error => 5,
  Critical => 10,
  Audit => 3
}

fn append_tag(mut buf:ByteVec,label:Bytes,count:usize)->Unit = {
  vec_extend(mut buf,label)
  vec_extend(mut buf,":")
  vec_extend(mut buf,number_text(count))
  vec_extend(mut buf,"\n")
}

fn main(in src:[u8])->Unit = {
  let mut pos=0
  let mut score=0
  let mut count=0
  let mut report=byte_vec()
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if line.len>0 {
      let sp=find_byte(line,0,32)
      let tag=line[0..sp]
      let sev=parse_sev(tag)
      score=score+weight_of(sev)
      count=count+1
    }
    pos=if end<src.len then end+1 else end
  }
  append_tag(mut report,"score",score)
  append_tag(mut report,"count",count)
  let final_report=move(report)
  print_bytes(vec_bytes(final_report))
}
"""

# ---------------------------------------------------------------------------
# Group 2: Owning Tagged Unions (4 paired from-scratch tasks)
# ---------------------------------------------------------------------------

U01_REF_V3 = """type Packet = Empty | Raw(ByteVec) | Batch(Vec[i64]) | Mark(i64)

fn parse_i64(s:Bytes)->i64 = {
  if s.len>0 && s[0]==45 { return -i64(parse_num(s[1..s.len])) }
  i64(parse_num(s))
}

fn parse_batch(s:Bytes)->Vec[i64] = {
  let mut out=Vec[i64]()
  let mut pos=0
  while pos<s.len decreases s.len-pos {
    let comma=find_byte(s,pos,44)
    if comma>pos { out.push(parse_i64(s[pos..comma])) }
    pos=if comma<s.len then comma+1 else comma
  }
  move(out)
}

fn packet_score(in p:Packet)->i64 = match p {
  Empty => 0,
  Raw(b) => i64(vec_len(b)),
  Batch(xs) => {
    let mut s:i64=0
    for i in 0..xs.len { s=s+xs[i] }
    s
  },
  Mark(v) => v
}

fn main(in src:[u8])->Unit = {
  let mut queue=Vec[Packet]()
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if starts_with(line,0,"RAW ") {
      let mut b=byte_vec()
      vec_extend(mut b,line[4..line.len])
      queue.push(Raw(move(b)))
    } else if starts_with(line,0,"BATCH ") {
      queue.push(Batch(parse_batch(line[6..line.len])))
    } else if starts_with(line,0,"MARK ") {
      queue.push(Mark(parse_i64(line[5..line.len])))
    } else if starts_with(line,0,"PEEK ") {
      let idx=parse_num(line[5..line.len])
      print_num(packet_score(queue[idx]))
    } else if starts_with(line,0,"TAKE ") {
      let idx=parse_num(line[5..line.len])
      let old_score=packet_score(queue[idx])
      queue.set(idx,Empty)
      print_num(old_score)
    } else if line=="SUM" {
      let mut total:i64=0
      for i in 0..queue.len { total=total+packet_score(queue[i]) }
      print_num(total)
    }
    pos=if end<src.len then end+1 else end
  }
}
"""

U01_REF_V2 = """type Packet = {kind:usize, raw:ByteVec, batch:Vec[i64], mark:i64}

fn empty_packet()->Packet = Packet(0,byte_vec(),Vec[i64](),0)

fn parse_i64(s:Bytes)->i64 = {
  if s.len>0 && s[0]==45 { return -i64(parse_num(s[1..s.len])) }
  i64(parse_num(s))
}

fn parse_batch(s:Bytes)->Vec[i64] = {
  let mut out=Vec[i64]()
  let mut pos=0
  while pos<s.len decreases s.len-pos {
    let comma=find_byte(s,pos,44)
    if comma>pos { out.push(parse_i64(s[pos..comma])) }
    pos=if comma<s.len then comma+1 else comma
  }
  move(out)
}

fn packet_score(in p:Packet)->i64 = {
  if p.kind==1 { return i64(vec_len(p.raw)) }
  if p.kind==2 {
    let mut s:i64=0
    for i in 0..p.batch.len { s=s+p.batch[i] }
    return s
  }
  if p.kind==3 { return p.mark }
  0
}

fn main(in src:[u8])->Unit = {
  let mut queue=Vec[Packet]()
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if starts_with(line,0,"RAW ") {
      let mut b=byte_vec()
      vec_extend(mut b,line[4..line.len])
      queue.push(Packet(1,move(b),Vec[i64](),0))
    } else if starts_with(line,0,"BATCH ") {
      queue.push(Packet(2,byte_vec(),parse_batch(line[6..line.len]),0))
    } else if starts_with(line,0,"MARK ") {
      queue.push(Packet(3,byte_vec(),Vec[i64](),parse_i64(line[5..line.len])))
    } else if starts_with(line,0,"PEEK ") {
      let idx=parse_num(line[5..line.len])
      print_num(packet_score(queue[idx]))
    } else if starts_with(line,0,"TAKE ") {
      let idx=parse_num(line[5..line.len])
      let old_score=packet_score(queue[idx])
      queue.set(idx,empty_packet())
      print_num(old_score)
    } else if line=="SUM" {
      let mut total:i64=0
      for i in 0..queue.len { total=total+packet_score(queue[i]) }
      print_num(total)
    }
    pos=if end<src.len then end+1 else end
  }
}
"""

U02_REF_V3 = """type Slot[T] = Empty | Ready(T)

fn parse_i64(s:Bytes)->i64 = {
  if s.len>0 && s[0]==45 { return -i64(parse_num(s[1..s.len])) }
  i64(parse_num(s))
}

fn parse_list(s:Bytes)->Vec[i64] = {
  let mut out=Vec[i64]()
  let mut pos=0
  while pos<s.len decreases s.len-pos {
    let comma=find_byte(s,pos,44)
    if comma>pos { out.push(parse_i64(s[pos..comma])) }
    pos=if comma<s.len then comma+1 else comma
  }
  move(out)
}

fn slot_len(in s:Slot[Vec[i64]])->usize = match s {
  Empty => 0,
  Ready(xs) => xs.len
}

fn slot_sum(in s:Slot[Vec[i64]])->i64 = match s {
  Empty => 0,
  Ready(xs) => {
    let mut acc:i64=0
    for i in 0..xs.len { acc=acc+xs[i] }
    acc
  }
}

fn main(in src:[u8])->Unit = {
  let mut slots=Vec[Slot[Vec[i64]]]()
  for i in 0..8 { slots.push(Empty) }
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if starts_with(line,0,"PUT ") {
      let rest=line[4..line.len]
      let sp=find_byte(rest,0,32)
      let idx=parse_num(rest[0..sp])
      let nums=parse_list(rest[sp+1..rest.len])
      slots.set(idx,Ready(move(nums)))
    } else if starts_with(line,0,"LEN ") {
      let idx=parse_num(line[4..line.len])
      print_num(slot_len(slots[idx]))
    } else if starts_with(line,0,"DRAIN ") {
      let idx=parse_num(line[6..line.len])
      let total=slot_sum(slots[idx])
      slots.set(idx,Empty)
      print_num(total)
    } else if line=="ACTIVE" {
      let mut cnt=0
      for i in 0..slots.len {
        match slots[i] {
          Empty => (),
          Ready(xs) => { cnt=cnt+1 }
        }
      }
      print_num(cnt)
    }
    pos=if end<src.len then end+1 else end
  }
}
"""

U02_REF_V2 = """type Slot = {ready:Bool, items:Vec[i64]}

fn parse_i64(s:Bytes)->i64 = {
  if s.len>0 && s[0]==45 { return -i64(parse_num(s[1..s.len])) }
  i64(parse_num(s))
}

fn parse_list(s:Bytes)->Vec[i64] = {
  let mut out=Vec[i64]()
  let mut pos=0
  while pos<s.len decreases s.len-pos {
    let comma=find_byte(s,pos,44)
    if comma>pos { out.push(parse_i64(s[pos..comma])) }
    pos=if comma<s.len then comma+1 else comma
  }
  move(out)
}

fn slot_sum(in s:Slot)->i64 = {
  if !s.ready { return 0 }
  let mut acc:i64=0
  for i in 0..s.items.len { acc=acc+s.items[i] }
  acc
}

fn main(in src:[u8])->Unit = {
  let mut slots=Vec[Slot]()
  for i in 0..8 { slots.push(Slot(false,Vec[i64]())) }
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if starts_with(line,0,"PUT ") {
      let rest=line[4..line.len]
      let sp=find_byte(rest,0,32)
      let idx=parse_num(rest[0..sp])
      let nums=parse_list(rest[sp+1..rest.len])
      slots.set(idx,Slot(true,move(nums)))
    } else if starts_with(line,0,"LEN ") {
      let idx=parse_num(line[4..line.len])
      print_num(if slots[idx].ready then slots[idx].items.len else 0)
    } else if starts_with(line,0,"DRAIN ") {
      let idx=parse_num(line[6..line.len])
      let total=slot_sum(slots[idx])
      slots.set(idx,Slot(false,Vec[i64]()))
      print_num(total)
    } else if line=="ACTIVE" {
      let mut cnt=0
      for i in 0..slots.len {
        if slots[i].ready { cnt=cnt+1 }
      }
      print_num(cnt)
    }
    pos=if end<src.len then end+1 else end
  }
}
"""

U03_REF_V3 = """type GroupRec = {label:ByteVec, vals:Vec[usize]}
type AuditItem = Note(ByteVec) | Group(GroupRec) | Tick(usize)

fn parse_nums(s:Bytes)->Vec[usize] = {
  let mut out=Vec[usize]()
  let mut pos=0
  while pos<s.len decreases s.len-pos {
    let comma=find_byte(s,pos,44)
    if comma>pos { out.push(parse_num(s[pos..comma])) }
    pos=if comma<s.len then comma+1 else comma
  }
  move(out)
}

fn item_weight(in item:AuditItem)->usize = match item {
  Note(b) => vec_len(b),
  Group(g) => {
    let mut s=vec_len(g.label)
    for i in 0..g.vals.len { s=s+g.vals[i] }
    s
  },
  Tick(n) => n
}

fn describe(in item:AuditItem)->Unit = match item {
  Note(b) => {
    print_bytes("N:")
    print_line(vec_bytes(b))
  },
  Group(g) => {
    print_bytes("G:")
    print_bytes(vec_bytes(g.label))
    print_bytes("=")
    print_num(item_weight(item))
  },
  Tick(n) => {
    print_bytes("T:")
    print_num(n)
  }
}

fn main(in src:[u8])->Unit = {
  let mut log=Vec[AuditItem]()
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if starts_with(line,0,"NOTE ") {
      let mut b=byte_vec()
      vec_extend(mut b,line[5..line.len])
      log.push(Note(move(b)))
    } else if starts_with(line,0,"GROUP ") {
      let rest=line[6..line.len]
      let sp=find_byte(rest,0,32)
      let mut lbl=byte_vec()
      vec_extend(mut lbl,rest[0..sp])
      let vals=parse_nums(rest[sp+1..rest.len])
      log.push(Group(GroupRec(move(lbl),move(vals))))
    } else if starts_with(line,0,"TICK ") {
      log.push(Tick(parse_num(line[5..line.len])))
    }
    pos=if end<src.len then end+1 else end
  }
  let mut total=0
  for i in 0..log.len { total=total+item_weight(log[i]) }
  print_num(total)
  while log.len>0 decreases log.len {
    let top=log.pop()
    describe(top)
  }
}
"""

U03_REF_V2 = """type AuditItem = {kind:usize, text:ByteVec, vals:Vec[usize], tick:usize}

fn parse_nums(s:Bytes)->Vec[usize] = {
  let mut out=Vec[usize]()
  let mut pos=0
  while pos<s.len decreases s.len-pos {
    let comma=find_byte(s,pos,44)
    if comma>pos { out.push(parse_num(s[pos..comma])) }
    pos=if comma<s.len then comma+1 else comma
  }
  move(out)
}

fn item_weight(in item:AuditItem)->usize = {
  if item.kind==0 { return vec_len(item.text) }
  if item.kind==1 {
    let mut s=vec_len(item.text)
    for i in 0..item.vals.len { s=s+item.vals[i] }
    return s
  }
  item.tick
}

fn describe(in item:AuditItem)->Unit = {
  if item.kind==0 {
    print_bytes("N:")
    print_line(vec_bytes(item.text))
  } else if item.kind==1 {
    print_bytes("G:")
    print_bytes(vec_bytes(item.text))
    print_bytes("=")
    print_num(item_weight(item))
  } else {
    print_bytes("T:")
    print_num(item.tick)
  }
}

fn main(in src:[u8])->Unit = {
  let mut log=Vec[AuditItem]()
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    if starts_with(line,0,"NOTE ") {
      let mut b=byte_vec()
      vec_extend(mut b,line[5..line.len])
      log.push(AuditItem(0,move(b),Vec[usize](),0))
    } else if starts_with(line,0,"GROUP ") {
      let rest=line[6..line.len]
      let sp=find_byte(rest,0,32)
      let mut lbl=byte_vec()
      vec_extend(mut lbl,rest[0..sp])
      let vals=parse_nums(rest[sp+1..rest.len])
      log.push(AuditItem(1,move(lbl),move(vals),0))
    } else if starts_with(line,0,"TICK ") {
      log.push(AuditItem(2,byte_vec(),Vec[usize](),parse_num(line[5..line.len])))
    }
    pos=if end<src.len then end+1 else end
  }
  let mut total=0
  for i in 0..log.len { total=total+item_weight(log[i]) }
  print_num(total)
  while log.len>0 decreases log.len {
    let top=log.pop()
    describe(top)
  }
}
"""

U04_REF_V3 = """type Entry = Readings(Vec[i64]) | Comment(ByteVec) | Blank

fn parse_pos(s:Bytes)->Result[i64,Bytes] = {
  if s.len==0 || skip_range(s,0,48,57)!=s.len { return Err(s) }
  Ok(i64(parse_num(s)))
}

fn parse_entry(line:Bytes)->Result[Entry,Bytes] = {
  if line.len==0 { return Ok(Blank) }
  if starts_with(line,0,"#") {
    let mut b=byte_vec()
    vec_extend(mut b,line[1..line.len])
    return Ok(Comment(move(b)))
  }
  let mut xs=Vec[i64]()
  let mut pos=0
  while pos<line.len decreases line.len-pos {
    let sp=find_byte(line,pos,32)
    let tok=line[pos..sp]
    if tok.len>0 { xs.push(parse_pos(tok)?) }
    pos=if sp<line.len then sp+1 else sp
  }
  Ok(Readings(move(xs)))
}

fn main(in src:[u8])->usize = {
  let mut rows=Vec[Vec[i64]]()
  let mut comments=0
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    match parse_entry(line) {
      Err(bad) => {
        print_bytes("ERR:")
        print_line(bad)
        return 1
      },
      Ok(entry) => match move(entry) {
        Blank => (),
        Comment(b) => { comments=comments+vec_len(b) },
        Readings(xs) => { rows.push(move(xs)) }
      }
    }
    pos=if end<src.len then end+1 else end
  }
  let mut sum:i64=0
  for i in 0..rows.len {
    for j in 0..rows[i].len { sum=sum+rows[i][j] }
  }
  print_num(rows.len)
  print_num(sum)
  print_num(comments)
  0
}
"""

U04_REF_V2 = """type Entry = {kind:usize, xs:Vec[i64], comment:ByteVec}

fn parse_pos(s:Bytes)->Result[i64,Bytes] = {
  if s.len==0 || skip_range(s,0,48,57)!=s.len { return Err(s) }
  Ok(i64(parse_num(s)))
}

fn parse_entry(line:Bytes)->Result[Entry,Bytes] = {
  if line.len==0 { return Ok(Entry(0,Vec[i64](),byte_vec())) }
  if starts_with(line,0,"#") {
    let mut b=byte_vec()
    vec_extend(mut b,line[1..line.len])
    return Ok(Entry(1,Vec[i64](),move(b)))
  }
  let mut xs=Vec[i64]()
  let mut pos=0
  while pos<line.len decreases line.len-pos {
    let sp=find_byte(line,pos,32)
    let tok=line[pos..sp]
    if tok.len>0 { xs.push(parse_pos(tok)?) }
    pos=if sp<line.len then sp+1 else sp
  }
  Ok(Entry(2,move(xs),byte_vec()))
}

fn main(in src:[u8])->usize = {
  let mut rows=Vec[Vec[i64]]()
  let mut comments=0
  let mut pos=0
  while pos<src.len decreases src.len-pos {
    let end=find_byte(src,pos,10)
    let line=src[pos..end]
    match parse_entry(line) {
      Err(bad) => {
        print_bytes("ERR:")
        print_line(bad)
        return 1
      },
      Ok(entry) => {
        if entry.kind==1 {
          comments=comments+vec_len(entry.comment)
        } else if entry.kind==2 {
          let mut copy=Vec[i64]()
          for i in 0..entry.xs.len { copy.push(entry.xs[i]) }
          rows.push(move(copy))
        }
      }
    }
    pos=if end<src.len then end+1 else end
  }
  let mut sum:i64=0
  for i in 0..rows.len {
    for j in 0..rows[i].len { sum=sum+rows[i][j] }
  }
  print_num(rows.len)
  print_num(sum)
  print_num(comments)
  0
}
"""

# ---------------------------------------------------------------------------
# Group 3: Compile-time Linear NewFile (2 repair + 2 from-scratch tasks)
# ---------------------------------------------------------------------------

F01_STARTER = r"""use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}

fn stage_report(path:Bytes,in src:[u8],limit:usize)->usize = match create_new(path) {
  Err(e) => 2,
  Ok(file) => {
    let mut pos=0
    let mut kept=0
    while pos<src.len decreases src.len-pos {
      let end=find_byte(src,pos,10)
      let line=src[pos..end]
      if line.len>0 {
        if starts_with(line,0,"BAD:") {
          return 1
        }
        if kept>=limit {
          return 1
        }
        match write_chunk(file,line) {
          Err(e) => { return 2 },
          Ok => ()
        }
        match write_chunk(file,"\n") {
          Err(e) => { return 2 },
          Ok => ()
        }
        kept=kept+1
      }
      pos=if end<src.len then end+1 else end
    }
    match finish_new(file) {
      Ok => {
        print_num(kept)
        0
      },
      Err(e) => 2
    }
  }
}

fn main(in src:[u8])->usize = stage_report(arg(0),src,parse_num(arg(1)))
"""

F01_REF = r"""use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}

fn abort_file(file:NewFile,reason:Bytes)->usize = {
  let ignored=cancel_new(file)
  print_line(reason)
  1
}

fn stage_report(path:Bytes,in src:[u8],limit:usize)->usize = match create_new(path) {
  Err(e) => 2,
  Ok(file) => {
    let mut pos=0
    let mut kept=0
    while pos<src.len decreases src.len-pos {
      let end=find_byte(src,pos,10)
      let line=src[pos..end]
      if line.len>0 {
        if starts_with(line,0,"BAD:") {
          return abort_file(file,"cancelled:bad")
        }
        if kept>=limit {
          return abort_file(file,"cancelled:limit")
        }
        match write_chunk(file,line) {
          Err(e) => {
            let ignored=cancel_new(file)
            return 2
          },
          Ok => ()
        }
        match write_chunk(file,"\n") {
          Err(e) => {
            let ignored=cancel_new(file)
            return 2
          },
          Ok => ()
        }
        kept=kept+1
      }
      pos=if end<src.len then end+1 else end
    }
    match finish_new(file) {
      Ok => {
        print_num(kept)
        0
      },
      Err(e) => 2
    }
  }
}

fn main(in src:[u8])->usize = stage_report(arg(0),src,parse_num(arg(1)))
"""

F02_STARTER = r"""use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}

fn write_footer(file:NewFile,count:usize)->usize = {
  match write_chunk(file,"END:") {
    Err(e) => 2,
    Ok => match write_chunk(file,number_text(count)) {
      Err(e) => 2,
      Ok => match write_chunk(file,"\n") {
        Err(e) => 2,
        Ok => 0
      }
    }
  }
}

fn main(in src:[u8])->usize = match create_new(arg(0)) {
  Err(e) => 2,
  Ok(file) => {
    let mut pos=0
    let mut count=0
    while pos<src.len decreases src.len-pos {
      let end=find_byte(src,pos,10)
      let line=src[pos..end]
      if line.len>0 {
        let ignored=write_chunk(file,line)
        let ignored2=write_chunk(file,"\n")
        count=count+1
      }
      pos=if end<src.len then end+1 else end
    }
    let done=finish_new(file)
    let foot=write_footer(file,count)
    match done {
      Ok => foot,
      Err(e) => 2
    }
  }
}
"""

F02_REF_V3 = r"""use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}

fn write_footer(in file:NewFile,count:usize)->Result[Unit,usize] = {
  match write_chunk(file,"END:") {
    Err(e) => { return Err(2) },
    Ok => ()
  }
  match write_chunk(file,number_text(count)) {
    Err(e) => { return Err(2) },
    Ok => ()
  }
  match write_chunk(file,"\n") {
    Err(e) => Err(2),
    Ok => Ok()
  }
}

fn main(in src:[u8])->usize = match create_new(arg(0)) {
  Err(e) => 2,
  Ok(file) => {
    let mut pos=0
    let mut count=0
    while pos<src.len decreases src.len-pos {
      let end=find_byte(src,pos,10)
      let line=src[pos..end]
      if line.len>0 {
        match write_chunk(file,line) {
          Err(e) => {
            let ignored=cancel_new(file)
            return 2
          },
          Ok => ()
        }
        match write_chunk(file,"\n") {
          Err(e) => {
            let ignored=cancel_new(file)
            return 2
          },
          Ok => ()
        }
        count=count+1
      }
      pos=if end<src.len then end+1 else end
    }
    match write_footer(file,count) {
      Err(code) => {
        let ignored=cancel_new(file)
        code
      },
      Ok => match finish_new(file) {
        Ok => 0,
        Err(e) => 2
      }
    }
  }
}
"""

F02_REF_V2 = F02_REF_V3.replace("fn write_footer(in file:NewFile,", "fn write_footer(file:NewFile,")

F03_REF = r"""use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}

fn main(in src:[u8])->usize = {
  let out_path=arg(0)
  let limit=parse_num(arg(1))
  match create_new(out_path) {
    Err(e) => 2,
    Ok(file) => {
      let mut pos=0
      let mut kept=0
      while pos<src.len decreases src.len-pos {
        let end=find_byte(src,pos,10)
        let line=src[pos..end]
        if starts_with(line,0,"ERR:") {
          let ignored=cancel_new(file)
          print_line("aborted")
          return 1
        }
        if starts_with(line,0,"OK:") {
          if kept>=limit {
            let ignored=cancel_new(file)
            print_line("limit")
            return 1
          }
          match write_chunk(file,line[3..line.len]) {
            Err(e) => {
              let ignored=cancel_new(file)
              return 2
            },
            Ok => ()
          }
          match write_chunk(file,"\n") {
            Err(e) => {
              let ignored=cancel_new(file)
              return 2
            },
            Ok => ()
          }
          kept=kept+1
        }
        pos=if end<src.len then end+1 else end
      }
      match finish_new(file) {
        Ok => {
          print_num(kept)
          0
        },
        Err(e) => 2
      }
    }
  }
}
"""

F04_REF_V3 = r"""use std.fs.{NewFile,CreateError,create_new,write_chunk,finish_new,cancel_new}

fn append_kv(in file:NewFile,key val:Bytes)->Result[Unit,usize] = {
  match write_chunk(file,key) { Err(e) => { return Err(2) }, Ok => () }
  match write_chunk(file,"=") { Err(e) => { return Err(2) }, Ok => () }
  match write_chunk(file,val) { Err(e) => { return Err(2) }, Ok => () }
  match write_chunk(file,"\n") { Err(e) => Err(2), Ok => Ok() }
}

fn commit_or_abort(file:NewFile,should_publish:Bool,kept:usize)->usize = {
  if !should_publish {
    let ignored=cancel_new(file)
    print_line("discarded")
    return 1
  }
  match finish_new(file) {
    Ok => {
      print_num(kept)
      0
    },
    Err(e) => 2
  }
}

fn main(in src:[u8])->usize = match create_new(arg(0)) {
  Err(e) => 2,
  Ok(file) => {
    let mut pos=0
    let mut kept=0
    let mut ok=true
    while pos<src.len decreases src.len-pos {
      let end=find_byte(src,pos,10)
      let line=src[pos..end]
      if line.len>0 {
        let eq=find_byte(line,0,61)
        if eq==0 || eq>=line.len-1 {
          ok=false
          break
        }
        match append_kv(file,line[0..eq],line[eq+1..line.len]) {
          Err(code) => {
            let ignored=cancel_new(file)
            return code
          },
          Ok => { kept=kept+1 }
        }
      }
      pos=if end<src.len then end+1 else end
    }
    commit_or_abort(file,ok && kept>0,kept)
  }
}
"""

F04_REF_V2 = F04_REF_V3.replace("fn append_kv(in file:NewFile,", "fn append_kv(file:NewFile,")


TASKS = [
    # --- Group 1: Diagnostics & Repair (6 tasks) ---
    {
        "id": "d01_order_states",
        "group": "diagnostics",
        "kind": "repair",
        "starter": D01_STARTER,
        "refs": {"v0.2.0": D01_REF, "v0.3.0": D01_REF},
        "statement": (
            "Repair the Slop program below so it compiles cleanly and passes all tests.\n\n"
            "Specification:\n"
            "- Read non-empty lines from stdin describing order states (`draft`, `cancelled`, or "
            "`quoted N`, `approved N`, `packed N`, `shipped N`, `delivered N`).\n"
            "- `state_code` maps the 7 variants in declaration order to `0..6` "
            "(`Draft=>0, Quoted=>1, Approved=>2, Packed=>3, Shipped=>4, Delivered=>5, Cancelled=>6`).\n"
            "- `billable` returns `0` for `Draft` and `Cancelled`, and `n` for the 5 payload variants.\n"
            "- `fee_amount(base, 10, 50, rush_bonus)` computes `min((base*10)/100 + rush_bonus, 50)` "
            "where `rush_bonus` is `5` when `base > 100` and `0` otherwise.\n"
            "- Print the sum of `state_code` values on line 1 and the sum of fees on line 2."
        ),
        "examples": [
            {"stdin": "draft\nquoted 120\ndelivered 80\ncancelled\n", "stdout": "12\n25\n"},
        ],
        "hidden": [
            {"stdin": "approved 50\npacked 200\nshipped 600\n", "stdout": "9\n80\n"},
            {"stdin": "draft\ncancelled\n", "stdout": "6\n0\n"},
            {"stdin": "quoted 100\napproved 101\npacked 500\nshipped 10\ndelivered 0\n", "stdout": "15\n76\n"},
        ],
    },
    {
        "id": "d02_window_billing",
        "group": "diagnostics",
        "kind": "repair",
        "starter": D02_STARTER,
        "refs": {"v0.2.0": D02_REF, "v0.3.0": D02_REF},
        "statement": (
            "Repair the Slop program below so it compiles cleanly and passes all tests.\n\n"
            "Specification:\n"
            "- Each non-empty stdin line is either `fast:X:Y` or `slow:X:Y` (ignore other lines).\n"
            "- `clamp_window(lo, hi, val, step, bonus)` clamps `val` into `[lo, hi]`, multiplies by `step`, and adds `bonus`.\n"
            "- `fast:X:Y` uses `lo=10, hi=100, val=X, step=Y, bonus=5`.\n"
            "- `slow:X:Y` uses `lo=5, hi=50, val=X, step=Y, bonus=1`.\n"
            "- Print the sum of all line scores."
        ),
        "examples": [
            {"stdin": "fast:20:3\nslow:40:2\n", "stdout": "146\n"},
        ],
        "hidden": [
            {"stdin": "fast:2:4\nslow:90:3\nother:1:1\n", "stdout": "196\n"},
            {"stdin": "fast:150:2\nslow:1:5\n", "stdout": "231\n"},
            {"stdin": "ignore\n", "stdout": "0\n"},
        ],
    },
    {
        "id": "d03_ledger_moves",
        "group": "diagnostics",
        "kind": "repair",
        "starter": D03_STARTER,
        "refs": {"v0.2.0": D03_REF, "v0.3.0": D03_REF},
        "statement": (
            "Repair the Slop program below so it compiles cleanly and passes all tests.\n\n"
            "Specification:\n"
            "- Each non-empty stdin line has `<KIND> <AMOUNT>` where `<KIND>` is one of "
            "`C` (Credit, +1), `D` (Debit, -1), `H` (Hold, 0), `R` (Refund, +1), or `F` (Fee, -1).\n"
            "- Entries with signed value `>= 0` go into `credits`; entries `< 0` go (as positive magnitudes) into `debits`.\n"
            "- Move both vectors to `archived_credits` and `archived_debits`, then print the net balance "
            "(`sum(archived_credits) - sum(archived_debits)`) on line 1 and the total entry count on line 2."
        ),
        "examples": [
            {"stdin": "C 100\nD 40\nH 25\nR 15\nF 5\n", "stdout": "70\n5\n"},
        ],
        "hidden": [
            {"stdin": "F 10\nD 20\n", "stdout": "-30\n2\n"},
            {"stdin": "H 99\nR 50\nC 50\n", "stdout": "100\n3\n"},
            {"stdin": "", "stdout": "0\n0\n"},
        ],
    },
    {
        "id": "d04_generic_dispatch",
        "group": "diagnostics",
        "kind": "repair",
        "starter": D04_STARTER,
        "refs": {"v0.2.0": D04_REF, "v0.3.0": D04_REF},
        "statement": (
            "Repair the Slop program below so it compiles cleanly and passes all tests.\n\n"
            "Specification:\n"
            "- Read one non-negative integer per non-empty line from stdin.\n"
            "- Clamp each value below at `10` using `pick(raw > 10, raw, 10)`.\n"
            "- Sum `scale_step(xs[i], i)` across all indices `0..xs.len` via `apply_all(vals, scale_step)`.\n"
            "- Print `sum` if `vals.len > 2`, else `0` (using `pick`)."
        ),
        "examples": [
            {"stdin": "5\n12\n20\n", "stdout": "48\n"},
        ],
        "hidden": [
            {"stdin": "5\n12\n", "stdout": "0\n"},
            {"stdin": "15\n15\n15\n15\n", "stdout": "72\n"},
            {"stdin": "0\n0\n0\n", "stdout": "36\n"},
        ],
    },
    {
        "id": "d05_protocol_frames",
        "group": "diagnostics",
        "kind": "repair",
        "starter": D05_STARTER,
        "refs": {"v0.2.0": D05_REF, "v0.3.0": D05_REF},
        "statement": (
            "Repair the Slop program below so it compiles cleanly and passes all tests.\n\n"
            "Specification:\n"
            "- Parse each non-empty stdin line into a `Frame`: `PING`, `PONG`, `RESET`, `CLOSE`, "
            "`DATA N`, `ACK N`, or `ERROR N`.\n"
            "- Control frames (`Ping`, `Pong`, `Reset`, `Close`) count toward `ctrl`; payload frames (`Data`, `Ack`, `Error`) do not.\n"
            "- `frame_weight` returns `1` for `Ping`/`Pong`, `0` for `Reset`/`Close`, and `n` for `Data(n)`/`Ack(n)`/`Error(n)`.\n"
            "- Print the control frame count on line 1 and the total weight on line 2."
        ),
        "examples": [
            {"stdin": "PING\nDATA 12\nACK 5\nCLOSE\n", "stdout": "2\n18\n"},
        ],
        "hidden": [
            {"stdin": "PONG\nRESET\nERROR 7\n", "stdout": "2\n8\n"},
            {"stdin": "DATA 10\nDATA 20\nACK 3\n", "stdout": "0\n33\n"},
            {"stdin": "PING\nPONG\nRESET\nCLOSE\n", "stdout": "4\n2\n"},
        ],
    },
    {
        "id": "d06_audit_pipeline",
        "group": "diagnostics",
        "kind": "repair",
        "starter": D06_STARTER,
        "refs": {"v0.2.0": D06_REF, "v0.3.0": D06_REF},
        "statement": (
            "Repair the Slop program below so it compiles cleanly and passes all tests.\n\n"
            "Specification:\n"
            "- Each non-empty stdin line begins with a severity tag (`INFO`, `WARN`, `ERROR`, `CRIT`, or `AUDIT`) "
            "optionally followed by a space and message.\n"
            "- Severity weights are `Info=>1, Warn=>2, Error=>5, Critical=>10, Audit=>3`.\n"
            "- Append `score:<total_score>\\n` and `count:<line_count>\\n` into the `ByteVec` report before moving it, "
            "then print the report."
        ),
        "examples": [
            {"stdin": "INFO start\nWARN slow\nCRIT halt\n", "stdout": "score:13\ncount:3\n"},
        ],
        "hidden": [
            {"stdin": "ERROR fail\nAUDIT ok\n", "stdout": "score:8\ncount:2\n"},
            {"stdin": "INFO a\nINFO b\nWARN c\nERROR d\nCRIT e\nAUDIT f\n", "stdout": "score:22\ncount:6\n"},
            {"stdin": "", "stdout": "score:0\ncount:0\n"},
        ],
    },
    # --- Group 2: Owning Tagged Unions (4 paired from-scratch tasks) ---
    {
        "id": "u01_packet_queue",
        "group": "owning_unions",
        "kind": "from_scratch",
        "refs": {"v0.2.0": U01_REF_V2, "v0.3.0": U01_REF_V3},
        "statement": (
            "Write a Slop program that manages a sequence of heterogeneous owned packets read as line commands from stdin:\n"
            "- `RAW <text>`: append a raw byte-buffer packet holding `<text>` (score = byte length of `<text>`).\n"
            "- `BATCH <n1,n2,...>`: append an owned integer-vector packet holding comma-separated signed `i64` values (score = sum of elements).\n"
            "- `MARK <n>`: append a scalar `i64` marker packet (score = `<n>`).\n"
            "- `PEEK <i>`: borrow packet at 0-based index `i` without removing it and print its score.\n"
            "- `TAKE <i>`: print the score of packet `i` and replace slot `i` with an empty packet (score 0).\n"
            "- `SUM`: print the sum of scores of all packets currently in the sequence.\n"
            "All indices are valid; ignore blank lines."
        ),
        "examples": [
            {
                "stdin": "RAW hello\nBATCH 10,-3,5\nMARK 4\nPEEK 0\nPEEK 1\nTAKE 1\nSUM\n",
                "stdout": "5\n12\n12\n9\n",
            },
        ],
        "hidden": [
            {
                "stdin": "BATCH -5,-10\nRAW abcdef\nTAKE 0\nPEEK 0\nSUM\n",
                "stdout": "-15\n0\n6\n",
            },
            {
                "stdin": "MARK 100\nRAW xy\nBATCH 1,2,3,4\nSUM\nTAKE 2\nTAKE 0\nSUM\n",
                "stdout": "112\n10\n100\n2\n",
            },
        ],
    },
    {
        "id": "u02_generic_slots",
        "group": "owning_unions",
        "kind": "from_scratch",
        "refs": {"v0.2.0": U02_REF_V2, "v0.3.0": U02_REF_V3},
        "statement": (
            "Write a Slop program managing 8 initially empty slots (indices `0..7`), each capable of holding an owned `Vec[i64]`.\n"
            "Commands on stdin (one per line):\n"
            "- `PUT <idx> <n1,n2,...>`: store a new owned `Vec[i64]` in slot `idx` (replacing any previous contents).\n"
            "- `LEN <idx>`: print the number of integers in slot `idx`, or `0` if empty.\n"
            "- `DRAIN <idx>`: print the sum of integers in slot `idx` (or `0` if empty) and leave slot `idx` empty.\n"
            "- `ACTIVE`: print the count of non-empty slots.\n"
            "All slot indices are in `0..7`; ignore blank lines."
        ),
        "examples": [
            {
                "stdin": "PUT 2 4,5,-1\nPUT 5 10\nACTIVE\nLEN 2\nDRAIN 2\nACTIVE\nLEN 2\n",
                "stdout": "2\n3\n8\n1\n0\n",
            },
        ],
        "hidden": [
            {
                "stdin": "ACTIVE\nDRAIN 0\nPUT 0 1,2,3\nPUT 0 -4,9\nLEN 0\nDRAIN 0\nDRAIN 0\n",
                "stdout": "0\n0\n2\n5\n0\n",
            },
            {
                "stdin": "PUT 7 100,-50\nPUT 1 7,8,9\nPUT 3 0\nACTIVE\nDRAIN 7\nDRAIN 3\nACTIVE\n",
                "stdout": "3\n50\n0\n1\n",
            },
        ],
    },
    {
        "id": "u03_nested_records",
        "group": "owning_unions",
        "kind": "from_scratch",
        "refs": {"v0.2.0": U03_REF_V2, "v0.3.0": U03_REF_V3},
        "statement": (
            "Write a Slop program that collects heterogeneous owned audit items from stdin into a `Vec`, "
            "prints their total weight, and then pops and prints each item in LIFO (reverse) order.\n"
            "Input lines:\n"
            "- `NOTE <text>`: owned `ByteVec` note; weight = `<text>.len`; prints `N:<text>`.\n"
            "- `GROUP <label> <n1,n2,...>`: owned record with `label:ByteVec` and `vals:Vec[usize]`; "
            "weight = `label.len + sum(vals)`; prints `G:<label>=<weight>`.\n"
            "- `TICK <n>`: scalar `usize`; weight = `<n>`; prints `T:<n>`.\n"
            "First print the total weight of all items, then pop every item and print its formatted line."
        ),
        "examples": [
            {
                "stdin": "NOTE hi\nGROUP db 10,20\nTICK 5\n",
                "stdout": "39\nT:5\nG:db=32\nN:hi\n",
            },
        ],
        "hidden": [
            {
                "stdin": "GROUP alpha 1,2,3\nNOTE ok\n",
                "stdout": "13\nN:ok\nG:alpha=11\n",
            },
            {
                "stdin": "TICK 0\nTICK 9\nGROUP x 4\n",
                "stdout": "14\nG:x=5\nT:9\nT:0\n",
            },
        ],
    },
    {
        "id": "u04_fallible_loader",
        "group": "owning_unions",
        "kind": "from_scratch",
        "refs": {"v0.2.0": U04_REF_V2, "v0.3.0": U04_REF_V3},
        "statement": (
            "Write a Slop program that parses each stdin line via a `Result`-returning helper into an entry that is either:\n"
            "- Blank line -> ignored.\n"
            "- Line starting with `#` -> owned `ByteVec` comment (accumulating `vec_len` of text after `#`).\n"
            "- Space-separated unsigned decimal tokens -> owned `Vec[i64]` row moved into a `Vec[Vec[i64]]`.\n"
            "If any token in a numeric line is not pure ASCII digits (0-9), stop immediately, print `ERR:<bad_token>`, "
            "and exit with status `1`.\n"
            "Otherwise, print 3 lines: number of numeric rows, total sum of all numbers across rows, and total comment byte count, "
            "and exit with status `0`."
        ),
        "examples": [
            {"stdin": "#hello\n10 20\n\n5 7 8\n#ab\n", "stdout": "2\n50\n7\n", "exit": 0},
            {"stdin": "1 2\n3 bad 4\n5\n", "stdout": "ERR:bad\n", "exit": 1},
        ],
        "hidden": [
            {"stdin": "#only comment\n\n", "stdout": "0\n0\n12\n", "exit": 0},
            {"stdin": "100 200 300\n#x\n1\n", "stdout": "2\n601\n1\n", "exit": 0},
            {"stdin": "10 -5\n", "stdout": "ERR:-5\n", "exit": 1},
        ],
    },
    # --- Group 3: Compile-time Linear NewFile (4 paired tasks) ---
    {
        "id": "f01_repair_early_abort",
        "group": "linear_newfile",
        "kind": "repair",
        "starter": F01_STARTER,
        "refs": {"v0.2.0": F01_REF, "v0.3.0": F01_REF},
        "statement": (
            "Repair the Slop staged-file program below so it compiles cleanly, closes the `NewFile` on every path, "
            "and passes all tests.\n\n"
            "Specification:\n"
            "- Arguments: `arg(0)` is the destination file path, `arg(1)` is the maximum number of lines (`limit`).\n"
            "- Stage `arg(0)` with `create_new`, writing each non-empty stdin line followed by `\\n`.\n"
            "- If a line starts with `BAD:`, call `cancel_new(file)`, print `cancelled:bad`, and exit with status `1` "
            "(destination must NOT exist).\n"
            "- If a non-empty line arrives after `limit` lines were already written, call `cancel_new(file)`, "
            "print `cancelled:limit`, and exit with status `1` (destination must NOT exist).\n"
            "- On any write error, call `cancel_new(file)` and exit with status `2`.\n"
            "- If all lines succeed, call `finish_new(file)`, print the number of written lines, and exit with status `0`."
        ),
        "examples": [
            {
                "args": ["out.txt", "3"],
                "stdin": "alpha\nbeta\n",
                "stdout": "2\n",
                "exit": 0,
                "expect_file": {"out.txt": "alpha\nbeta\n"},
            },
            {
                "args": ["out.txt", "3"],
                "stdin": "alpha\nBAD:oops\n",
                "stdout": "cancelled:bad\n",
                "exit": 1,
                "expect_absent": ["out.txt"],
            },
        ],
        "hidden": [
            {
                "args": ["out.txt", "2"],
                "stdin": "a\nb\nc\n",
                "stdout": "cancelled:limit\n",
                "exit": 1,
                "expect_absent": ["out.txt"],
            },
            {
                "args": ["out.txt", "2"],
                "stdin": "a\nb\n",
                "stdout": "2\n",
                "exit": 0,
                "expect_file": {"out.txt": "a\nb\n"},
            },
            {
                "args": ["out.txt", "5"],
                "stdin": "\n",
                "stdout": "0\n",
                "exit": 0,
                "expect_file": {"out.txt": ""},
            },
        ],
    },
    {
        "id": "f02_repair_use_after_close",
        "group": "linear_newfile",
        "kind": "repair",
        "starter": F02_STARTER,
        "refs": {"v0.2.0": F02_REF_V2, "v0.3.0": F02_REF_V3},
        "statement": (
            "Repair the Slop staged-file program below so it compiles cleanly and publishes the complete file.\n\n"
            "Specification:\n"
            "- Stage `arg(0)` with `create_new`, write every non-empty stdin line followed by `\\n`, "
            "then write the footer line `END:<count>\\n` (via `write_footer`) BEFORE calling `finish_new(file)`.\n"
            "- On any write error, cancel the staged file with `cancel_new(file)` and exit with status `2`.\n"
            "- On success, publish with `finish_new(file)` and exit with status `0`."
        ),
        "examples": [
            {
                "args": ["log.txt"],
                "stdin": "first\nsecond\n",
                "stdout": "",
                "exit": 0,
                "expect_file": {"log.txt": "first\nsecond\nEND:2\n"},
            },
        ],
        "hidden": [
            {
                "args": ["empty.txt"],
                "stdin": "",
                "stdout": "",
                "exit": 0,
                "expect_file": {"empty.txt": "END:0\n"},
            },
            {
                "args": ["one.txt"],
                "stdin": "hello\n\nworld\nthree\n",
                "stdout": "",
                "exit": 0,
                "expect_file": {"one.txt": "hello\nworld\nthree\nEND:3\n"},
            },
        ],
    },
    {
        "id": "f03_staged_filter",
        "group": "linear_newfile",
        "kind": "from_scratch",
        "refs": {"v0.2.0": F03_REF, "v0.3.0": F03_REF},
        "statement": (
            "Write a Slop program using `std.fs.{create_new,write_chunk,finish_new,cancel_new}` that filters stdin "
            "into a staged new file at `arg(0)` with max kept line count `arg(1)`:\n"
            "- Lines starting with `OK:` have the `OK:` prefix stripped and the remainder + `\\n` written to the staged file.\n"
            "- If writing an `OK:` line would exceed `limit`, cancel the staged file, print `limit`, and exit with status `1` "
            "(destination must not exist).\n"
            "- If any line starts with `ERR:`, cancel the staged file, print `aborted`, and exit with status `1` "
            "(destination must not exist).\n"
            "- Other lines are ignored.\n"
            "- If stdin finishes cleanly, publish with `finish_new`, print the count of kept lines, and exit with status `0`."
        ),
        "examples": [
            {
                "args": ["kept.txt", "3"],
                "stdin": "SKIP:x\nOK:one\nOK:two\n",
                "stdout": "2\n",
                "exit": 0,
                "expect_file": {"kept.txt": "one\ntwo\n"},
            },
            {
                "args": ["kept.txt", "3"],
                "stdin": "OK:one\nERR:boom\n",
                "stdout": "aborted\n",
                "exit": 1,
                "expect_absent": ["kept.txt"],
            },
        ],
        "hidden": [
            {
                "args": ["kept.txt", "1"],
                "stdin": "OK:a\nOK:b\n",
                "stdout": "limit\n",
                "exit": 1,
                "expect_absent": ["kept.txt"],
            },
            {
                "args": ["kept.txt", "2"],
                "stdin": "noise\nOK:hello\nmore\nOK:world\n",
                "stdout": "2\n",
                "exit": 0,
                "expect_file": {"kept.txt": "hello\nworld\n"},
            },
        ],
    },
    {
        "id": "f04_transfer_finalizer",
        "group": "linear_newfile",
        "kind": "from_scratch",
        "refs": {"v0.2.0": F04_REF_V2, "v0.3.0": F04_REF_V3},
        "statement": (
            "Write a Slop program using `std.fs.{NewFile,create_new,write_chunk,finish_new,cancel_new}` that reads "
            "`key=value` lines from stdin and stages them into `arg(0)`:\n"
            "- Write a helper that borrows/writes one `key=value\\n` record to the `NewFile`, and a separate finalizer "
            "helper that takes ownership of `NewFile` and either publishes it (`finish_new`) or cancels it (`cancel_new`).\n"
            "- Ignore empty lines. A non-empty line is valid iff it contains `=` with at least 1 byte before `=` and at least 1 byte after `=`.\n"
            "- If all non-empty lines are valid and at least 1 record was written, publish `arg(0)`, print the record count, and exit `0`.\n"
            "- If any non-empty line is malformed OR zero records were written, cancel the staged file (leaving `arg(0)` absent), "
            "print `discarded`, and exit `1`."
        ),
        "examples": [
            {
                "args": ["cfg.txt"],
                "stdin": "host=box\nport=8080\n",
                "stdout": "2\n",
                "exit": 0,
                "expect_file": {"cfg.txt": "host=box\nport=8080\n"},
            },
            {
                "args": ["cfg.txt"],
                "stdin": "host=box\nbadline\n",
                "stdout": "discarded\n",
                "exit": 1,
                "expect_absent": ["cfg.txt"],
            },
        ],
        "hidden": [
            {
                "args": ["cfg.txt"],
                "stdin": "\n\n",
                "stdout": "discarded\n",
                "exit": 1,
                "expect_absent": ["cfg.txt"],
            },
            {
                "args": ["cfg.txt"],
                "stdin": "a=1\n=missing\n",
                "stdout": "discarded\n",
                "exit": 1,
                "expect_absent": ["cfg.txt"],
            },
            {
                "args": ["cfg.txt"],
                "stdin": "k=v=extra\nmode=fast\n",
                "stdout": "2\n",
                "exit": 0,
                "expect_file": {"cfg.txt": "k=v=extra\nmode=fast\n"},
            },
        ],
    },
]

TASKS_BY_ID = {t["id"]: t for t in TASKS}
