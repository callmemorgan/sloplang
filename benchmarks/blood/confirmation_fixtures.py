"""Deterministic synthetic corpus for the confirmation workflows: the working tree of an ecology
field station (plot surveys, field notes, observations, herbarium records, weather-station series,
logger logs, analysis code, docs, caches and scratch files), derived only from the seed and size."""
import json
import math
import os
import random
from datetime import date, datetime, timedelta
from pathlib import Path

YEARS = tuple(range(2015, 2025))
STATIONS = tuple(f"st{i:02d}" for i in range(1, 13))
SPECIES = [tuple(row.split(",")) for row in (
    "QUEROB,Quercus robur,Fagaceae,native;FAGSYL,Fagus sylvatica,Fagaceae,native;CARBET,Carpinus betulus,Betulaceae,native;BETPEN,Betula pendula,Betulaceae,native;"
    "ACEPSE,Acer pseudoplatanus,Sapindaceae,native;FRAEXC,Fraxinus excelsior,Oleaceae,native;PINSYL,Pinus sylvestris,Pinaceae,native;PICABI,Picea abies,Pinaceae,native;"
    "SORAUC,Sorbus aucuparia,Rosaceae,native;PRUSPI,Prunus spinosa,Rosaceae,native;CRAMON,Crataegus monogyna,Rosaceae,native;RUBFRU,Rubus fruticosus,Rosaceae,native;"
    "ROSCAN,Rosa canina,Rosaceae,native;GEUURB,Geum urbanum,Rosaceae,native;FILULM,Filipendula ulmaria,Rosaceae,native;ACHMIL,Achillea millefolium,Asteraceae,native;"
    "TAROFF,Taraxacum officinale,Asteraceae,native;CIRARV,Cirsium arvense,Asteraceae,native;LEUVUL,Leucanthemum vulgare,Asteraceae,native;SOLCAN,Solidago canadensis,Asteraceae,invasive;"
    "ERIANN,Erigeron annuus,Asteraceae,invasive;TRIREP,Trifolium repens,Fabaceae,native;TRIPRA,Trifolium pratense,Fabaceae,native;LOTCOR,Lotus corniculatus,Fabaceae,native;"
    "VICCRA,Vicia cracca,Fabaceae,native;ROBPSE,Robinia pseudoacacia,Fabaceae,invasive;DACGLO,Dactylis glomerata,Poaceae,native;FESRUB,Festuca rubra,Poaceae,native;"
    "ANTODO,Anthoxanthum odoratum,Poaceae,native;HOLLAN,Holcus lanatus,Poaceae,native;URTDIO,Urtica dioica,Urticaceae,native;GALAPA,Galium aparine,Rubiaceae,native;"
    "PLALAN,Plantago lanceolata,Plantaginaceae,native;RANACR,Ranunculus acris,Ranunculaceae,native;ANENEM,Anemone nemorosa,Ranunculaceae,native;IMPGLA,Impatiens glandulifera,Balsaminaceae,invasive;"
    "IMPPAR,Impatiens parviflora,Balsaminaceae,invasive;REYJAP,Reynoutria japonica,Polygonaceae,invasive;HERMAN,Heracleum mantegazzianum,Apiaceae,invasive;AEGPOD,Aegopodium podagraria,Apiaceae,native;"
    "HEDHEL,Hedera helix,Araliaceae,native;OXAACE,Oxalis acetosella,Oxalidaceae,native;VACMYR,Vaccinium myrtillus,Ericaceae,native;CALVUL,Calluna vulgaris,Ericaceae,native;"
).rstrip(";").split(";")]
TREES = {"Fagaceae", "Betulaceae", "Sapindaceae", "Oleaceae", "Pinaceae"}
OBSERVERS = ("Zoë Fernández", "Łukasz Nowak", "Aino Mäkinen", "Siobhán Kelly", "Tomás Ortega",
             "Ingrid Haugen", "Priya Raman", "Kwame Mensah", "Hannah Becker", "Mateo Rossi",
             "Yuki Tanaka", "Olu Adeyemi", "Chloé Martin", "Jonas Berg")
HABITATS = ("beech forest", "oak-hornbeam forest", "spruce plantation", "alluvial forest",
            "wet meadow", "dry grassland", "heath", "riparian scrub")
