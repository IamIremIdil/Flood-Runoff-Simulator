"""Run from flood_runoff-simulator/:  python update/apply.py   (safe to run twice; keeps .bak copies)"""
import shutil
from pathlib import Path
here, root = Path(__file__).parent, Path.cwd()
front, app = root / "frontend", root / "backend" / "app"

def add(path, marker, text):
    s = path.read_text(encoding="utf-8")
    if marker in s:
        return
    shutil.copy(path, f"{path}.bak")
    path.write_text(s + text, encoding="utf-8")

assert (app / "main.py").exists() and (front / "app.js").exists(), "Run this inside flood_runoff-simulator/"
shutil.copy(here / "auth.py", app)
for name in ("login.html", "globe.js"):
    shutil.copy(here / name, front)
add(app / "main.py", "auth.guard", "\n\nfrom . import auth\napp.include_router(auth.router)\napp.middleware('http')(auth.guard)\n")
if "site_builder" not in (app / "main.py").read_text(encoding="utf-8"):
    add(app / "main.py", "site_builder", "from . import site_builder\napp.include_router(site_builder.router)\n")
add(front / "app.js", "window.sim", "\nwindow.sim = { scene, renderer, camera, state: () => ({ t: currentTerrain, m: terrainMesh, f: simFrames[currentFrameIdx], mode: simMode }) };\n")
page = front / "index.html"
s = page.read_text(encoding="utf-8")
if "globe.js" not in s:
    shutil.copy(page, f"{page}.bak")
    page.write_text(s.replace("</body>", '  <script type="module" src="/static/globe.js"></script>\n</body>'), encoding="utf-8")

add(app / "site_builder.py", "def rename_site", """

class Rename(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


@router.patch("/api/sites/{site_id}")
def rename_site(site_id: str, req: Rename) -> dict[str, str]:
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "Enter a name.")
    for path in get_config_dir().glob("*.y*ml"):
        text = path.read_text(encoding="utf-8")
        if yaml.safe_load(text).get("site_id") == site_id:
            line = yaml.safe_dump({"name": name}, allow_unicode=True, width=1000).strip()
            # Only the name line changes, so comments and the cache id stay
            path.write_text(re.sub(r"(?m)^name:.*$", lambda _: line, text, count=1), encoding="utf-8")
            return {"site_id": site_id, "name": name}
    raise HTTPException(404, "Site not found.")
""")

def swap(path, old, new):
    s = path.read_text(encoding="utf-8")
    if new in s:
        return
    if old not in s:
        print(f"Not changed, line not found: {path.name}: {old}")
        return
    if not Path(f"{path}.bak").exists():
        shutil.copy(path, f"{path}.bak")
    path.write_text(s.replace(old, new, 1), encoding="utf-8")

# Hover no longer turns the terrain; drag still does (OrbitControls)
swap(front / "app.js", "spinTheta -= ev.movementX", "// spinTheta -= ev.movementX")
swap(front / "app.js", "spinPhi -= ev.movementY", "// spinPhi -= ev.movementY")
swap(root / "backend" / "Dockerfile", "COPY app ./app", "COPY pytest.ini .\nCOPY app ./app")
print("Done.")
