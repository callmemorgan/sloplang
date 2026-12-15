"""Deterministic fixture generator for the release-validation workloads.

The tree models the working directory of a (fictional) container-port
operator called "Tidewater": a source monorepo, service and access logs,
structured operational data and exported reports.  Everything is derived
from the seed with the standard library only; no clocks, no environment.

    generate(root, large=False, seed=1)   # ~2 MiB, < 400 files
    generate(root, large=True, seed=1)    # ~150 MiB, ~7700 files
"""

from __future__ import annotations

import json
import pathlib
import random

__all__ = ["generate"]

# ----------------------------------------------------------------- profiles

_PROFILES = {
    True: dict(
        nsvc=14, nlib=6, pkgs=(6, 10), files=(14, 26), docs=420,
        log_svcs=10, log_days=12, log_lines=2900,
        acc_hosts=2, acc_days=14, acc_lines=5600,
        audit_days=14, audit_lines=3000,
        gate_days=14, gate_recs=5400, vessels=5200, manifests=1500,
        bill_months=6, terminals=4, bill_rows=7600,
        yard_weeks=13, yard_rows=13600, assets=60, customers=900,
    ),
    False: dict(
        nsvc=3, nlib=1, pkgs=(2, 3), files=(6, 9), docs=14,
        log_svcs=3, log_days=4, log_lines=90,
        acc_hosts=1, acc_days=4, acc_lines=300,
        audit_days=4, audit_lines=200,
        gate_days=4, gate_recs=180, vessels=150, manifests=44,
        bill_months=2, terminals=4, bill_rows=150,
        yard_weeks=3, yard_rows=260, assets=4, customers=120,
    ),
}

# ------------------------------------------------------------------- pools

SERVICES = [
    ("berth-scheduler", "go"), ("customs-gateway", "py"), ("ops-console", "ts"),
    ("crane-telemetry", "go"), ("billing-core", "py"), ("gate-control", "go"),
    ("yard-planner", "py"), ("vessel-tracker", "go"), ("manifest-ingest", "py"),
    ("reefer-monitor", "go"), ("tariff-engine", "py"), ("notify-hub", "ts"),
    ("edi-bridge", "py"), ("pilotage-desk", "ts"),
]
LIBS = [
    ("portkit", "go"), ("tidelib", "py"), ("ui-kit", "ts"),
    ("edifact", "py"), ("geofence", "go"), ("api-client", "ts"),
]
NOUNS = [
    "Berth", "Vessel", "Container", "Crane", "Gate", "Tariff", "Invoice",
    "Manifest", "Reefer", "Pilot", "Yard", "Slot", "Booking", "Customs",
    "Seal", "Voyage", "Carrier", "Truck", "Hold", "Lane", "Tug", "Quay",
    "Stack", "Permit", "Window", "Shift", "Roster", "Weighbridge",
]
VERBS = [
    "Allocate", "Release", "Validate", "Reconcile", "Schedule", "Fetch",
    "Publish", "Parse", "Compute", "Assign", "Resolve", "Sync", "Load",
    "Flush", "Normalize", "Audit", "Reserve", "Cancel", "Merge", "Export",
    "Import", "Verify", "Rebalance", "Notify",
]
PKGS = [
    "allocation", "auth", "billing", "cache", "calendar", "clearance",
    "config", "dispatch", "events", "export", "gateway", "handlers",
    "ingest", "ledger", "metrics", "models", "notify", "planner", "queue",
    "rates", "reports", "routing", "rules", "scheduler", "storage",
    "telemetry", "tracking", "validation", "webhooks", "workers",
]
AUTHORS = [
    "mkovac", "jtan", "aokafor", "lindqvist", "rpatel", "sdubois", "hnakamura",
    "ebrandt", "ccosta", "ymorales", "tfitz", "gwen", "ivanov", "nasser",
]
ADJ = [
    "stale", "partial", "duplicate", "overlapping", "expired", "pending",
    "malformed", "unassigned", "oversized", "late", "idle", "locked",
    "orphaned", "provisional", "mismatched", "throttled",
]
TASKS = [
    "handle {a} {n} records", "drop the {a} {n} fallback",
    "retry when the {n} lookup is {a}", "cover {a} {n} windows in tests",
    "move {n} parsing behind the feature flag", "remove once {n} v1 is gone",
    "paginate {a} {n} results", "emit a metric for {a} {n} events",
    "avoid double counting {a} {n} rows", "make the {n} timeout configurable",
    "validate {n} ids before the write", "cache {a} {n} lookups per request",
]
REASONS = [
    "connection reset by peer", "deadline exceeded", "upstream returned 503",
    "lock wait timeout", "invalid checksum", "schema mismatch",
    "permission denied", "record not found", "duplicate key",
    "payload too large", "circuit open", "tls handshake timeout",
]
ERR_CODES = [
    "E1007", "E1203", "E2041", "E2210", "E3008", "E3115", "E4102", "E4477",
    "E5020", "E5301", "E6012", "E7733", "E8104", "E9001",
]
ENV_KEYS = [
    "TW_BERTH_TIMEOUT_MS", "TW_GATE_MAX_QUEUE", "TW_CUSTOMS_ENDPOINT",
    "TW_DB_POOL_SIZE", "TW_CACHE_TTL_S", "TW_LOG_LEVEL", "TW_EDI_BATCH",
    "TW_REEFER_ALARM_C", "TW_RETRY_BUDGET", "TW_TARIFF_REGION",
    "TW_YARD_BLOCKS", "TW_NOTIFY_WEBHOOK", "TW_FEATURE_PREBOOK",
    "TW_METRICS_ADDR", "TW_SESSION_SECRET", "TW_QUEUE_URL",
]
TABLES = [
    "berth_slots", "vessel_calls", "gate_transactions", "invoices",
    "invoice_lines", "containers", "crane_moves", "tariff_rules",
    "customs_holds", "reefer_readings", "truck_bookings", "audit_log",
]
TERMINALS = ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"]
CARRIERS = [
    "Nordhaven Lines", "Blue Meridian", "Pacific Crest Shipping", "Aldwick",
    "Sato & Daughters", "Côte Azur Maritime", "Kestrel Feeder", "Örnen Rederi",
    "Halcyon Bulk", "Tramontane", "Yarrow Ocean", "Brightwater",
    "Castellane", "Meridiano Sur", "Fjordlink", "Qasr Marine",
]
HAULIERS = [
    "Redline Haulage", "Dockside Freight", "Müller Spedition", "Ashby Transport",
    "Peña Logística", "Northgate Cartage", "Ironbridge", "Swift & Sons",
    "Larkfield Trucking", "Baywater Drayage", "Korrin Lines", "Oakmere",
    "Transportes Júcar", "Hollis Bros", "Vantage Road", "Greywell",
    "Pemberton Freight", "Sundial Haul", "Trident Cartage", "Wexcombe",
]
FLAGS = ["PA", "LR", "MH", "SG", "MT", "NO", "DK", "GR", "CY", "JP", "DE", "NL", "BS", "HK"]
VESSEL_A = [
    "Northern", "Golden", "Pacific", "Atlantic", "Silver", "Coral", "Arctic",
    "Emerald", "Morning", "Evening", "Iron", "Crystal", "Amber", "Baltic",
    "Southern", "Jade", "Cobalt", "Celtic", "Tasman", "Aegean",
]
VESSEL_B = [
    "Heron", "Tern", "Albatross", "Voyager", "Spirit", "Dawn", "Horizon",
    "Pioneer", "Falcon", "Petrel", "Trader", "Venture", "Lantern", "Compass",
    "Harrier", "Osprey", "Courier", "Sentinel", "Wanderer", "Kittiwake",
]
PORTS = [
    "NLRTM", "DEHAM", "BEANR", "SGSIN", "CNSHA", "USLAX", "USNYC", "GBFXT",
    "ESALG", "MAPTM", "AEJEA", "KRPUS", "JPTYO", "BRSSZ", "ZADUR", "AUMEL",
    "INNSA", "LKCMB", "GRPIR", "EGPSD",
]
OWNER_PREFIX = ["MSKU", "TGHU", "CMAU", "HLXU", "OOLU", "TEMU", "MEDU", "GESU", "BMOU", "TCLU"]
CTYPES = ["dry", "dry", "dry", "dry", "reefer", "reefer", "tank", "open-top", "flat-rack"]
COMMODITIES = [
    "auto parts", "frozen fish", "citrus", "machinery", "paper reels",
    "textiles", "furniture", "electronics", "chemicals", "coffee",
    "ceramics", "steel coils", "wine", "toys", "tyres", "pharmaceuticals",
    "cocoa", "timber", "solar panels", "footwear",
]
SVC_ITEMS = [
    ("LIFT", "lift on/off", 84.5), ("STOR", "storage day", 12.75),
    ("REEF", "reefer plug day", 46.2), ("INSP", "customs inspection", 135),
    ("WEIG", "weighbridge pass", 18.4), ("SHFT", "yard shift", 39.9),
    ("GATE", "gate transaction", 9.5), ("HAZD", "hazmat handling", 210.25),
    ("PILO", "pilotage", 1480), ("TUGS", "tug assist", 2260.5),
    ("MOOR", "mooring", 395), ("WHRF", "wharfage per teu", 27.3),
]
STATUSES = ["paid", "paid", "paid", "paid", "open", "open", "overdue", "void"]
CURRENCIES = ["EUR", "EUR", "EUR", "USD", "USD", "GBP"]
SEGMENTS = ["liner", "feeder", "forwarder", "haulier", "agent", "bulk"]
COUNTRIES = ["NL", "DE", "BE", "GB", "FR", "ES", "DK", "NO", "SE", "PL", "IT", "PT"]
CUST_A = [
    "Alder", "Brook", "Cairn", "Dune", "Ember", "Fenn", "Garnet", "Holm",
    "Islay", "Juno", "Kelso", "Lumen", "Marlow", "Nyx", "Orrin", "Pike",
    "Quill", "Rowan", "Sable", "Thorn", "Umber", "Vale", "Wren", "Yew",
]
CUST_B = [
    "Shipping", "Logistics", "Forwarding", "Marine", "Freight", "Cargo",
    "Trading", "Lines", "Agencies", "Transport", "Chartering", "Supply",
]
CUST_C = ["BV", "GmbH", "Ltd", "SA", "AS", "AB", "NV", "SL", "ApS", "Sp. z o.o."]
OPERATORS = [
    "A. Okafor", "B. Lindqvist", "C. Costa", "D. Ivanov", "E. Brandt",
    "F. Nasser", "G. Tan", "H. Nakamura", "I. Morales", "J. Fitzgerald",
    "K. Patel", "L. Dubois", "M. Kovač", "N. Åberg", "O. Peña", "P. Sørensen",
]
MOVE_KINDS = ["discharge", "discharge", "load", "load", "restow", "shift", "gate-out", "gate-in"]
ACTIONS = [
    "tariff.update", "invoice.void", "invoice.issue", "berth.override",
    "user.login", "user.login", "user.login", "user.role.grant",
    "hold.place", "hold.release", "booking.cancel", "report.export",
    "gate.manual-open", "config.change",
]
ROLES = ["ops", "billing", "customs", "admin", "planner", "gate", "audit"]
AGENTS = [
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "tidewater-handheld/4.2.1 (Android 14; RT-880)",
    "tidewater-handheld/4.1.9 (Android 13; RT-860)",
    "edi-bridge/2.8 python-httpx/0.27",
    "kube-probe/1.31",
    "Prometheus/2.54.1",
    "curl/8.9.1",
    "Go-http-client/2.0",
]
PHRASES = [
    "The planner keeps a rolling 72 hour window of berth allocations",
    "Gate transactions are idempotent on the booking reference",
    "Reefer alarms are raised after three consecutive readings above the set point",
    "Customs holds always win over commercial release instructions",
    "Tariff rules are evaluated top down and the first match applies",
    "Every invoice line must reference a signed service record",
    "Crane telemetry is sampled once per second and aggregated per move",
    "Vessel ETAs are refreshed from AIS every five minutes",
    "The yard is divided into blocks, bays, rows and tiers",
    "Hazmat containers may not be stacked next to reefers",
    "Pilot bookings close four hours before the tidal window",
    "EDI messages are archived for seven years",
    "Weighbridge tickets are matched to gate-in events by plate and time",
    "Operators can override a slot only with a supervisor token",
    "Late arrivals are re-queued behind confirmed bookings",
    "The deprecated v1 tariff endpoint is still used by two hauliers",
    "Retries use exponential backoff with full jitter",
    "All timestamps are stored in UTC and rendered in port local time",
    "Storage charges start on the fourth calendar day after discharge",
    "A voyage may call at more than one terminal during a single visit",
]