SITES = ("Upper Beech Ridge", "Alder Brook", "Heath Saddle", "Oak Terrace", "Spring Meadow",
         "Ravine Floor", "Spruce Block", "Fen Margin", "South Clearing", "Lime Kiln Slope",
         "Willow Bend", "Summit Pasture")
SENSORS = ("air_temp", "humidity", "soil_probe_1", "soil_probe_2", "rain_gauge", "anemometer")
ASPECTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW", "flat")
PLOT_TAGS = ("permanent", "fenced", "grazed", "mown", "burned-2017", "restoration", "control")
STAGES = ("seedling", "juvenile", "adult", "senescent")
PHENOLOGY = ("vegetative", "budding", "flowering", "fruiting", "senescent")
OBS_TAGS = ("photo", "transect", "incidental", "voucher", "audio", "night")
OBS_NOTES = ("", "", "", "near the path", "edge of the plot", "browsed", "under canopy gap",
             "nest nearby", "after mowing", "partly flooded", "with pollinators", "re-sprouting")
NOTES = (
    "Dense regrowth of {sp} along the eastern edge.", "Browsing damage on {sp}, roughly {n} stems affected.",
    "Found a bird nest in the {sp} near quadrat Q{q:02d}.", "Nesting activity observed, so the survey of Q{q:02d} was postponed.",
    "Fresh vole burrows between quadrats Q{q:02d} and Q{q2:02d}.", "Nests of wood ants are spreading under the {sp}.",
    "Seedlings of {sp} counted in Q{q:02d}: {n}.", "Soil was waterlogged, cover estimates for {sp} may be low.",
    "Marker post {q} replaced and the GPS checked against the plot centroid.", "{sp} is flowering early this year compared to the last visit.",
    "Removed {n} plants of {inv} from the buffer strip.", "No sign of {inv} in the plot this time.",
    "Photographs taken from all four corners of the plot.", "The fence was damaged by fallen branches and repaired on site.",
    "An old badger Burrow at the north corner has collapsed.",
)
DOC_LINES = (
    "Record cover as a whole percentage for every species rooted in the quadrat.", "Heights are measured in centimetres from the ground to the highest living tissue.",
    "Loggers write one row per sampling interval and must be read out before the card is full.", "Specimens receive an accession number in the form HB-YEAR-NUMBER when they are mounted.",
    "Use the species code from lists/species.csv rather than a common name.", "Check the battery voltage on every visit and replace the pack below 11.8 V.",
    "Observations of invasive plants are always verified by a second person.", "The plot centroid is the reference point for all coordinates in the catalogue.",
    "Do not edit raw survey files; corrections go into the cleaning script.", "Field notes are kept in Markdown with one heading per visit.",
)
PY_SNIPPETS = (
    'def load_{noun}(path):\n    """Read a {noun} table into a list of dicts."""\n'
    '    with open(path, newline="", encoding="utf-8") as fh:\n        return list(csv.DictReader(fh))\n',
    'def mean_cover(rows, code):\n    values = [float(r["cover_pct"]) for r in rows if r["code"] == code]\n'
    '    return sum(values) / len(values) if values else 0.0\n',
    'def by_{key}(records):\n    groups = {{}}\n    for rec in records:\n'
    '        groups.setdefault(rec["{key}"], []).append(rec)\n    return groups\n',
    'def flag_outliers(values, limit={limit}):\n    """Return indexes more than `limit` deviations from the mean."""\n'
    '    mu = statistics.fmean(values)\n    sd = statistics.pstdev(values) or 1.0\n'
    '    return [i for i, v in enumerate(values) if abs(v - mu) / sd > limit]\n',
    'def read_series(path):\n    with open(path, encoding="utf-8") as fh:\n        header = fh.readline().rstrip("\\n").split("\\t")\n'
    '        for line in fh:\n            yield dict(zip(header, line.rstrip("\\n").split("\\t")))\n',
    'def season(day):\n    """Map an ISO date to a field season label."""\n    month = int(day[5:7])\n'
    '    return "spring" if month < 6 else "summer" if month < 9 else "autumn"\n',
)
ANALYSIS = ("clean_surveys", "cover_trends", "phenology_shift", "station_qc", "herbarium_labels",
            "observer_effort", "invasive_spread", "ordination_prep", "export_tables", "gap_fill")


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


