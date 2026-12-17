import gzip
from pathlib import Path

p = Path(r"D:\TeklaModels\Proje\Proje.db1")

raw = gzip.decompress(p.read_bytes())

print("Açılmış boyut:", len(raw))
print("İlk 64 byte:", raw[:64])
print("Hex:", raw[:64].hex(" "))

Path("Proje_unpacked.bin").write_bytes(raw)

print("SQLite:", raw.startswith(b"SQLite format 3"))
print("ZIP:", raw.startswith(b"PK"))
print("GZIP:", raw.startswith(b"\x1f\x8b"))
print("XML:", raw.lstrip().startswith(b"<?xml"))

import re

strings = re.findall(rb"[\x20-\x7e]{6,}", raw)

for s in strings[:100]:
    print(s.decode("ascii", errors="replace"))