_HEX = "0123456789abcdef"
_UPPER = "ABCDEFGHJKLMNPRSTUVWXYZ"


def _rng(seed: int, *parts) -> random.Random:
    return random.Random("tidewater/%d/%s" % (seed, "/".join(str(p) for p in parts)))


def _write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _num(x: float):
    """Two-decimal number; integral values are emitted without a fraction."""
    x = round(x, 2)
    return int(x) if x == int(x) else x


def _snake(name: str) -> str:
    out = []
    for i, ch in enumerate(name):
        if ch.isupper() and i:
            out.append("_")
        out.append(ch.lower())
    return "".join(out)


def _hex(r: random.Random, n: int) -> str:
    return "".join(r.choices(_HEX, k=n))


def _container_id(r: random.Random) -> str:
    return r.choice(OWNER_PREFIX) + "%07d" % r.randrange(10 ** 7)


def _ticket(r: random.Random) -> str:
    return "TW-%d" % r.randrange(900, 5200)


def _task(r: random.Random) -> str:
    return r.choice(TASKS).format(a=r.choice(ADJ), n=r.choice(NOUNS).lower())


def _sentence(r: random.Random) -> str:
    s = r.choice(PHRASES)
    k = r.random()
    if k < 0.25:
        s += ", unless the %s is %s" % (r.choice(NOUNS).lower(), r.choice(ADJ))
    elif k < 0.4:
        s += " (see %s)" % _ticket(r)
    elif k < 0.5:
        s += "; this behaviour is deprecated"
    return s + "."


# ------------------------------------------------------------- source tree