class _Corpus:
    def __init__(self, root, seed, large, scale):
        self.root, self.seed, self.large, self.scale = root, str(seed), large, scale

    def rng(self, *parts):
        return random.Random(":".join(("blood-confirmation", self.seed) + tuple(map(str, parts))))

    def n(self, full, small, low=1):
        return max(low, round((full if self.large else small) * self.scale))

    def write(self, rel, data, mode=None):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        if mode is not None:
            os.chmod(path, mode)
        return path


def typo(r, text, p=0.05):
    words = text.split(" ")
    spots = [i for i, w in enumerate(words) if w.isalpha() and w.islower() and len(w) > 1]
    if spots and r.random() < p:
        i = r.choice(spots)
        words.insert(i, words[i])
    return " ".join(words)


def species_lists(c):
    r = c.rng("species")
    weights = [r.uniform(0.4, 3.0) for _ in SPECIES]
    watch = r.sample([s for s in SPECIES if s[3] == "native"], 2)
    rows = ["code,name,family,status"] + [",".join(s[:3] + ("watch" if s in watch else s[3],)) for s in SPECIES]
    c.write("lists/species.csv", "\n".join(rows) + "\n")
    names = [s[1] for s in SPECIES if s[3] == "invasive" or s in watch]
    r.shuffle(names)
    c.write("lists/invasive.txt", "\n".join(names) + "\n")
    return weights


def survey(r, pool):
    rows = ["quadrat,code,species,cover_pct,height_cm,phenology"]
    for q in range(1, r.randint(9, 25) + 1):
        for code, name, family, _ in r.sample(pool, r.randint(3, 8)):
            cover = min(95, max(1, int(r.lognormvariate(2.3, 0.9))))
            height = 1 + int(r.lognormvariate(5.4 if family in TREES else 3.3, 0.7))
            rows.append(f"Q{q:02d},{code},{name},{cover},{height},{r.choice(PHENOLOGY)}")
    return "\n".join(rows) + "\n"


def field_notes(r, meta, pool):
    lines = [f"# Plot {meta['id']} — {meta['habitat']}", "",
             f"Established {meta['established']} · {meta['elevation_m']} m · {meta['aspect']} aspect", ""]
    invasive = [s[1] for s in SPECIES if s[3] == "invasive"]
    for year in range(meta["established"], 2025):
        for _ in range(r.randint(1, 2)):
            day = date(year, 4, 1) + timedelta(days=r.randint(0, 180))
            lines += [f"## {day} · {r.choice(OBSERVERS)}", ""]
            for _ in range(r.randint(2, 4)):
                text = r.choice(NOTES).format(sp=r.choice(pool)[1], inv=r.choice(invasive), n=r.randint(2, 40),
                                              q=r.randint(1, 25), q2=r.randint(1, 25))
                lines.append("- " + typo(r, text))
            lines.append("")
    return "\n".join(lines)


def plots(c, weights):
    r = c.rng("plots")
    catalog = []
    for i in range(1, c.n(480, 20, 8) + 1):
        pid = f"P{i:03d}"
        habitat, elev, est = r.choice(HABITATS), r.randint(180, 1100), r.randint(2015, 2020)
        if i == 1:
            habitat, elev, est = "beech forest", r.randint(620, 900), 2015
        pool, size = [], r.randint(12, 20)
        while len(pool) < size:
            pick = r.choices(SPECIES, weights)[0]
            if pick not in pool:
                pool.append(pick)
        meta = {"id": pid, "habitat": habitat, "elevation_m": elev, "slope_deg": r.randint(0, 35),
                "aspect": r.choice(ASPECTS), "established": est,
                "tags": sorted(r.sample(PLOT_TAGS, r.randint(1, 3))),
                "centroid": {"lat": round(49.6 + r.random() * 0.4, 5), "lon": round(18.2 + r.random() * 0.6, 5)}}
        catalog.append(meta)
        c.write(f"plots/{pid}/meta.json", dumps(meta))
        for year in range(est, 2025):
            c.write(f"plots/{pid}/survey-{year}.csv", survey(r, pool))
        c.write(f"plots/{pid}/notes.md", field_notes(r, meta, pool))
    c.write("catalog/plots.json", dumps({"station": "Field Station", "plots": catalog}))
    return catalog


