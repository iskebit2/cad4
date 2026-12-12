from pathlib import Path
import ast
import tokenize
import io

root = Path(r"D:\Program\cad4\domain")
output = Path(r"D:\domain_python2.py")
white_list = ["element.py","definition.py","project.py"]
white_list = ("math_model.py", "scene.py", "grid.py", "plane.py", "lighting.py")
with output.open("w", encoding="utf-8") as out:
    for file in sorted(root.rglob("*.py")):
        dosya = str(file.relative_to(root))
        print(dosya, dosya in white_list)
        if not dosya in white_list:
            continue
        source = file.read_text(encoding="utf-8", errors="ignore")
        lines = source.splitlines()

        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        # Docstring satırlarını belirle
        docstring_lines = set()

        nodes = [tree]
        nodes.extend(
            n for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                              ast.ClassDef))
        )

        for node in nodes:
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, (ast.Str, ast.Constant))
                    and isinstance(node.body[0].value, (ast.Constant, ast.Str))
                    and isinstance(node.body[0].value.value, str)):
                start = node.body[0].lineno
                end = node.body[0].end_lineno
                docstring_lines.update(range(start, end + 1))

        result = []

        for i, line in enumerate(lines, start=1):
            s = line.strip()

            if not s:
                continue
            if s.startswith("#"):
                continue
            # if s.startswith("import ") or s.startswith("from "):
            #     continue
            if i in docstring_lines:
                continue

            result.append(line)

        if result:
            out.write(f"\n\n{'='*70}\n")
            out.write(f"{file.relative_to(root)}\n")
            out.write(f"{'='*70}\n")
            out.write("\n".join(result))

print(f"Tamamlandı: {output}")