def _go_file(r, svc, pkg, idx):
    recv = r.choice(["Service", "Store", "Handler", "Planner", "Client"])
    out = [
        "// Package %s is part of %s." % (pkg, svc),
        "package %s" % pkg,
        "",
        "import (",
        '\t"context"',
        '\t"fmt"',
    ]
    if r.random() < 0.5:
        out.append('\t"time"')
    if r.random() < 0.4:
        out.append('\t"errors"')
    out += ["", '\t"tidewater.example/platform/libs/portkit/config"']
    if r.random() < 0.6:
        out.append('\t"tidewater.example/platform/libs/portkit/log"')
    out += [")", ""]
    for _ in range(r.randrange(3, 9)):
        verb, noun = r.choice(VERBS), r.choice(NOUNS)
        name = verb + noun
        low = noun.lower()
        out.append("// %s %ss the %s for the given id." % (name, verb.lower(), low))
        k = r.random()
        if k < 0.22:
            out.append("// TODO(%s): %s (%s)" % (r.choice(AUTHORS), _task(r), _ticket(r)))
        elif k < 0.30:
            out.append("// FIXME(%s): %s" % (r.choice(AUTHORS), _task(r)))
        elif k < 0.34:
            out.append("// Deprecated: use %s%sV2 instead." % (verb, noun))
        out.append(
            "func (s *%s) %s(ctx context.Context, id string, limit int) (*%s, error) {"
            % (recv, name, noun)
        )
        out.append('\tif id == "" {')
        out.append('\t\treturn nil, fmt.Errorf("%s %s: empty id: %%w", ErrInvalid)' % (verb.lower(), low))
        out.append("\t}")
        if r.random() < 0.55:
            out.append('\ttimeout := config.Duration("%s", %d)' % (r.choice(ENV_KEYS), r.randrange(1, 40) * 250))
            out.append("\tctx, cancel := context.WithTimeout(ctx, timeout)")
            out.append("\tdefer cancel()")
        out.append("\trec, err := s.store.Fetch%s(ctx, id)" % noun)
        out.append("\tif err != nil {")
        out.append('\t\ts.log.Error("%s failed", "code", "%s", "id", id)' % (_snake(name).replace("_", " "), r.choice(ERR_CODES)))
        out.append('\t\treturn nil, fmt.Errorf("%s: %%w", err)' % _snake(name).replace("_", " "))
        out.append("\t}")
        if r.random() < 0.5:
            out.append("\tif len(rec.Items) > limit {")
            out.append("\t\trec.Items = rec.Items[:limit]")
            out.append("\t}")
        if r.random() < 0.3:
            out.append("\tfor i := range rec.Items {")
            out.append("\t\trec.Items[i].Seq = i + %d" % r.randrange(1, 4))
            out.append("\t}")
        if r.random() < 0.12:
            out.append("\trec.Rate = LegacyTariffLookup(rec.Terminal, rec.Kind) // deprecated path")
        out.append("\treturn rec, nil")
        out.append("}")
        out.append("")
    return "\n".join(out)


def _go_test(r, svc, pkg, idx):
    out = ["package %s" % pkg, "", "import (", '\t"context"', '\t"testing"', ")", ""]
    for _ in range(r.randrange(2, 6)):
        verb, noun = r.choice(VERBS), r.choice(NOUNS)
        out.append("func Test%s%s_%s(t *testing.T) {" % (verb, noun, r.choice(ADJ).capitalize()))
        out.append("\tsvc := newTestService(t)")
        out.append('\tgot, err := svc.%s%s(context.Background(), "%s", %d)' % (verb, noun, _hex(r, 8), r.randrange(5, 200)))
        out.append("\tif err != nil {")
        out.append('\t\tt.Fatalf("unexpected error: %v", err)')
        out.append("\t}")
        if r.random() < 0.2:
            out.append('\tt.Skip("flaky on CI, see %s")' % _ticket(r))
        out.append("\tif got == nil {")
        out.append('\t\tt.Fatal("expected a %s")' % noun.lower())
        out.append("\t}")
        out.append("}")
        out.append("")
    return "\n".join(out)


def _py_file(r, svc, pkg, idx):
    out = [
        '"""%s helpers for %s."""' % (pkg.capitalize(), svc),
        "",
        "from __future__ import annotations",
        "",
        "import logging",
    ]
    if r.random() < 0.5:
        out.append("import datetime as dt")
    if r.random() < 0.4:
        out.append("from dataclasses import dataclass")
    out.append("from tidelib import settings")
    if r.random() < 0.5:
        out.append("from tidelib.errors import StoreError, ValidationError")
    if r.random() < 0.18:
        out.append("from tidelib.compat import legacy_tariff_lookup")
    out += ["", "log = logging.getLogger(__name__)", "", ""]
    cls = r.choice(NOUNS) + r.choice(["Service", "Repository", "Planner", "Gateway"])
    out.append("class %s:" % cls)
    out.append('    """%s"""' % _sentence(r))
    out.append("")
    out.append("    def __init__(self, store, clock=None):")
    out.append("        self.store = store")
    out.append("        self.clock = clock")
    out.append("")
    for _ in range(r.randrange(3, 8)):
        verb, noun = r.choice(VERBS), r.choice(NOUNS)
        fn = "%s_%s" % (verb.lower(), _snake(noun))
        low = _snake(noun)
        out.append("    def %s(self, %s_id: str, limit: int = %d) -> dict:" % (fn, low, r.randrange(1, 20) * 10))
        out.append('        """%s the %s."""' % (verb, low.replace("_", " ")))
        k = r.random()
        if k < 0.22:
            out.append("        # TODO(%s): %s (%s)" % (r.choice(AUTHORS), _task(r), _ticket(r)))
        elif k < 0.30:
            out.append("        # FIXME(%s): %s" % (r.choice(AUTHORS), _task(r)))
        if r.random() < 0.5:
            out.append('        timeout = settings.get("%s", %d)' % (r.choice(ENV_KEYS), r.randrange(1, 40) * 250))
        out.append("        if not %s_id:" % low)
        out.append('            raise ValueError("%s: empty id")' % fn)
        out.append("        try:")
        out.append("            record = self.store.fetch_%s(%s_id)" % (low, low))
        out.append("        except StoreError as exc:")
        out.append('            log.error("%s failed code=%%s id=%%s", "%s", %s_id)' % (fn, r.choice(ERR_CODES), low))
        out.append("            raise")
        if r.random() < 0.4:
            out.append('        if record["status"] == "%s":' % r.choice(ADJ))
            out.append('            log.warning("%s is %%s", record["status"])' % low)
            out.append("            return {}")
        if r.random() < 0.14:
            out.append('        record["rate"] = legacy_tariff_lookup(record["terminal"], record["kind"])')
        out.append('        record["items"] = record["items"][:limit]')
        out.append("        return record")
        out.append("")
    return "\n".join(out)


def _py_test(r, svc, pkg, idx):
    out = ["import pytest", "", "from tidelib.testing import make_store", "", ""]
    for _ in range(r.randrange(2, 6)):
        verb, noun = r.choice(VERBS), r.choice(NOUNS)
        fn = "%s_%s" % (verb.lower(), _snake(noun))
        if r.random() < 0.15:
            out.append('@pytest.mark.skip(reason="flaky on CI, see %s")' % _ticket(r))
        out.append("def test_%s_%s():" % (fn, r.choice(ADJ)))
        out.append("    store = make_store(seed=%d)" % r.randrange(1000))
        out.append('    result = store.service.%s("%s", limit=%d)' % (fn, _hex(r, 8), r.randrange(5, 200)))
        out.append('    assert result["items"], "expected %s items"' % _snake(noun).replace("_", " "))
        out.append("")
        out.append("")
    return "\n".join(out)


