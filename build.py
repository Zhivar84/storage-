from pathlib import Path

root = Path(__file__).resolve().parent
src = root / "src"
html = (src / "template.html").read_text(encoding="utf-8")
for key, name in [("CSS", "style.css"), ("JS", "main.js")]:
    html = html.replace("{{" + key + "}}", (src / name).read_text(encoding="utf-8"))
(root / "index.html").write_text(html, encoding="utf-8")