def observations(c, catalog, weights):
    for year in YEARS:
        r = c.rng("observations", year)
        team = r.sample(OBSERVERS, r.randint(6, 9))
        rows = sorted(((r.randint(0, 364), r.choice(catalog), r.choice(team), r.choices(SPECIES, weights)[0],
                        1 + int(r.expovariate(1 / 3)), r.choice(STAGES), r.random() < 0.7,
                        sorted(r.sample(OBS_TAGS, r.randint(0, 3))), r.choice(OBS_NOTES))
                       for _ in range(c.n(20000, 200, 20))), key=lambda row: row[0])
        out = []
        for i, (day, plot, who, sp, count, stage, ok, tags, note) in enumerate(rows, 1):
            geo = {k: round(plot["centroid"][k] + r.uniform(-0.002, 0.002), 5) for k in ("lat", "lon")}
            rec = {"id": f"OBS-{year}-{i:06d}", "date": str(date(year, 1, 1) + timedelta(days=day)),
                   "plot": plot["id"], "observer": who, "species": sp[1], "code": sp[0], "count": count,
                   "stage": stage, "verified": ok, "tags": tags, "geo": geo, "notes": note}
            out.append(json.dumps(rec, ensure_ascii=False, separators=(",", ":")))
        c.write(f"observations/obs-{year}.ndjson", "\n".join(out) + "\n")


def herbarium(c, catalog, weights):
    r = c.rng("herbarium")
    seq = {year: r.randint(1, 400) for year in YEARS}
    index = []
    for _ in range(c.n(3800, 150, 20)):
        year = r.choice(YEARS)
        seq[year] += r.randint(1, 3)
        code, name, family, status = r.choices(SPECIES, weights)[0]
        plot, day = r.choice(catalog), date(year, 4, 1) + timedelta(days=r.randint(0, 190))
        rec = {"accession": f"HB-{year}-{seq[year]:05d}", "taxon": name, "code": code, "family": family,
               "status": status, "collector": r.choice(OBSERVERS), "collected": str(day), "plot": plot["id"],
               "habitat": plot["habitat"], "elevation_m": plot["elevation_m"] + r.randint(-15, 15),
               "det": {"by": r.choice(OBSERVERS), "date": str(day + timedelta(days=r.randint(3, 400)))},
               "duplicates": r.randint(0, 3), "barcode": f"FSH{r.randint(0, 9999999):07d}",
               "label": f"{name} — {plot['habitat']}, plot {plot['id']}. {r.choice(OBS_NOTES) or 'Common'}."}
        c.write(f"herbarium/{family}/{rec['accession']}.json", dumps(rec))
        index.append({k: rec[k] for k in ("accession", "taxon", "family", "collector", "collected", "plot")})
    index.sort(key=lambda s: s["accession"])
    c.write("catalog/herbarium-index.json", dumps({"collection": "FSH", "count": len(index), "specimens": index}))
    c.write("herbarium/readme.txt", "One JSON record per mounted specimen, filed by family.\n"
            "The catalogue index lives in catalog/herbarium-index.json.\n")