def _ts_file(r, svc, pkg, idx):
    out = [
        'import { ApiClient, ApiError } from "@tidewater/api-client";',
    ]
    if r.random() < 0.5:
        out.append('import { formatDuration } from "@tidewater/ui-kit";')
    out.append("")
    noun0 = r.choice(NOUNS)
    out.append("export interface %sView {" % noun0)
    out.append("  id: string;")
    for f in r.sample(["terminal", "status", "eta", "updatedAt", "owner", "weightKg", "berth", "voyage"], 4):
        out.append("  %s%s: %s;" % (f, "?" if r.random() < 0.3 else "", "number" if f == "weightKg" else "string"))
    out.append("}")
    out.append("")
    for _ in range(r.randrange(3, 8)):
        verb, noun = r.choice(VERBS), r.choice(NOUNS)
        fn = verb.lower() + noun
        k = r.random()
        if k < 0.22:
            out.append("// TODO(%s): %s (%s)" % (r.choice(AUTHORS), _task(r), _ticket(r)))
        elif k < 0.30:
            out.append("// FIXME(%s): %s" % (r.choice(AUTHORS), _task(r)))
        out.append("export async function %s(client: ApiClient, id: string): Promise<%sView> {" % (fn, noun0))
        out.append("  const res = await client.get<%sView>(`/api/v2/%ss/${id}`);" % (noun0, noun.lower()))
        out.append("  if (!res.ok) {")
        out.append('    throw new ApiError("%s", `%s failed: ${res.status}`);' % (r.choice(ERR_CODES), _snake(verb + noun).replace("_", " ")))
        out.append("  }")
        if r.random() < 0.35:
            out.append('  const limit = Number(process.env.%s ?? "%d");' % (r.choice(ENV_KEYS), r.randrange(5, 500)))
            out.append("  void limit;")
        out.append("  return res.data;")
        out.append("}")
        out.append("")
    return "\n".join(out)


def _ts_test(r, svc, pkg, idx):
    out = ['import { describe, expect, it } from "vitest";', ""]
    out.append('describe("%s/%s", () => {' % (svc, pkg))
    for _ in range(r.randrange(2, 6)):
        verb, noun = r.choice(VERBS), r.choice(NOUNS)
        out.append('  %s("%ss a %s %s", async () => {' % ("it.skip" if r.random() < 0.12 else "it", verb.lower(), r.choice(ADJ), noun.lower()))
        out.append('    const view = await %s%s(fakeClient(), "%s");' % (verb.lower(), noun, _hex(r, 8)))
        out.append('    expect(view.id).toBe("%s");' % _hex(r, 8))
        out.append("  });")
    out.append("});")
    out.append("")
    return "\n".join(out)


def _sql_file(r, n):
    table = r.choice(TABLES)
    out = ["-- migration %04d: %s" % (n, table), "BEGIN;", ""]
    k = r.random()
    if k < 0.45:
        out.append("CREATE TABLE IF NOT EXISTS %s (" % table)
        out.append("    id BIGSERIAL PRIMARY KEY,")
        cols = r.sample(["terminal TEXT NOT NULL", "status TEXT NOT NULL DEFAULT 'pending'",
                         "weight_kg INTEGER", "eta TIMESTAMPTZ", "voyage TEXT", "amount NUMERIC(12,2)",
                         "container_id TEXT NOT NULL", "berth TEXT", "notes TEXT"], r.randrange(3, 7))
        for c in cols:
            out.append("    %s," % c)
        out.append("    created_at TIMESTAMPTZ NOT NULL DEFAULT now()")
        out.append(");")
    elif k < 0.75:
        col = r.choice(["released_at TIMESTAMPTZ", "surcharge NUMERIC(10,2) DEFAULT 0", "source TEXT", "hold_reason TEXT"])
        out.append("ALTER TABLE %s ADD COLUMN %s;" % (table, col))
    else:
        out.append("-- TODO(%s): backfill before enforcing (%s)" % (r.choice(AUTHORS), _ticket(r)))
        out.append("UPDATE %s SET status = 'void' WHERE status = '%s';" % (table, r.choice(ADJ)))
    col = r.choice(["terminal", "status", "created_at", "voyage", "container_id"])
    out.append("")
    out.append("CREATE INDEX IF NOT EXISTS idx_%s_%s ON %s (%s);" % (table, col, table, col))
    out += ["", "COMMIT;", ""]
    return "\n".join(out)


def _yaml_file(r, svc, env):
    out = ["service: %s" % svc, "environment: %s" % env, "server:"]
    out.append("  port: %d" % r.randrange(8000, 9900))
    out.append("  read_timeout_ms: %d" % (r.randrange(2, 40) * 250))
    out.append("  max_connections: %d" % r.randrange(50, 800))
    out.append("database:")
    out.append("  host: db-%s.%s.tidewater.internal" % (r.choice(["a", "b", "c"]), env))
    out.append("  pool_size: %d" % r.randrange(4, 64))
    out.append("  statement_timeout_ms: %d" % (r.randrange(2, 60) * 500))
    out.append("features:")
    for f in r.sample(["prebook", "auto_release", "reefer_alerts", "dynamic_tariffs", "edi_v2", "night_gate"], 3):
        out.append("  %s: %s" % (f, r.choice(["true", "false"])))
    out.append("env:")
    for key in r.sample(ENV_KEYS, r.randrange(3, 7)):
        out.append('  %s: "%s"' % (key, r.randrange(1, 9000)))
    out.append("")
    return "\n".join(out)


def _md_file(r, title):
    out = ["# %s" % title, ""]
    for _ in range(r.randrange(3, 8)):
        out.append("## %s %s" % (r.choice(VERBS), r.choice(NOUNS).lower() + "s"))
        out.append("")
        for _ in range(r.randrange(1, 4)):
            out.append(" ".join(_sentence(r) for _ in range(r.randrange(2, 5))))
            out.append("")
        k = r.random()
        if k < 0.3:
            out.append("```sh")
            out.append("make %s SERVICE=%s" % (r.choice(["test", "lint", "migrate", "run"]), r.choice(SERVICES)[0]))
            out.append("```")
            out.append("")
        elif k < 0.55:
            out.append("| Variable | Default | Notes |")
            out.append("| --- | --- | --- |")
            for key in r.sample(ENV_KEYS, 3):
                out.append("| `%s` | %d | %s |" % (key, r.randrange(1, 9000), r.choice(["required", "optional", "Deprecated", "staging only"])))
            out.append("")
        elif k < 0.7:
            out.append("- TODO(%s): %s" % (r.choice(AUTHORS), _task(r)))
            out.append("- See [%s](../runbooks/%s.md) for the on-call procedure." % (r.choice(NOUNS), r.choice(PKGS)))
            out.append("")
    return "\n".join(out)


_SRC = {
    "go": (_go_file, _go_test, ".go", "_test.go"),
    "py": (_py_file, _py_test, ".py", None),
    "ts": (_ts_file, _ts_test, ".ts", ".spec.ts"),
}


