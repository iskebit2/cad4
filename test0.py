from pathlib import Path
from data.serializer import load_project_file
p= Path(r"D:\Program\cad4\examples\model.cd4")
proj = load_project_file(p)
print(p, proj.math_model)

p= Path(r"D:\Program\cad4\examples\model1.cd4")
proj = load_project_file(p)
print(p, proj.math_model)