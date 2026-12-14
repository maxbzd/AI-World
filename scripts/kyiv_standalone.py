"""Package one city and its local data in a single offline HTML file."""

import json
import re
import sys
from base64 import b64encode
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "viewer"
directory = json.loads((root / "data/cities.json").read_bytes())
city = sys.argv[sys.argv.index("--city") + 1] if "--city" in sys.argv else "kyiv"
if city not in {c["id"] for c in directory["cities"]}:
    raise SystemExit("Unknown city")
data = root / "data/kyiv2019" if city == "kyiv" else root / "data/atlas" / city


def uri(content, mime="text/javascript"):
    return f"data:{mime};base64," + b64encode(content).decode("ascii")


def read(name):
    return (root / name).read_text(encoding="utf-8")


# Data URLs have no base path. Give each relative module a bare import name.
modules = {
    "three": uri((root / "vendor/three.module.min.js").read_bytes()),
    "icons": uri((root / "app/ui/icons.js").read_bytes()),
}
for source in sorted((root / "kyiv").glob("*.js")):
    code = source.read_text(encoding="utf-8")
    code = code.replace("../vendor/three.module.min.js", "three").replace(
        "../app/ui/icons.js", "icons"
    )
    code = re.sub(r"""from ['"]\./(\w+)\.js['"]""", r"from '\1'", code)
    modules[source.stem] = uri(code.encode("utf-8"))

files = {
    f.name: b64encode(f.read_bytes()).decode("ascii")
    for f in sorted(data.iterdir())
    if f.suffix in (".bin", ".json")
}
overview = uri((data / "overview.png").read_bytes(), "image/png")
panorama = uri((data / "panorama.png").read_bytes(), "image/png")
html = read("kyiv.html")
if "--block" in sys.argv[2:]:
    if city != "kyiv":
        raise SystemExit("The Podil slice requires Kyiv")
    # Same terrain and vector tiles as the game. Limit panning and omit
    # the remote districts and panorama in the small downloadable demo.
    selected = {
        f"{i}_{j}.bin" for i in range(-4, 1) for j in range(-14, -8)
    } | {"index.json", "relief.bin"}
    files = {name: value for name, value in files.items() if name in selected}
    index = json.loads((data / "index.json").read_bytes())
    index["cells"] = [c for c in index["cells"] if c + ".bin" in selected]
    files["index.json"] = b64encode(json.dumps(index).encode()).decode()
    overview = panorama = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E".replace("'", "%22")
    html = html.replace("<body>", '<body data-start="khoryva" data-block="90542032">')
elif "--maidan" in sys.argv[2:]:
    html = html.replace("<body>", '<body data-start="maidan">')
elif "--streets" in sys.argv[2:]:
    streets = {"newyork": "marks", "kyiv": "khoryva", "warsaw": "polna"}
    start = streets.get(city, "quarter")
    html = html.replace("<body>", f'<body data-start="{start}">')
elif "--banks" in sys.argv[2:]:
    html = html.replace("<body>", '<body data-start="banks">')
# The residents view requires the game server.
html = re.sub(r'<a\s+id="classic".*?</a>', "", html, flags=re.DOTALL)
css = read("kyiv/view.css").replace(
    "url(../data/kyiv2019/overview.png)", "var(--kyiv-map)"
)
html = re.sub(
    r'<link rel="stylesheet"[^>]*>', lambda _: "<style>" + css + "</style>", html
)
notices = (
    read("vendor/three.LICENSE.txt")
    + "\n"
    + read("data/kyiv2019/SOURCES.txt" if city == "kyiv" else "data/atlas/SOURCES.txt")
)
html = html.replace("<head>", "<head>\n<!-- " + notices + " -->")
entry = '<script type="module" src="./kyiv/main.js"></script>'
assert entry in html and 'id="classic"' not in html and "<style>" in html
html = html.replace(
    entry,
    f"""
<script>
window.cityDirectory = {json.dumps(directory).replace("<", chr(92) + "u003c")};
window.atlasCity = {json.dumps(city)};
window.kyivFiles = {json.dumps(files)};
window.kyivOverview = '{overview}';
window.kyivPanorama = '{panorama}';
document.getElementById('map').style.setProperty('--kyiv-map', 'url(' + window.kyivOverview + ')');
</script>
<script type="importmap">{json.dumps({"imports": modules})}</script>
<script type="module">import 'main'</script>""",
)
Path(sys.argv[1]).write_text(html, encoding="utf-8")