def _component(base, r, name, lang, p, is_service):
    make, make_test, ext, test_ext = _SRC[lang]
    npk = r.randrange(p["pkgs"][0], p["pkgs"][1] + 1)
    pkgs = r.sample(PKGS, npk)
    if lang == "go":
        src_root = base / "internal"
    elif lang == "py":
        src_root = base / "src" / name.replace("-", "_")
    else:
        src_root = base / "src"
    for pkg in pkgs:
        nfiles = r.randrange(p["files"][0], p["files"][1] + 1)
        stems = set()
        while len(stems) < nfiles:
            stems.add("%s_%s" % (_snake(r.choice(NOUNS)), r.choice(["store", "handler", "rules", "model", "client", "sync", "view", "job", "codec", "policy"])))
        for i, stem in enumerate(sorted(stems)):
            fstem = stem if lang != "ts" else stem.replace("_", "-")
            _write(src_root / pkg / (fstem + ext), make(r, name, pkg, i))
            if r.random() < 0.5:
                if lang == "go":
                    _write(src_root / pkg / (fstem + test_ext), make_test(r, name, pkg, i))
                elif lang == "py":
                    _write(base / "tests" / pkg / ("test_%s.py" % fstem), make_test(r, name, pkg, i))
                else:
                    _write(src_root / pkg / (fstem + test_ext), make_test(r, name, pkg, i))
        if lang == "py":
            _write(src_root / pkg / "__init__.py", '"""%s."""\n' % pkg)
    _write(base / "README.md", _md_file(r, name))
    _write(base / "CHANGELOG.md", "# Changelog\n\n" + "\n".join(
        "## %d.%d.%d\n\n- %s (%s)\n- %s\n" % (r.randrange(1, 5), r.randrange(0, 30), r.randrange(0, 9),
                                             _task(r).capitalize(), _ticket(r), _task(r).capitalize())
        for _ in range(r.randrange(3, 12))))
    if lang == "go":
        _write(base / "go.mod", "module tidewater.example/platform/%s\n\ngo 1.23\n\nrequire (\n\tgithub.com/jackc/pgx/v5 v5.7.%d\n\tgo.uber.org/zap v1.27.0\n)\n" % (name, r.randrange(0, 5)))
        if is_service:
            _write(base / "cmd" / name / "main.go", "package main\n\nimport (\n\t\"context\"\n\t\"os\"\n)\n\nfunc main() {\n\tif err := run(context.Background(), os.Args[1:]); err != nil {\n\t\tos.Exit(1)\n\t}\n}\n")
    elif lang == "py":
        _write(base / "pyproject.toml", '[project]\nname = "%s"\nversion = "%d.%d.0"\nrequires-python = ">=3.12"\ndependencies = [\n    "httpx>=0.27",\n    "pydantic>=2.%d",\n]\n\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n' % (name, r.randrange(1, 5), r.randrange(0, 30), r.randrange(4, 10)))
    else:
        _write(base / "package.json", json.dumps({
            "name": "@tidewater/" + name, "version": "%d.%d.0" % (r.randrange(1, 5), r.randrange(0, 30)),
            "private": True, "scripts": {"build": "tsc -p .", "test": "vitest run", "lint": "eslint src"},
            "dependencies": {"@tidewater/api-client": "workspace:*"},
            "devDependencies": {"typescript": "^5.6.3", "vitest": "^2.1.%d" % r.randrange(0, 9)},
        }, indent=2) + "\n")
        _write(base / "tsconfig.json", '{\n  "extends": "../../tsconfig.base.json",\n  "include": ["src"]\n}\n')
    if is_service:
        for env in ("dev", "staging", "prod"):
            _write(base / "config" / (env + ".yaml"), _yaml_file(r, name, env))
        nmig = r.randrange(3, 3 + 2 * p["pkgs"][1])
        for n in range(1, nmig + 1):
            _write(base / "migrations" / ("%04d_%s.sql" % (n, r.choice(["init", "add_index", "backfill", "alter", "holds", "rates", "audit"]))), _sql_file(r, n))
        _write(base / ".env.example", "".join("%s=%s\n" % (k, r.choice(["", "changeme", "1", "250", "http://localhost:8080"])) for k in r.sample(ENV_KEYS, r.randrange(4, 9))))
        _write(base / "Dockerfile", "FROM registry.tidewater.internal/base/%s:%d\nWORKDIR /app\nCOPY . .\nENV TW_LOG_LEVEL=info\nCMD [\"/app/%s\"]\n" % (lang, r.randrange(3, 30), name))


def _gen_platform(root, seed, p):
    base = root / "platform"
    for name, lang in SERVICES[: p["nsvc"]]:
        _component(base / "services" / name, _rng(seed, "svc", name), name, lang, p, True)
    for name, lang in LIBS[: p["nlib"]]:
        _component(base / "libs" / name, _rng(seed, "lib", name), name, lang, p, False)
    r = _rng(seed, "docs")
    sections = ["architecture", "runbooks", "adr", "onboarding", "api"]
    for i in range(p["docs"]):
        sec = sections[i % len(sections)]
        if sec == "adr":
            fname = "%04d-%s-%s.md" % (i, r.choice(VERBS).lower(), r.choice(NOUNS).lower())
        else:
            fname = "%s-%s-%02d.md" % (r.choice(PKGS), r.choice(NOUNS).lower(), i % 100)
        _write(base / "docs" / sec / fname, _md_file(r, "%s %s" % (r.choice(VERBS), r.choice(NOUNS))))
    _write(base / "README.md", _md_file(r, "Tidewater platform"))
    _write(base / "Makefile", "SERVICE ?= berth-scheduler\n\n.PHONY: test lint migrate run\n\ntest:\n\t./tools/ci/test.sh $(SERVICE)\n\nlint:\n\t./tools/ci/lint.sh $(SERVICE)\n\nmigrate:\n\t./tools/ci/migrate.sh $(SERVICE)\n")
    _write(base / ".editorconfig", "root = true\n\n[*]\nend_of_line = lf\ninsert_final_newline = true\nindent_style = space\nindent_size = 4\n\n[*.go]\nindent_style = tab\n\n[*.{ts,json,yaml,yml}]\nindent_size = 2\n")
    for wf in ("ci", "release", "nightly-migrations"):
        _write(base / ".github" / "workflows" / (wf + ".yml"),
               "name: %s\non:\n  push:\n    branches: [main]\njobs:\n  build:\n    runs-on: ubuntu-24.04\n    env:\n      TW_LOG_LEVEL: debug\n    steps:\n      - uses: actions/checkout@v4\n      - run: make %s\n" % (wf, r.choice(["test", "lint", "migrate"])))
    _write(base / "tsconfig.base.json", '{\n  "compilerOptions": {\n    "strict": true,\n    "target": "ES2022",\n    "module": "ESNext"\n  }\n}\n')
    # shared analysis scripts kept next to the code
    _write(base / "tools" / "reports" / "terminal_revenue.awk", _AWK_REVENUE)
    _write(base / "tools" / "reports" / "carrier_dwell.jq", _JQ_DWELL)
    _write(base / "tools" / "ci" / "test.sh", "#!/bin/sh\nset -eu\ncd \"services/$1\"\nexec make test\n")
    _write(base / "tools" / "ci" / "lint.sh", "#!/bin/sh\nset -eu\ncd \"services/$1\"\nexec make lint\n")
    _write(base / "tools" / "ci" / "migrate.sh", "#!/bin/sh\nset -eu\n# TODO(tfitz): fail fast when a migration is locked (TW-2210)\ncd \"services/$1\"\nexec make migrate\n")
    # small binary assets (icons, fonts) so the tree is not text only
    ra = _rng(seed, "assets")
    for i in range(p["assets"]):
        kind = i % 3
        if kind == 0:
            body = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + ra.randbytes(ra.randrange(600, 9000))
            name = "icons/%s-%02d.png" % (r.choice(NOUNS).lower(), i)
        elif kind == 1:
            body = b"wOF2\x00\x01\x00\x00" + ra.randbytes(ra.randrange(9000, 42000))
            name = "fonts/tidewater-%02d.woff2" % i
        else:
            body = b"GIF89a\x10\x00\x10\x00\x80\x00\x00" + ra.randbytes(ra.randrange(300, 3000))
            name = "sprites/%s-%02d.gif" % (r.choice(NOUNS).lower(), i)
        path = base / "assets" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)


