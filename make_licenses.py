"""Writes THIRD-PARTY-NOTICES.txt from the packages installed on this PC."""
import os, re, sys
from importlib import metadata

todo = ["numpy", "sounddevice", "zeroconf", "pywebview", "pythonnet", "clr_loader", "pyinstaller"]
seen, out, missing = set(), ["Third-party software included with this program.\n"], []

def add(title, path):
    with open(path, encoding="utf-8", errors="replace") as f:
        out.append(f"\n{'=' * 70}\n{title}\n{'=' * 70}\n{f.read()}")

while todo:
    name = todo.pop().lower().replace("_", "-")
    if name in seen:
        continue
    seen.add(name)
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        continue
    files = [f for f in dist.files or [] if re.search(r"licen[sc]e|copying|notice", f.name, re.I)
             and not f.name.endswith((".py", ".pyc"))]
    title = f"{name} {dist.version}  ({dist.metadata.get('License-Expression') or dist.metadata.get('License') or 'see text'})"[:200]
    if files:
        for f in files:
            add(f"{title} - {f.name}", f.locate())
    else:
        missing.append(name)
        out.append(f"\n{title}\n{dist.metadata.get('Home-page') or ''}\n")
    if name != "pyinstaller":
        for req in dist.requires or []:
            if "extra ==" not in req:
                todo.append(re.split(r"[ ;<>=!~\[(]", req)[0])

python_license = os.path.join(sys.base_prefix, "LICENSE.txt")
if os.path.exists(python_license):
    add(f"Python {sys.version.split()[0]}", python_license)
else:
    missing.append("Python")
try:
    import _sounddevice_data
    for root, _, names in os.walk(list(_sounddevice_data.__path__)[0]):
        for n in names:
            if n.lower().endswith((".md", ".txt")):
                add(f"PortAudio - {n}", os.path.join(root, n))
except ImportError:
    missing.append("PortAudio")

with open("THIRD-PARTY-NOTICES.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("Wrote THIRD-PARTY-NOTICES.txt")
print("No license text found for:", ", ".join(missing) or "nothing")
