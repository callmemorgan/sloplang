"""Independent blind corpus: a container-terminal operations archive.

Python 3.11+ standard library only.  Every byte, name and size is derived
from ``seed`` (plus ``large``/``scale``); nothing depends on the clock, the
user, the host or directory enumeration order.
"""

from __future__ import annotations

import json
import os
import random
from datetime import date, timedelta
from pathlib import Path

__all__ = ["generate"]

_EPOCH = date(2030, 1, 1)

_CARRIERS = (
    ("Meridian Line", "MRD"), ("Kestrel Shipping", "KST"), ("Orca Continental", "ORC"),
    ("Baltic Arrow", "BAA"), ("Pelagos Freight", "PLG"), ("Tasman Ocean", "TSM"),
    ("Sable Maritime", "SBL"), ("Corvid Lines", "CRV"), ("Halyard Express", "HLY"),
    ("Isthmus Feeder", "ITF"),
)
_ADJ = ("NORDIC", "AMBER", "COBALT", "SILVER", "NORTHERN", "PACIFIC", "GRANITE", "SWIFT",
        "IRON", "CORAL", "WESTERN", "MISTRAL", "POLAR", "CRIMSON", "EMERALD", "HARBOR")
_NOUN = ("HERON", "TIDE", "MERIDIAN", "PETREL", "FALCON", "VOYAGER", "CURRENT", "BEACON",
         "ALBATROSS", "SPIRIT", "HORIZON", "OSPREY", "CORMORANT", "STAR", "LANTERN", "GALE")
_FLAGS = ("PA", "LR", "MH", "SG", "MT", "HK", "BS", "CY", "PT", "DK", "NO", "GR")
_PORTS = ("NLRTM", "DEHAM", "BEANR", "GBFXT", "ESVLC", "ITGOA", "SGSIN", "CNSHA", "USNYC",
          "BRSSZ", "ZADUR", "AEJEA", "MAPTM", "PLGDN", "SEGOT", "FIHEL")
_ISO = ("22G1", "45G1", "42G1", "45R1", "22R1", "22T6", "45U1", "22P1", "L5G1")
_STATUS = ("LOADED", "DISCHARGED", "LOADED", "DISCHARGED", "HOLD", "ROB", "SHIFTED")
_HAZ = ("", "", "", "", "", "", "", "", "3", "8", "2.1", "6.1", "9", "4.1")
_SETPOINTS = (-25.0, -18.0, -1.5, 2.0, 4.0, 13.0)
_INSPECTORS = ("A. Okafor", "M. Lindqvist", "R. Tanaka", "S. Moreau", "J. Alvarez",
               "P. Nowak", "K. Mensah", "L. Ferreira", "D. Kowalczyk", "H. Saarinen")
_BROKERS = ("Dockside Customs BV", "Pilot Clearance Ltd", "Quayline Brokers",
            "Anchor Trade Services", "Bollard & Sons", "Wharfgate Agency")
_HAULIERS = ("Kade Haulage", "Northline Trucking", "Polder Logistics", "Estuary Transport",
             "Ridgeway Freight")
_EQUIP = (("quay-crane", "QC", 14), ("rtg", "RTG", 40), ("straddle", "SC", 60),
          ("reach-stacker", "RS", 18), ("terminal-tractor", "TT", 90))
_SERVICES = ("gate-svc", "edi-svc", "yard-planner", "berth-planner", "billing", "reefer-mon",
             "vgm-svc", "customs-bridge")
_EDI_ERR = ("E-EDI-401", "E-EDI-402", "E-EDI-417", "E-EDI-431", "E-EDI-450")
_JAVA = ("Parser", "Segment", "Baplie", "Coprar")
_JMETH = ("parse", "read", "validate", "next")
_DAMAGE = ("dent on left side panel", "hole in roof near door end", "corner casting cracked",
           "door seal torn", "forklift pocket deformed", "bottom rail bent",
           "minor scratches only", "label residue, no damage")
