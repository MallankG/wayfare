"""Draw the five trip photos (illustrations, so nothing here needs a licence): uv run python demo/wayfare/fixtures/make.py"""

from pathlib import Path

from playwright.sync_api import sync_playwright

SUN = '<circle cx="{}" cy="{}" r="{}" fill="{}"/>'
SCENES = {
    "monastery": ("#8fc7e8", "#fbe9c6", SUN.format(960, 170, 60, "#fff3cf") + '<rect y="640" width="1200" height="260" fill="#7fa36b"/><rect x="90" y="420" width="1020" height="240" fill="#f3dfb6"/><rect x="90" y="400" width="1020" height="26" fill="#d9bd86"/>'
        + "".join(f'<path d="M{120+i*98} 660v-130a36 44 0 0 1 72 0v130z" fill="#a97f4c"/><path d="M{150+i*98} 400l8-40 8 40z" fill="#d9bd86"/>' for i in range(10))
        + '<rect x="520" y="250" width="130" height="410" fill="#ecd3a2"/><path d="M510 250h150l-75-130z" fill="#c99f62"/><path d="M548 660v-150a37 50 0 0 1 74 0v150z" fill="#7d5a33"/>'),
    "tarts": ("#f4ead7", "#e5d1ae", '<rect y="560" width="1200" height="340" fill="#2f6f8f"/>' + "".join(f'<path d="M{x} 560h60v60h-60z" fill="#f7f3ea" opacity=".85"/>' for x in range(0, 1200, 120))
        + '<ellipse cx="600" cy="640" rx="440" ry="130" fill="#fff"/><ellipse cx="600" cy="630" rx="380" ry="100" fill="#eef1f2"/>'
        + "".join(f'<path d="M{x-115} {y}h230l-34 78h-162z" fill="#c9853b"/><ellipse cx="{x}" cy="{y}" rx="115" ry="46" fill="#e0a04d"/><ellipse cx="{x}" cy="{y}" rx="94" ry="35" fill="#ffd35c"/><ellipse cx="{x-24}" cy="{y-6}" rx="26" ry="9" fill="#7a3d12"/><ellipse cx="{x+32}" cy="{y+8}" rx="20" ry="7" fill="#8f4a17"/>' for x, y in [(440, 560), (760, 560), (600, 620)])),
    "river": ("#5aa9d6", "#cfe9f3", SUN.format(250, 180, 56, "#fff7dc") + '<path d="M0 560q300-90 620-40t580-30v100H0z" fill="#6b9a78"/><rect y="580" width="1200" height="320" fill="#2b7ea6"/><path d="M0 470h1200" stroke="#c0392b" stroke-width="12"/><path d="M0 300Q320 560 640 290Q920 560 1200 330" fill="none" stroke="#c0392b" stroke-width="9"/>'
        + "".join(f'<rect x="{x}" y="250" width="22" height="350" fill="#c0392b"/>' for x in (300 - 10, 640, 1000)) + '<path d="M700 700h210l-40 46H740z" fill="#fff"/><path d="M800 690V560l90 130z" fill="#fff"/><path d="M60 760h300M480 820h260M860 800h240" stroke="#8cc6dd" stroke-width="7"/>'),
    "castle": ("#f7b267", "#fde3b8", SUN.format(930, 300, 80, "#fff1c4") + '<path d="M0 640Q340 420 640 470t560 150v280H0z" fill="#5d7a4c"/><path d="M220 540V360h60v-30h40v30h40v-30h40v30h150V270h40v-30h36v30h40v-30h36v30h40v110h150v-28h36v28h44v160z" fill="#b58a5a"/><path d="M400 540v-70a30 34 0 0 1 60 0v70z" fill="#69492b"/>'
        + "".join(f'<rect x="{40+i*118}" y="{690+(i%3)*24}" width="104" height="210" fill="{c}"/><path d="M{30+i*118} {690+(i%3)*24}h124l-62-50z" fill="#c8553d"/><rect x="{70+i*118}" y="{740+(i%3)*24}" width="24" height="36" fill="#3a5a78"/>' for i, c in enumerate(["#fdf0dc", "#f7d9c4", "#fff7e6", "#f3c9b0", "#fdf0dc", "#ffe9c7", "#fff7e6", "#f7d9c4", "#fdf0dc", "#f3c9b0"]))),
    "viewpoint": ("#3b2f6b", "#ff9966", SUN.format(600, 520, 95, "#ffd98a") + '<rect y="560" width="1200" height="120" fill="#7c5a8f"/><path d="M0 590q300-40 600-10t600-20v100H0z" fill="#4d3a6e"/>'
        + "".join(f'<rect x="{i*75}" y="{640+(i*37)%70}" width="72" height="300" fill="{["#2d2350","#352a5c","#271e46"][i%3]}"/><rect x="{20+i*75}" y="{690+(i*37)%70}" width="13" height="18" fill="#ffcf70"/><rect x="{44+i*75}" y="{726+(i*37)%70}" width="13" height="18" fill="#ffcf70"/>' for i in range(16))
        + '<path d="M1020 900V560" stroke="#171030" stroke-width="22"/><ellipse cx="1020" cy="500" rx="190" ry="76" fill="#171030"/><ellipse cx="930" cy="540" rx="120" ry="46" fill="#171030"/>'),
}
with sync_playwright() as p:
    page = p.chromium.launch(channel="chrome").new_page(viewport={"width": 1200, "height": 900})
    for name, (top, bottom, art) in SCENES.items():
        page.set_content(f'<body style="margin:0"><svg width="1200" height="900"><defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="{top}"/><stop offset=".75" stop-color="{bottom}"/></linearGradient></defs><rect width="1200" height="900" fill="url(#g)"/>{art}</svg>')
        page.screenshot(path=str(Path(__file__).parent / f"{name}.png"))
