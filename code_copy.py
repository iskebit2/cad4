from pathlib import Path

root = Path(r"D:\Program\cad4\ui\widgets")
output = Path(r"D:\polygon_python.txt")

with output.open("w", encoding="utf-8") as out:
    for file in sorted(root.rglob("*.py")):
        lines = []

        for line in file.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()

            if not s:
                continue
            if s.startswith("#"):
                continue
            # if s.startswith("import ") or s.startswith("from "):
            #     continue

            lines.append(line)

        if lines:
            out.write(f"\n\n{'='*70}\n{file.relative_to(root)}\n{'='*70}\n")
            out.write("\n".join(lines))

print(f"Tamamlandı: {output}")