_MOVES = ("LOAD", "DSCH", "LOAD", "DSCH", "RESTOW")
_LEDGER_MOVES = ("LOAD", "DSCH", "LOAD", "DSCH", "RESTOW", "HATCH")
_SPREADER = ("SINGLE", "SINGLE", "TWIN", "TANDEM")
_TIERS = ("02", "04", "06", "08", "82", "84", "86", "88")
_ALARMS = ("SPR-LOCK", "HOIST-OVL", "TROL-SKEW", "WIND")

# ISO 6346 check digit tables.
_LETTER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   (10, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 23, 24, 25, 26,
                    27, 28, 29, 30, 31, 32, 34, 35, 36, 37, 38)))
_HI = [sum(int(c) << (4 + i) for i, c in enumerate("%03d" % n)) for n in range(1000)]
_LO = [sum(int(c) << (7 + i) for i, c in enumerate("%03d" % n)) for n in range(1000)]


class _Gen:
    """Fast deterministic helpers bound to one ``random.Random`` stream."""

    def __init__(self, key: str) -> None:
        self.rng = random.Random(key)
        self.r = self.rng.random
        self._days: dict[int, str] = {}

    def i(self, n: int) -> int:  # 0 <= i < n
        return int(self.r() * n)

    def rng_(self, lo: int, hi: int) -> int:  # lo <= x < hi
        return lo + int(self.r() * (hi - lo))

    def c(self, seq):
        return seq[int(self.r() * len(seq))]

    def cont(self, owner: str) -> str:
        n = int(self.r() * 1_000_000)
        pre = _PREFIX.get(owner)
        if pre is None:
            pre = _PREFIX[owner] = sum(_LETTER[ch] << i for i, ch in enumerate(owner + "U"))
        return "%sU%06d%d" % (owner, n, (pre + _HI[n // 1000] + _LO[n % 1000]) % 11 % 10)

    def day(self, sec: int) -> str:
        d = sec // 86400
        s = self._days.get(d)
        if s is None:
            s = self._days[d] = (_EPOCH + timedelta(days=d)).isoformat()
        return s

    def ts(self, sec: int) -> str:
        rem = sec % 86400
        return "%sT%02d:%02d:%02dZ" % (self.day(sec), rem // 3600, rem // 60 % 60, rem % 60)

    def ts_space_ms(self, msec: int) -> str:
        sec, ms = divmod(msec, 1000)
        rem = sec % 86400
        return "%s %02d:%02d:%02d.%03d" % (self.day(sec), rem // 3600, rem // 60 % 60, rem % 60, ms)


_PREFIX: dict[str, int] = {}


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


class _Sizes:
    def __init__(self, large: bool, scale: float) -> None:
        f = scale if large else scale * 0.03
        self.f = f
        self.large = large
        self.berths = None if large else 3
        self.calls_per_berth = max(3, round(78 * f))
        self.manifest_rows = (max(12, round(200 * f)), max(30, round(480 * f)))
        self.crane_lines = (max(15, round(240 * f)), max(70, round(640 * f)))
        self.customs_entries = (max(4, round(20 * f)), max(8, round(70 * f)))
        self.photos = (1, 6) if large else (1, 3)
        self.tos_files = 8 if large else 3
        self.tos_lines = max(4500, round(200_000 * f))
        self.gate_months = 6 if large else 2
        self.gate_lines = max(400, round(8_000 * f))
        self.vessels = max(30, round(700 * f))
        self.moves = max(6000, round(250_000 * f))
        self.reefer_units = max(12, round(260 * f))
        self.reefer_samples = max(30, round(180 * f))
        self.shift_days = max(20, round(1400 * f))
        self.equip_scale = 1.0 if large else 0.12
        self.thumbs = max(20, round(900 * f))


def generate(root: Path, *, seed: int, large: bool, scale: float = 1.0) -> None:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    sz = _Sizes(large, scale)
    g = _Gen(f"terminal-archive:{seed}")
    owners = list(_CARRIERS)
    g.rng.shuffle(owners)
    start = g.rng_(0, 900) * 86400  # seconds since _EPOCH

    vessels = _gen_vessels(root, _Gen(f"{seed}:vessels"), sz, start)
    _gen_berths(root, _Gen(f"{seed}:berths"), sz, start, owners, vessels)
    _gen_tos(root, _Gen(f"{seed}:tos"), sz, start, owners)
    _gen_gate(root, _Gen(f"{seed}:gate"), sz, start, owners)
    _gen_ledger(root, _Gen(f"{seed}:ledger"), sz, start, owners)
    _gen_reefer(root, _Gen(f"{seed}:reefer"), sz, start, owners)
    _gen_shifts(root, _Gen(f"{seed}:shifts"), sz, start)
    _gen_equipment(root, _Gen(f"{seed}:equipment"), sz, start)
    _gen_misc(root, _Gen(f"{seed}:misc"), sz)


def _gen_vessels(root: Path, g: _Gen, sz: _Sizes, start: int) -> list[dict]:
    reg = root / "registry"
    reg.mkdir()
    out = []
    used = set()
    for _ in range(sz.vessels):
        while True:
            name = f"{g.c(_ADJ)} {g.c(_NOUN)}"
            if g.r() < 0.35:
                name += " " + g.c(("I", "II", "III", "IV", "V"))
            if name not in used:
                used.add(name)
                break
        calls = []
        for _ in range(g.i(7)):
            eta = start + g.i(24 * 300) * 3600
            calls.append({
                "berth": "B%02d" % g.rng_(1, 11),
                "eta": g.ts(eta),
                "etd": g.ts(eta + g.rng_(10, 60) * 3600),
                "moves": g.rng_(80, 3200),
                "delayed": g.r() < 0.2,
            })
        out.append({
            "imo": "IMO" + str(9_100_000 + g.i(800_000)),
            "name": name,
            "flag": g.c(_FLAGS),
            "operator": g.c(_CARRIERS)[0],
            "teu_capacity": g.c((1100, 1700, 2500, 4200, 6500, 8800, 11000, 14000, 18000, 23000)),
            "built": g.rng_(1998, 2029),
            "ice_class": g.c((None, None, None, "1A", "1B", "1C")),
            "calls": calls,
        })
    doc = {"schema": "vessel-registry/3", "count": len(out), "vessels": out}
    _write(reg / "vessels.json", json.dumps(doc, indent=2) + "\n")
    carriers = [{"name": n, "owner_code": c + "U", "scac": c + g.c("XQZ"),
                 "alliance": g.c(("Gemini Arc", "Tidewater", "Independent")),
                 "credit_days": g.c((15, 30, 45, 60))} for n, c in _CARRIERS]
    _write(reg / "carriers.json", json.dumps(carriers, indent=1) + "\n")
    return out


def _gen_berths(root, g: _Gen, sz, start, owners, vessels):
    base = root / "berths"
    base.mkdir()
    nberths = sz.berths or g.rng_(8, 12)
    for b in range(1, nberths + 1):
        bdir = base / ("B%02d" % b)
        bdir.mkdir()
        spread = sz.calls_per_berth // 5
        ncalls = max(3, sz.calls_per_berth + g.rng_(-spread, spread + 1))
        t = start + g.i(72) * 3600
        names = []
        for c in range(ncalls):
            t += g.rng_(20, 90) * 3600
            v = g.c(vessels)
            voyage = "%03d%s" % (g.rng_(100, 999), g.c("NSEW"))
            name = f"{g.day(t)}_{v['name'].lower().replace(' ', '-')}_{voyage}"
            while name in names:
                name += "x"
            names.append(name)
            cdir = bdir / name
            cdir.mkdir()
            _gen_call(cdir, g, sz, t, owners, v, b, c)
        os.symlink(names[-1], bdir / "latest")


def _gen_call(cdir: Path, g: _Gen, sz, t, owners, vessel, berth, idx):
    weights = list(range(len(owners), 0, -1))
    cum = []
    acc = 0
    for w in weights:
        acc += w
        cum.append(acc)
    total_w = acc

    def owner():
        x = g.r() * total_w
        for k, cw in enumerate(cum):
            if x < cw:
                return owners[k]
        return owners[-1]

    nrows = g.rng_(sz.manifest_rows[0], sz.manifest_rows[1] + 1)
    conts = []
    lines = ["container,iso_type,carrier,pol,pod,weight_kg,status,hazmat_class,reefer_setpoint_c,seal"]
    for r in range(nrows):
        carrier, code = owner()
        cid = g.cont(code)
        conts.append((cid, carrier))
        iso = g.c(_ISO)
        status = "HOLD" if (idx % 4 == 0 and r == 1) else g.c(_STATUS)
        reefer = "%.1f" % g.c(_SETPOINTS) if iso[2] == "R" else ""
        lines.append("%s,%s,%s,%s,%s,%d,%s,%s,%s,SL%07d" % (
            cid, iso, carrier, g.c(_PORTS), g.c(_PORTS), g.rng_(2100, 32500), status,
            g.c(_HAZ), reefer, g.i(10_000_000)))
    _write(cdir / "manifest.csv", "\n".join(lines) + "\n")

    for q in range(g.rng_(1, 4)):
        qc = "QC%02d" % g.rng_(1, 15)
        tt = t + g.i(90) * 60
        out = []
        n = g.rng_(sz.crane_lines[0], sz.crane_lines[1] + 1)
        estop_at = g.i(n) if (g.r() < 0.3 or (idx % 3 == 0 and q == 0)) else -1
        for i in range(n):
            tt += g.rng_(45, 240)
            cid = g.c(conts)[0]
            if i == estop_at:
                out.append(f"{g.ts(tt)} {qc} EMERGENCY STOP source={g.c(('cabin', 'ground', 'remote'))} "
                           f"operator=op{g.rng_(100, 999)}")
                tt += g.rng_(60, 900)
                out.append(f"{g.ts(tt)} {qc} RESET by=supervisor ack=YES")
                continue
            if g.r() < 0.025:
                out.append(f"{g.ts(tt)} {qc} ALARM code={g.c(_ALARMS)}-{g.rng_(100, 400)} cntr={cid} "
                           f"severity={g.c(('minor', 'major'))}")
                continue
            out.append("%s %s move=%s cntr=%s bay=%02d row=%02d tier=%s cycle_s=%d spreader=%s" % (
                g.ts(tt), qc, g.c(_MOVES), cid, g.rng_(1, 60), g.i(20), g.c(_TIERS),
                g.rng_(55, 240), g.c(_SPREADER)))
        _write(cdir / f"crane-{qc.lower()}-{q}.log", "\n".join(out) + "\n")

    entries = []
    has_held = g.r() < 0.4 or idx % 5 == 1
    for e in range(g.rng_(sz.customs_entries[0], sz.customs_entries[1] + 1)):
        cid, carrier = g.c(conts)
        st = "held" if (has_held and e == 0) else g.c(("cleared", "cleared", "cleared", "inspect"))
        entries.append({
            "container": cid,
            "carrier": carrier,
            "status": st,
            "broker": g.c(_BROKERS),
            "duty_eur": round(g.r() * 9000, 2),
            "hs_codes": sorted(g.rng.sample(("8471", "8708", "0303", "6403", "9403", "3004",
                                             "8517", "2204", "7308"), g.rng_(1, 4))),
        })
    doc = {"call": cdir.name, "berth": "B%02d" % berth, "vessel": vessel["name"], "imo": vessel["imo"],
           "lodged": g.ts(t - g.rng_(6, 72) * 3600), "entries": entries}
    _write(cdir / "customs.json", json.dumps(doc, indent=2) + "\n")

    notes = [f"# Call report {cdir.name}", "", f"Vessel: {vessel['name']} ({vessel['imo']}), berth B{berth:02d}",
             f"Inspector: {g.c(_INSPECTORS)}", "", "## Observations", ""]
    for _ in range(g.rng_(3, 10)):
        notes.append(f"- {g.c(conts)[0]}: {g.c(_DAMAGE)}")
    if idx % 2 == 0:
        notes.append(f"- {g.c(conts)[0]}: Damage confirmed, photos attached")
    notes += ["", "## Follow-up", ""]
    for _ in range(g.rng_(1, 5)):
        notes.append(f"- [{g.c(' x ')}] reseal {g.c(conts)[0]} before release")
    notes.append("")
    _write(cdir / "notes.md", "\n".join(notes))

    first = berth == 1 and idx == 0
    if first or g.r() < 0.15:
        extra = f"possible hole in roof on {g.c(conts)[0]}\n" if g.r() < 0.5 else ""
        _write(cdir / ".draft-notes.md", f"draft by {g.c(_INSPECTORS)}\n{extra}TODO: verify seal numbers\n")

    ph = cdir / "photos"
    ph.mkdir()
    for p in range(g.rng_(sz.photos[0], sz.photos[1] + 1)):
        data = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + g.rng.randbytes(g.rng_(1500, 9000)) + b"\xff\xd9"
        (ph / f"IMG_{g.rng_(1000, 9999)}_{p}.jpg").write_bytes(data)
    if first or g.r() < 0.08:
        (ph / f"upload-{g.rng_(100, 999)}.partial").write_bytes(g.rng.randbytes(g.rng_(100, 800)))
    if (berth == 2 and idx == 0) or g.r() < 0.1:
        (cdir / "pending").mkdir()
    if (berth == 1 and idx == 1) or g.r() < 0.12:
        (cdir / "ACK").write_bytes(b"")


def _gen_tos(root, g: _Gen, sz, start, owners):
    d = root / "tos"
    d.mkdir()
    per = sz.tos_lines // sz.tos_files
    for f in range(sz.tos_files):
        ms = (start + f * 7 * 86400) * 1000
        out = []
        for _ in range(per):
            ms += g.rng_(5, 4000)
            stamp = g.ts_space_ms(ms)
            svc = g.c(_SERVICES)
            r = g.r()
            carrier, code = g.c(owners)
            cid = g.cont(code)
            if r < 0.30:
                out.append(f"{stamp} DEBUG [{svc}] cache hit key=yard:{g.rng_(1, 40)}:{g.rng_(1, 300)}")
            elif r < 0.86:
                out.append("%s INFO  [%s] txn=T%07d cntr=%s lane=G%02d result=OK latency_ms=%d" % (
                    stamp, svc, g.i(10 ** 7), cid, g.rng_(1, 17), g.rng_(2, 400)))
            elif r < 0.975:
                if g.r() < 0.5:
                    out.append(f"{stamp} WARN  [{svc}] slow response upstream=vgm latency_ms={g.rng_(800, 9000)} cntr={cid}")
                else:
                    out.append(f"{stamp} WARN  [{svc}] VGM missing for {cid} carrier=\"{carrier}\" retry={g.rng_(1, 5)}")
            else:
                out.append(f"{stamp} ERROR [{svc}] {g.c(_EDI_ERR)} rejected BAPLIE segment LOC+147 for {cid}")
                out.append(f"java.lang.IllegalStateException: segment {g.rng_(1, 9999)} out of order")
                for _ in range(g.rng_(2, 5)):
                    cls = g.c(_JAVA)
                    out.append(f"    at com.portline.edi.{cls}.{g.c(_JMETH)}({cls}.java:{g.rng_(20, 900)})")
        _write(d / ("terminal-%02d.log" % (f + 1)), "\n".join(out) + "\n")
    arch = d / "archive"
    arch.mkdir()
    for f in range(3):
        n = 50 + g.i(50)
        _write(arch / ("terminal-old-%d.log" % f),
               "".join(f"2029-12-0{f + 1} 00:00:0{i % 10}.000 ERROR [legacy] {g.c(_EDI_ERR)} archived entry {i}\n"
                       for i in range(n)))
    _write(d / ".ignore", "archive/\n*.tmp\n")
    _write(d / "rotate.tmp", f"partial rotation buffer ERROR E-EDI-450 seq={g.i(10 ** 6)}\n")


def _gen_gate(root, g: _Gen, sz, start, owners):
    d = root / "gate"
    d.mkdir()
    for m in range(sz.gate_months):
        t = start + 30 * 86400 * m
        lines = []
        for i in range(sz.gate_lines + g.i(sz.gate_lines // 10 + 1)):
            t += g.rng_(5, 200)
            carrier, code = g.c(owners)
            teu = g.c((1, 2, 2))
            w = g.rng_(2200, 34000 if teu == 2 else 28000)
            flags = []
            if w > 30480:
                flags.append("OVERWEIGHT")
            if g.r() < 0.04:
                flags.append("SEAL_MISMATCH")
            if g.r() < 0.03:
                flags.append("OOG")
            if g.r() < 0.05:
                flags.append("REEFER_ALARM")
            direction = g.c(("IN", "OUT"))
            rec = {
                "txn": "G%08d" % (m * 10 ** 6 + i),
                "ts": g.ts(t),
                "lane": "G%02d" % g.rng_(1, 17),
                "dir": direction,
                "truck": "TRK-%05d" % g.i(100000),
                "haulier": g.c(_HAULIERS),
                "container": g.cont(code),
                "carrier": carrier,
                "teu": teu,
                "weight_kg": w,
                "dwell_min": g.rng_(1, 600) if direction == "OUT" else None,
                "seal": {"number": "SL%07d" % g.i(10 ** 7), "intact": "SEAL_MISMATCH" not in flags},
                "flags": flags,
            }
            lines.append(json.dumps(rec, separators=(",", ":")))
        _write(d / ("m%02d.ndjson" % (m + 1)), "\n".join(lines) + "\n")
    _write(d / "README.txt", "Gate transactions, one JSON object per line, UTC timestamps.\n")


def _gen_ledger(root, g: _Gen, sz, start, owners):
    d = root / "ledger"
    d.mkdir()
    rows = ["move_id,ts,berth,crane,container,move_type,teu,duration_s,operator,shift"]
    t = start
    ops = [f"op{n}" for n in g.rng.sample(range(100, 999), 60)]
    for i in range(sz.moves):
        t += g.rng_(1, 40)
        _carrier, code = g.c(owners)
        rows.append("M%08d,%s,B%02d,QC%02d,%s,%s,%d,%d,%s,%s" % (
            i, g.ts(t), g.rng_(1, 11), g.rng_(1, 15), g.cont(code), g.c(_LEDGER_MOVES),
            g.c((1, 2, 2)), g.rng_(40, 400), g.c(ops), "ABC"[t % 86400 // 28800]))
    _write(d / "moves.csv", "\n".join(rows) + "\n")
    tariff = ["code\tdescription\tunit\trate_eur"]
    for code, desc, unit in (("THC20", "Terminal handling 20ft", "box"), ("THC40", "Terminal handling 40ft", "box"),
                             ("STO", "Storage per day", "teu-day"), ("REEF", "Reefer plug-in", "box-day"),
                             ("HAZ", "Dangerous goods surcharge", "box"), ("RST", "Restow", "move"),
                             ("SCAN", "X-ray scan", "box"), ("WGH", "VGM weighing", "box")):
        tariff.append(f"{code}\t{desc}\t{unit}\t{5 + g.r() * 295:.2f}")
    _write(d / "tariff.tsv", "\n".join(tariff) + "\n")


def _gen_reefer(root, g: _Gen, sz, start, owners):
    d = root / "reefer"
    d.mkdir()
    rows = ["unit\tts\tsetpoint_c\tsupply_c\treturn_c\tpower\talarm"]
    for u in range(sz.reefer_units):
        cid = g.cont(g.c(owners)[1])
        sp = g.c(_SETPOINTS)
        t = start + g.i(600) * 60
        faulty = u == 0 or g.r() < 0.15
        for s in range(sz.reefer_samples):
            t += 900
            drift = (1.5 + g.r() * 4.5) if faulty and s % 9 == 4 else (g.r() * 1.2 - 0.6)
            power = "OFF" if faulty and s % 17 == 3 else "ON"
            alarm = g.c(("AL05", "AL22", "AL61")) if drift > 1.5 else "-"
            rows.append("%s\t%s\t%.1f\t%.1f\t%.1f\t%s\t%s" % (
                cid, g.ts(t), sp, sp + drift, sp + drift + 0.5 + g.r() * 2, power, alarm))
    _write(d / "readings.tsv", "\n".join(rows) + "\n")


def _gen_shifts(root, g: _Gen, sz, start):
    d = root / "shifts"
    d.mkdir()
    out = [f"Shift log book, {sz.shift_days} days", ""]
    for day in range(sz.shift_days):
        ds = g.day(start + day * 86400)
        for shift in "ABC":
            out.append(f"=== BEGIN SHIFT {shift} {ds} ===")
            out.append(f"supervisor: {g.c(_INSPECTORS)}")
            out.append(f"moves: {g.rng_(300, 2400)}")
            out.append(f"gross_crane_rate: {18 + g.r() * 20:.1f}")
            for _ in range(g.i(5) if day else 2):
                out.append(f"incident: {g.c(('near miss', 'spill', 'twistlock dropped', 'lashing failure', 'power dip'))}"
                           f" at {g.c(('quay', 'yard', 'gate', 'reefer rack'))} block {g.c('ABCDEFGH')}{g.rng_(1, 30)}")
            out.append("=== END SHIFT ===")
            out.append("")
            out.append(f"handover note: {g.c(('quiet', 'busy', 'weather hold', 'berth window change'))}")
            out.append(f"incident: none reported after handover")
            out.append("")
    _write(d / "shift-reports.txt", "\n".join(out))


def _gen_equipment(root, g: _Gen, sz, start):
    d = root / "equipment"
    d.mkdir()
    for kind, prefix, count in _EQUIP:
        kd = d / kind
        kd.mkdir()
        for n in range(max(2, round(count * sz.equip_scale))):
            body = [
                "[general]",
                f"id = {prefix}{n + 1:02d}",
                f"model = {g.c(('Liebherr-like', 'ZPMC-like', 'Konecranes-like', 'Kalmar-like'))} {g.rng_(100, 999)}",
                f"commissioned = {g.rng_(2005, 2029)}",
                f"electric = {g.c(('true', 'false'))}",
                "",
                "[limits]",
                f"max_load_t = {g.c((40, 45, 50, 65, 80))}",
                f"max_wind_ms = {g.rng_(18, 28)}",
                "",
                "[maintenance]",
                f"last_service = {g.day(start - g.rng_(1, 400) * 86400)}",
                f"interval_days = {g.c((90, 180, 365))}",
                f"status = {g.c(('ok', 'ok', 'ok', 'due', 'overdue', 'out_of_service'))}",
                "",
            ]
            _write(kd / f"{prefix.lower()}{n + 1:02d}.conf", "\n".join(body))
    sd = d / "scripts"
    sd.mkdir()
    for name in ("export-telemetry.sh", "rotate-logs.sh", "check-plcs.sh"):
        p = sd / name
        _write(p, "#!/bin/sh\n# maintenance helper (never executed by the workloads)\necho noop\n")
        os.chmod(p, 0o755)
    _write(sd / "README", "Helper scripts for the maintenance crew.\n")


def _gen_misc(root, g: _Gen, sz):
    cache = root / ".cache"
    thumbs = cache / "thumbs"
    thumbs.mkdir(parents=True)
    _write(cache / "CACHEDIR.TAG", "Signature: 8a477f597d28d172789f06886806bc55\n"
                                   "# This file is a cache directory tag created by the photo indexer.\n")
    names = set()
    while len(names) < sz.thumbs:
        names.add("%08x" % g.i(16 ** 8))
    for name in sorted(names):
        (thumbs / f"{name}.thumb").write_bytes(g.rng.randbytes(g.rng_(200, 1500)))
    tmp = root / "tmp"
    tmp.mkdir()
    for i in range(5):
        _write(tmp / f"import-{i}.csv", "container,status\n" + "".join(
            f"{g.cont('TMP')},HOLD\n" for _ in range(20 + g.i(10))))
    _write(root / ".ignore", "tmp/\n*.partial\n")
    _write(root / "README.md", "# Terminal operations archive\n\nSynthetic data; see registry/ for vessels.\n")