_AWK_REVENUE = r"""# Revenue per terminal and service code from invoice exports.
# usage: awk -F, -v status=paid -f terminal_revenue.awk invoices-*.csv
function money(x) {
    return sprintf("%.2f", x)
}

FNR == 1 { next }

$9 == status {
    key = $4 SUBSEP $5
    if (!(key in total)) {
        order[++n] = key
    }
    total[key] += $6 * $7
    lines[key]++
    if ($6 * $7 > peak[key]) {
        peak[key] = $6 * $7
        peak_id[key] = $1
    }
}

END {
    printf "%-8s %-6s %8s %14s %12s %s\n", "terminal", "code", "lines", "revenue", "largest", "invoice"
    for (i = 1; i <= n; i++) {
        key = order[i]
        split(key, part, SUBSEP)
        printf "%-8s %-6s %8d %14s %12s %s\n", part[1], part[2], lines[key], money(total[key]), money(peak[key]), peak_id[key]
        grand += total[key]
    }
    printf "%-8s %-6s %8d %14s\n", "all", "-", NR, money(grand)
}
"""

_JQ_DWELL = r"""# Gate dwell summary per haulier.  Run with --slurp over gate event files.
def pct(n; d): if d == 0 then 0 else (n * 1000 / d | round) / 10 end;

map(select(.direction == "in"))
| group_by(.truck.carrier)
| map({
    carrier: .[0].truck.carrier,
    trucks: (map(.truck.plate) | unique | length),
    visits: length,
    median_wait_s: (map(.wait_s) | sort | .[(length / 2 | floor)]),
    long_waits: pct(map(select(.wait_s > 1200)) | length; length),
    reefers: (map(select(.container.type == "reefer")) | length)
  })
| sort_by(.median_wait_s, .carrier)
| reverse
| .[]
"""

# -------------------------------------------------------------------- logs

_LOG_OPS = [
    "allocate", "release", "reconcile", "ingest", "publish", "validate",
    "dispatch", "quote", "sync", "plan", "notify", "settle",
]
_PEERS = [s for s, _ in SERVICES]