def stations(c):
    r = c.rng("stations")
    meta = []
    for sid, site in zip(STATIONS, SITES):
        sensors = [{"name": s, "model": f"{s.split('_')[0].upper()}-{r.randint(2, 9)}",
                    "status": "fault" if r.random() < 0.1 else "ok"} for s in SENSORS]
        meta.append({"id": sid, "site": {"name": site, "elevation_m": r.randint(200, 1050)},
                     "installed": str(date(2015, 3, 1) + timedelta(days=r.randint(0, 60))), "sensors": sensors,
                     "battery": {"nominal_v": 12.0, "last_v": round(r.uniform(11.3, 13.0), 2)}, "status": "active"})
    if not any(m["battery"]["last_v"] < 11.8 or any(s["status"] == "fault" for s in m["sensors"]) for m in meta):
        meta[6]["sensors"][3]["status"] = "fault"
    c.write("catalog/stations.json", dumps(meta))
    rows = c.n(8760, 120, 24)
    step = 365 * 86400 // rows
    for st in meta:
        offset = (st["site"]["elevation_m"] - 200) * 0.0065
        for year in YEARS:
            g = c.rng("series", st["id"], year)
            start, soil, batt = datetime(year, 1, 1), g.uniform(0.2, 0.4), g.uniform(12.2, 13.0)
            out = ["timestamp\tair_temp_c\trel_humidity\tsoil_moisture\tprecip_mm\twind_ms\tbattery_v"]
            for i in range(rows):
                sec = i * step
                temp = (8 + 10 * math.sin(2 * math.pi * (sec / 86400 - 110) / 365) - offset
                        + 4 * math.sin(2 * math.pi * (sec % 86400 / 3600 - 9) / 24) + g.gauss(0, 1.5))
                rain = round(g.expovariate(0.5), 1) if g.random() < 0.15 else 0.0
                soil = min(0.6, max(0.05, soil * 0.995 + rain * 0.004 + g.gauss(0, 0.002)))
                hum = min(100, max(25, int(75 - 1.5 * (temp - 8) + rain * 3 + g.gauss(0, 6))))
                batt = min(13.4, max(11.2, batt + g.gauss(0, 0.01)))
                out.append(f"{start + timedelta(seconds=sec):%Y-%m-%dT%H:%M}\t{temp:.1f}\t{hum}\t{soil:.3f}"
                           f"\t{rain:.1f}\t{g.gammavariate(2, 1.2):.1f}\t{batt:.2f}")
            c.write(f"stations/{st['id']}/{year}.tsv", "\n".join(out) + "\n")
        g, t, out = c.rng("logger", st["id"]), datetime(2015, 3, 1, 6), []
        lines = c.n(4000, 60, 12)
        for _ in range(lines):
            t += timedelta(seconds=int(g.uniform(0.5, 1.5) * 3600 * 24 * 3650 / lines))
            x = g.random()
            if x < 0.03:
                level, msg = "ERROR", g.choice(("sensor timeout: soil_probe_2", "sensor timeout: anemometer",
                                                "card write failed: retry 2", "rain gauge stuck"))
            elif x < 0.10:
                level, msg = "WARN", g.choice((f"battery {g.uniform(11.2, 11.8):.2f}V low",
                                               f"soil_probe_1 drift {g.uniform(0.01, 0.05):.3f}", "clock skew 3s corrected"))
            else:
                level, msg = "INFO", g.choice((f"battery {g.uniform(11.8, 13.2):.2f}V", "sample cycle complete",
                                               f"card write ok records={g.randint(6, 48)}", "heater off"))
            out.append(f"{t:%Y-%m-%dT%H:%M:%S} {level} {msg}")
        c.write(f"stations/{st['id']}/logger.log", "\n".join(out) + "\n")


def python_module(r, doc, main):
    parts = ["#!/usr/bin/env python3\n" if main else "", f'"""{doc}"""\nimport csv\nimport statistics\nimport sys\n\n']
    for snippet in r.sample(PY_SNIPPETS, r.randint(3, 6)):
        if r.random() < 0.3:
            parts.append(f"# TODO: {r.choice(DOC_LINES).lower()}\n")
        parts.append(snippet.format(noun=r.choice(("surveys", "plots", "specimens", "series")),
                                    key=r.choice(("plot", "code", "observer")), limit=r.choice((2.5, 3, 4))) + "\n\n")
    if main:
        parts.append('def main(argv):\n    for path in argv[1:]:\n        print(path)\n    return 0\n\n\n'
                     'if __name__ == "__main__":\n    sys.exit(main(sys.argv))\n')
    return "".join(parts).rstrip() + "\n"


