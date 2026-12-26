"""Make the edited files for part C: a list of names, a CSV file, a log and some prose, each with changes spread over it.

The author of part C wrote this script. Usage: pairs.py FILES_DIR OUT_DIR
"""

import os, sys

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)

def read(name):
    with open(os.path.join(src, name), "rb") as f:
        return f.read().split(b"\n")[:-1]

def write(name, lines, end=b"\n"):
    with open(os.path.join(out, name), "wb") as f:
        f.write(b"\n".join(lines) + end)

# 1. A list of names: some removed, renamed, added, and one block moved.
items = read("items.txt")
new = []
for i, line in enumerate(items):
    if i % 97 == 13:
        continue
    if i % 131 == 40:
        line = b"renamed/" + line
    new.append(line)
    if i % 211 == 100:
        new.append(b"new-file-%d.txt" % i)
block = new[300:320]
del new[300:320]
new[700:700] = block
write("items-new.txt", new)

# 2. A small CSV: sizes changed, rows dropped and added.
rows = read("files.csv")
new = [rows[0]]
for i, row in enumerate(rows[1:]):
    if i % 89 == 7:
        continue
    if i % 23 == 5:
        path, kind, size = row.rsplit(b",", 2)
        row = b"%s,%s,%d" % (path, kind, int(size) + i)
    new.append(row)
    if i % 301 == 150:
        new.append(b"added/file_%d.py,py,%d" % (i, i * 10))
write("files-new.csv", new)

# 3. A medium log: a slice with a few scattered edits and one removed stretch.
log = read("blood/access.log")[:30000]
write("log-old.log", log)
new = []
for i, line in enumerate(log):
    if 12000 <= i < 12040:
        continue
    if i % 1733 == 500:
        line = line.replace(b" INFO ", b" WARN ").replace(b" ERROR ", b" WARN ")
    new.append(line)
    if i % 7001 == 3000:
        new.append(b"app-0 INFO 200 /health 1 request=0000000000000000 client=0 ts=%d" % i)
write("log-new.log", new)

# 4. Prose: the start of all.txt, a word replaced, a section added, no final newline.
text = read("all.txt")[:600]
write("notes-old.md", text)
new = [line.replace(b"Sloplang", b"Slop") for line in text]
new[200:200] = [b"## Added section", b"", b"This paragraph is new.", b""]
del new[400:412]
write("notes-new.md", new, end=b"")