def _app_log(r, svc, day, nlines):
    out = []
    t = r.randrange(0, 40_000)
    step = max(1, (86_400_000 - 50_000) // nlines)
    choice = r.choice
    rnd = r.random
    rr = r.randrange
    date = "2026-03-%02d" % day
    for _ in range(nlines):
        t += rr(1, 2 * step)
        if t >= 86_400_000:
            t = 86_399_000 + rr(0, 999)
        s, ms = divmod(t, 1000)
        ts = "%sT%02d:%02d:%02d.%03dZ" % (date, s // 3600, (s // 60) % 60, s % 60, ms)
        req = "req-" + _hex(r, 6)
        k = rnd()
        op = choice(_LOG_OPS)
        if k < 0.46:
            out.append("%s INFO  [%s] [%s] %s: vessel=IMO%07d berth=B%02d dur=%dms status=ok"
                       % (ts, svc, req, op, rr(9100000, 9990000), rr(1, 41), int(r.expovariate(1 / 140.0)) + 3))
        elif k < 0.70:
            out.append("%s INFO  [%s] [%s] %s: container=%s block=%s%02d dur=%dms status=ok"
                       % (ts, svc, req, op, _container_id(r), choice("ABCDEFGH"), rr(1, 30), int(r.expovariate(1 / 90.0)) + 2))
        elif k < 0.82:
            out.append("%s DEBUG [%s] [%s] cache %s key=%s:%s ttl=%ds"
                       % (ts, svc, req, choice(("hit", "hit", "hit", "miss")), choice(TABLES), _hex(r, 8), rr(1, 60) * 30))
        elif k < 0.89:
            out.append("%s WARN  [%s] [%s] slow query table=%s rows=%d dur=%dms"
                       % (ts, svc, req, choice(TABLES), rr(1, 250000), rr(800, 9000)))
        elif k < 0.94:
            out.append("%s WARN  [%s] [%s] retrying %s attempt=%d/5 backoff=%dms"
                       % (ts, svc, req, choice(_PEERS), rr(1, 6), 50 * 2 ** rr(0, 7)))
        else:
            out.append("%s ERROR [%s] [%s] %s failed: %s code=%s peer=%s"
                       % (ts, svc, req, op, choice(REASONS), choice(ERR_CODES), choice(_PEERS)))
            if rnd() < 0.3:
                for _ in range(rr(2, 6)):
                    out.append("    at %s.%s%s (%s/%s.go:%d)"
                               % (choice(PKGS), choice(VERBS), choice(NOUNS), choice(PKGS), _snake(choice(NOUNS)), rr(12, 900)))
    out.append("")
    return "\n".join(out)


_MONTH = "Mar"


def _access_paths(r):
    k = r.random()
    if k < 0.22:
        return "GET", "/api/v2/vessels/%d/berths" % r.randrange(9100000, 9100400)
    if k < 0.40:
        return "GET", "/api/v2/containers/%s" % _container_id(r)
    if k < 0.52:
        return r.choice(("GET", "POST", "POST")), "/api/v2/gate/transactions"
    if k < 0.60:
        return r.choice(("GET", "GET", "PUT")), "/api/v2/invoices/%d" % r.randrange(100000, 100900)
    if k < 0.68:
        return "GET", "/api/v1/tariffs?terminal=%s" % r.choice(TERMINALS)
    if k < 0.76:
        return "POST", "/api/v2/bookings"
    if k < 0.86:
        return "GET", "/healthz"
    if k < 0.93:
        return "GET", "/static/app.%s.js" % r.choice(("3fa9c1", "77be02", "c41d9e"))
    if k < 0.97:
        return "DELETE", "/api/v2/bookings/%d" % r.randrange(400000, 409000)
    return "GET", "/metrics"


_STATUS = [200] * 74 + [201] * 5 + [204] * 3 + [301] * 1 + [304] * 4 + [400] * 2 + [401] * 2 + [403] * 1 + [404] * 3 + [429] * 1 + [500] * 2 + [502] * 1 + [503] * 1


def _access_log(r, day, nlines):
    out = []
    t = 0
    step = max(1, 86_000 // nlines)
    for _ in range(nlines):
        t = min(86_399, t + r.randrange(0, 2 * step + 1))
        method, path = _access_paths(r)
        status = r.choice(_STATUS)
        if path == "/healthz" or path == "/metrics":
            status = 200
        size = 0 if status in (204, 304) else r.randrange(120, 64000)
        rt = r.expovariate(1 / 0.18) + 0.002
        if status >= 500:
            rt += r.random() * 4
        user = "-" if r.random() < 0.6 else r.choice(AUTHORS)
        out.append('10.%d.%d.%d - %s [%02d/%s/2026:%02d:%02d:%02d +0000] "%s %s HTTP/1.1" %d %d "%s" "%s" %.3f'
                   % (r.randrange(40, 44), r.randrange(0, 16), r.randrange(1, 255), user, day, _MONTH,
                      t // 3600, (t // 60) % 60, t % 60, method, path, status, size,
                      "-" if r.random() < 0.7 else "https://ops.tidewater.example/console",
                      r.choice(AGENTS), rt))
    out.append("")
    return "\n".join(out)


def _audit_log(r, day, nlines):
    out = []
    t = 0
    step = max(1, 86_000 // nlines)
    dumps = json.dumps
    for i in range(nlines):
        t = min(86_399, t + r.randrange(0, 2 * step + 1))
        action = r.choice(ACTIONS)
        role = r.choice(ROLES)
        rec = {
            "ts": "2026-03-%02dT%02d:%02d:%02dZ" % (day, t // 3600, (t // 60) % 60, t % 60),
            "actor": "%s@%s.tidewater.example" % (r.choice(AUTHORS), role),
            "action": action,
            "resource": {"type": action.split(".")[0], "id": "%s-%d" % (action.split(".")[0][:3].upper(), r.randrange(1000, 99999))},
            "ip": "10.%d.%d.%d" % (r.randrange(40, 44), r.randrange(0, 16), r.randrange(1, 255)),
            "ok": r.random() < 0.93,
            "session": _hex(r, 16),
        }
        if action in ("tariff.update", "config.change", "berth.override"):
            rec["changes"] = [
                {"field": r.choice(("rate", "window", "limit", "terminal", "enabled")),
                 "from": r.randrange(1, 500), "to": r.randrange(1, 500)}
                for _ in range(r.randrange(1, 4))
            ]
        if not rec["ok"]:
            rec["error"] = {"code": r.choice(ERR_CODES), "reason": r.choice(REASONS)}
        if r.random() < 0.2:
            rec["note"] = _sentence(r)
        out.append(dumps(rec, ensure_ascii=False, separators=(",", ":")))
    out.append("")
    return "\n".join(out)


def _gen_logs(root, seed, p, scale):
    base = root / "logs"
    for svc, _ in SERVICES[: p["log_svcs"]]:
        for day in range(1, p["log_days"] + 1):
            r = _rng(seed, "log", svc, day)
            n = max(20, int(p["log_lines"] * scale * r.uniform(0.7, 1.3)))
            _write(base / "app" / svc / ("2026-03-%02d.log" % day), _app_log(r, svc, day, n))
    for host in range(1, p["acc_hosts"] + 1):
        for day in range(1, p["acc_days"] + 1):
            r = _rng(seed, "access", host, day)
            n = max(20, int(p["acc_lines"] * scale * r.uniform(0.75, 1.25)))
            _write(base / "access" / ("edge-%02d" % host) / ("access-2026-03-%02d.log" % day), _access_log(r, day, n))
    for day in range(1, p["audit_days"] + 1):
        r = _rng(seed, "audit", day)
        n = max(20, int(p["audit_lines"] * scale * r.uniform(0.8, 1.2)))
        _write(base / "audit" / ("audit-2026-03-%02d.jsonl" % day), _audit_log(r, day, n))


# -------------------------------------------------------------------- data

def _plate(r):
    return "%s%s-%03d-%s" % (r.choice(_UPPER), r.choice(_UPPER), r.randrange(1000), r.choice(_UPPER))


def _gate_events(r, day, n):
    out = []
    dumps = json.dumps
    t = 0
    step = max(1, 86_000 // n)
    trucks = [(_plate(r), r.choice(HAULIERS)) for _ in range(max(8, n // 3))]
    for i in range(n):
        t = min(86_399, t + r.randrange(0, 2 * step + 1))
        ctype = r.choice(CTYPES)
        plate, haulier = r.choice(trucks)
        size = r.choice((20, 40, 40, 40, 45))
        rec = {
            "id": "GT-%02d%06d" % (day, i),
            "ts": "2026-03-%02dT%02d:%02d:%02dZ" % (day, t // 3600, (t // 60) % 60, t % 60),
            "gate": "G%d" % r.randrange(1, 7),
            "direction": r.choice(("in", "in", "out")),
            "terminal": r.choice(TERMINALS),
            "truck": {"plate": plate, "carrier": haulier},
            "container": {
                "id": _container_id(r),
                "size": size,
                "type": ctype,
                "weight_kg": r.randrange(2200, 30500),
                "hazmat": r.random() < 0.06,
            },
            "wait_s": int(r.expovariate(1 / 420.0)) + 20,
            "tags": r.sample(("priority", "prebooked", "night", "oversize", "transship", "empty"), r.choice((0, 0, 1, 1, 2, 3))),
            "inspection": None,
        }
        if ctype == "reefer":
            rec["container"]["setpoint_c"] = _num(r.uniform(-25, 8))
        if r.random() < 0.11:
            rec["inspection"] = {
                "result": r.choice(("pass", "pass", "pass", "fail", "referred")),
                "officer": r.choice(OPERATORS),
                "minutes": r.randrange(4, 95),
            }
        out.append(dumps(rec, ensure_ascii=False, separators=(",", ":")))
    out.append("")
    return "\n".join(out)


def _vessel(r, i):
    ncalls = r.choice((0, 1, 1, 2, 2, 3, 3, 4, 5, 6, 8))
    calls = []
    for c in range(ncalls):
        d = r.randrange(1, 29)
        calls.append({
            "voyage": "%s%03d%s" % (r.choice("NSEW"), r.randrange(1000), r.choice("ABR")),
            "terminal": r.choice(TERMINALS),
            "berth": "B%02d" % r.randrange(1, 41),
            "eta": "2026-%02d-%02dT%02d:00:00Z" % (r.randrange(1, 7), d, r.randrange(24)),
            "delay_min": max(0, int(r.gauss(40, 90))),
            "moves": {"discharge": r.randrange(0, 2400), "load": r.randrange(0, 2400), "restow": r.randrange(0, 160)},
            "from": r.choice(PORTS),
            "to": r.choice(PORTS),
        })
    teu = r.choice((900, 1700, 2500, 4250, 6600, 8500, 11000, 14000, 18000, 23000)) + r.randrange(0, 400)
    return {
        "imo": 9100000 + i,
        "name": "%s %s" % (r.choice(VESSEL_A), r.choice(VESSEL_B)),
        "flag": r.choice(FLAGS),
        "operator": r.choice(CARRIERS),
        "built": r.randrange(1996, 2026),
        "teu": teu,
        "dwt": teu * 11 + r.randrange(0, 9000),
        "loa_m": _num(120 + teu / 75.0 + r.uniform(0, 12)),
        "draft_m": _num(6.5 + teu / 2400.0 + r.uniform(0, 1.5)),
        "class": {"society": r.choice(("DNV", "LR", "ABS", "BV", "NK")), "ice": r.random() < 0.12},
        "calls": calls,
    }


def _manifest(r, i):
    ncargo = r.randrange(3, 22)
    cargo = []
    for _ in range(ncargo):
        ctype = r.choice(CTYPES)
        item = {
            "container": _container_id(r),
            "type": ctype,
            "size": r.choice((20, 40, 40, 45)),
            "weight_kg": r.randrange(2200, 30500),
            "commodity": r.choice(COMMODITIES),
            "consignee": "%s %s %s" % (r.choice(CUST_A), r.choice(CUST_B), r.choice(CUST_C)),
            "pol": r.choice(PORTS),
            "hazmat": r.random() < 0.07,
            "seals": ["SL%06d" % r.randrange(10 ** 6) for _ in range(r.choice((1, 1, 2)))],
        }
        if item["hazmat"]:
            item["un_number"] = r.choice((1203, 1263, 1993, 2794, 3077, 3082, 3480))
        if r.random() < 0.08:
            item["hold"] = {"reason": r.choice(("customs", "payment", "inspection", "documents")), "since": "2026-03-%02d" % r.randrange(1, 31)}
        cargo.append(item)
    return {
        "manifest": "MF-%05d" % i,
        "voyage": "%s%03d%s" % (r.choice("NSEW"), r.randrange(1000), r.choice("ABR")),
        "vessel": {"imo": 9100000 + r.randrange(0, 5000), "name": "%s %s" % (r.choice(VESSEL_A), r.choice(VESSEL_B))},
        "carrier": r.choice(CARRIERS),
        "terminal": r.choice(TERMINALS),
        "filed": "2026-03-%02dT%02d:%02d:00Z" % (r.randrange(1, 31), r.randrange(24), r.randrange(60)),
        "status": r.choice(("filed", "filed", "accepted", "accepted", "accepted", "amended", "rejected")),
        "cargo": cargo,
    }


def _gen_data(root, seed, p, scale):
    base = root / "data"
    for day in range(1, p["gate_days"] + 1):
        r = _rng(seed, "gate", day)
        n = max(20, int(p["gate_recs"] * scale * r.uniform(0.8, 1.2)))
        _write(base / "events" / ("gate-2026-03-%02d.ndjson" % day), _gate_events(r, day, n))
    r = _rng(seed, "vessels")
    nv = max(20, int(p["vessels"] * scale))
    vessels = [_vessel(r, i) for i in range(nv)]
    _write(base / "vessels.json", json.dumps(vessels, indent=2, ensure_ascii=False) + "\n")
    r = _rng(seed, "manifests")
    for i in range(p["manifests"]):
        doc = _manifest(r, i)
        _write(base / "manifests" / ("batch-%02d" % (i // 50)) / ("MF-%05d.json" % i), json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    r = _rng(seed, "tariffs")
    tariffs = {
        code: {"label": label, "base": price, "unit": r.choice(("move", "day", "call", "teu")),
               "surcharge": {t: _num(r.uniform(0, 0.35)) for t in TERMINALS[: p["terminals"]]}}
        for code, label, price in SVC_ITEMS
    }
    _write(base / "tariffs.json", json.dumps(tariffs, indent=2) + "\n")


# ----------------------------------------------------------------- reports

def _customers(r, n):
    seen = set()
    rows = []
    while len(rows) < n:
        name = "%s %s %s" % (r.choice(CUST_A), r.choice(CUST_B), r.choice(CUST_C))
        if name in seen:
            continue
        seen.add(name)
        rows.append(("C%05d" % (10000 + len(rows) * 7 + r.randrange(7)), name, r.choice(SEGMENTS), r.choice(COUNTRIES), r.choice((14, 30, 30, 45, 60))))
    return rows


def _gen_reports(root, seed, p, scale):
    base = root / "reports"
    r = _rng(seed, "customers")
    custs = _customers(r, p["customers"])
    _write(base / "billing" / "customers.csv",
           "customer_id,name,segment,country,terms_days\n" + "".join("%s,%s,%s,%s,%d\n" % c for c in custs))
    cust_ids = [c[0] for c in custs]
    inv = 100000
    for m in range(1, p["bill_months"] + 1):
        for term in TERMINALS[: p["terminals"]]:
            r = _rng(seed, "billing", m, term)
            n = max(20, int(p["bill_rows"] * scale * r.uniform(0.8, 1.2)))
            out = ["invoice_id,date,customer_id,terminal,service,qty,unit_price,currency,status"]
            for _ in range(n):
                inv += r.randrange(1, 4)
                code, _, price = r.choice(SVC_ITEMS)
                unit = price * r.choice((1, 1, 1, 0.95, 1.1, 1.25))
                out.append("INV-%d,2026-%02d-%02d,%s,%s,%s,%d,%.2f,%s,%s"
                           % (inv, m, r.randrange(1, 29), r.choice(cust_ids), term, code,
                              r.choice((1, 1, 1, 2, 2, 3, 4, 6, 10, 24, 60)), unit, r.choice(CURRENCIES), r.choice(STATUSES)))
            out.append("")
            _write(base / "billing" / ("2026-%02d" % m) / ("invoices-%s.csv" % term), "\n".join(out))
    for w in range(1, p["yard_weeks"] + 1):
        r = _rng(seed, "yard", w)
        n = max(20, int(p["yard_rows"] * scale * r.uniform(0.8, 1.2)))
        out = ["ts\tcrane\toperator\tcontainer\tfrom\tto\tsecs\tkind"]
        t = 0
        step = max(1, 7 * 86_400 // n)
        day0 = (w - 1) * 7
        pool = [_container_id(r) for _ in range(max(10, n // 3))]
        for _ in range(n):
            t = min(7 * 86_400 - 1, t + r.randrange(0, 2 * step + 1))
            doy = day0 + t // 86_400
            month = 1 + doy // 31
            dom = 1 + doy % 31
            if dom > 28:
                dom = 28
            s = t % 86_400
            out.append("2026-%02d-%02dT%02d:%02d:%02dZ\tQC%02d\t%s\t%s\t%s%02d-%02d-%d\t%s%02d-%02d-%d\t%d\t%s"
                       % (month, dom, s // 3600, (s // 60) % 60, s % 60, r.randrange(1, 19), r.choice(OPERATORS),
                          r.choice(pool), r.choice("ABCDEFGH"), r.randrange(1, 30), r.randrange(1, 12), r.randrange(1, 6),
                          r.choice("ABCDEFGH"), r.randrange(1, 30), r.randrange(1, 12), r.randrange(1, 6),
                          int(r.gauss(95, 30)) % 400 + 25, r.choice(MOVE_KINDS)))
        out.append("")
        _write(base / "yard" / ("moves-2026-w%02d.tsv" % w), "\n".join(out))
    # fixed-width daily terminal summaries
    r = _rng(seed, "summary")
    for term in TERMINALS[: p["terminals"]]:
        out = ["%-12s %8s %8s %8s %10s %7s" % ("date", "vessels", "moves", "trucks", "teu", "delay%")]
        for day in range(1, 31):
            out.append("%-12s %8d %8d %8d %10d %7.1f" % ("2026-03-%02d" % day, r.randrange(2, 19), r.randrange(900, 9000),
                                                         r.randrange(300, 4200), r.randrange(1500, 16000), r.uniform(0, 38)))
        out.append("")
        _write(base / "summary" / ("daily-%s.txt" % term), "\n".join(out))


# -------------------------------------------------------------------- main

def generate(root: pathlib.Path, *, large: bool, seed: int, scale: float = 1.0) -> None:
    """Create ``root`` (which must not exist yet) and fill it with fixtures."""
    root = pathlib.Path(root)
    if scale <= 0:
        raise ValueError("scale must be positive")
    root.mkdir(parents=True, exist_ok=False)
    p = _PROFILES[bool(large)]
    _gen_platform(root, seed, p)
    _gen_logs(root, seed, p, scale)
    _gen_data(root, seed, p, scale)
    _gen_reports(root, seed, p, scale)