def code_and_docs(c):
    r = c.rng("code")
    for i, name in enumerate(ANALYSIS):
        main = i == 0 or r.random() < 0.6
        text = python_module(r, f"{name.replace('_', ' ').capitalize()} for the field station data.", main)
        c.write(f"analysis/{name}.py", text, 0o755 if main else 0o644)
        if name in ("cover_trends", "station_qc"):
            c.write(f"analysis/{name}.py.bak", python_module(r, "Previous version.", False))
    c.write("analysis/lib/__init__.py", "")
    for rel in ("lib/io", "lib/stats", "legacy/old_merge", "legacy/convert_2016", "legacy/fix_dates"):
        c.write(f"analysis/{rel}.py", python_module(r, f"{Path(rel).name} helpers (kept in {Path(rel).parent}).", False))
    c.write("analysis/README.md", "# Analysis\n\n" + "\n".join(f"- `{n}.py`" for n in ANALYSIS) + "\n")
    for name in ("render_reports", "check_inputs", "archive_snapshot"):
        c.write(f"bin/{name}.sh", f"#!/bin/sh\nset -eu\n# {r.choice(DOC_LINES)}\nexec python3 analysis/"
                f"{r.choice(ANALYSIS)}.py \"$@\"\n", 0o755)
    c.write("tools/cover.awk", COVER_AWK)
    for rel in ("README.md", "docs/README.md", "docs/changelog.md", "docs/protocols/vegetation-survey.md",
                "docs/protocols/herbarium-curation.md", "docs/protocols/logger-maintenance.md",
                "docs/protocols/data-entry.md", "docs/protocols/phenology.md"):
        title = Path(rel).stem.replace("-", " ").capitalize()
        body = [typo(r, r.choice(DOC_LINES), 0.15) for _ in range(r.randint(6, 14))]
        c.write(rel, f"# {title}\n\n" + "\n\n".join(body) + "\n")


COVER_AWK = """\
# Per-file summary of plot survey CSVs: quadrat,code,species,cover_pct,height_cm,phenology
function report() {
    printf "%s\\t%d rows\\t%d species\\tmean cover %.1f%%\\ttallest %s (%d cm)\\n", file, rows, nsp, cover / rows, tallsp, tall
}
BEGIN { FS = "," }
FNR == 1 { if (NR > 1) report(); file = FILENAME; rows = cover = tall = nsp = 0; tallsp = ""; split("", seen); next }
{
    rows++; cover += $4
    if (!($2 in seen)) { seen[$2] = 1; nsp++ }
    if ($5 + 0 > tall) { tall = $5 + 0; tallsp = $3 }
}
END { if (NR > 0) report() }
"""


def clutter(c, catalog):
    r = c.rng("clutter")
    c.write(".ignore", "# local-only material, not part of the dataset\nbuild/\nscratch/\n*.tmp\n")
    c.write("build/cache/CACHEDIR.TAG", "Signature: 8a477f597d28d172789f06886806bc55\n"
            "# This file is a cache directory tag created by the report renderer.\n")
    for i in range(c.n(24, 5)):
        c.write(f"build/cache/tile-{i:02d}.bin", r.randbytes(c.n(96 * 1024, 8 * 1024) + r.randint(0, 4096)))
    for year in YEARS:
        c.write(f"build/reports/{year}.html", f"<html><body><h1>Field season {year}</h1>"
                f"<p>{r.choice(DOC_LINES)}</p></body></html>\n")
    c.write("scratch/draft-notes.md", "# Draft\n\n- the the nest by the gate\n- " + typo(r, r.choice(DOC_LINES), 1) + "\n")
    c.write("scratch/merge-test.tmp", "".join(f"{p['id']},{p['habitat']}\n" for p in catalog))
    c.write("scratch/old-cover.csv.bak", "plot,cover\n" + "".join(f"{p['id']},{r.randint(1, 90)}\n" for p in catalog))
    c.write(".cache/thumbs.tmp", r.randbytes(2048).hex() + "\n")
    c.write(".cache/session.json", dumps({"last_plot": r.choice(catalog)["id"], "panel": "map"}))
    linked = sorted(r.sample(catalog, max(3, len(catalog) // 10)), key=lambda p: p["id"])
    for p in linked:
        dest = c.root / f"archive/snapshot-2020/{p['id']}-survey-2020.csv"
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.link(c.root / f"plots/{p['id']}/survey-2020.csv", dest)
    c.write("archive/snapshot-2020/MANIFEST.txt", "".join(f"{p['id']}-survey-2020.csv\n" for p in linked))


def generate(root, seed, *, large=False, scale=1.0):
    root = Path(root)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"refusing to generate into non-empty directory: {root}")
    root.mkdir(parents=True, exist_ok=True)
    c = _Corpus(root, seed, large, scale)
    weights = species_lists(c)
    catalog = plots(c, weights)
    observations(c, catalog, weights)
    herbarium(c, catalog, weights)
    stations(c)
    code_and_docs(c)
    clutter(c, catalog)
    return root
