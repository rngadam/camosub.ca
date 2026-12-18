#!/usr/bin/env python3
"""
Génère le kit complet de logos pour la chaîne YouTube de CAMO Subaquatique
à partir du logo vectoriel officiel `images/logos/camo-subaquatique.svg`.

Fichiers générés dans `images/logos/youtube/` :
  - youtube-profile.png   (800x800 px)   Photo de profil (marge sécuritaire circulaire)
  - youtube-banner.png    (2560x1440 px) Bannière de chaîne (zone de sécurité 1546x423 px)
  - youtube-watermark.png (150x150 px)   Filigrane vidéo (PNG transparent)
  - versions SVG correspondantes pour l'archivage vectoriel

Usage :
  .venv/bin/python3 scripts/generate_youtube_logos.py
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SOURCE_SVG = ROOT_DIR / "images" / "logos" / "camo-subaquatique.svg"
OUT_DIR = ROOT_DIR / "images" / "logos" / "youtube"

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome",
    "chromium",
]

# Palette officielle CAMO Subaquatique (alignée sur og-camo.png et le site)
BLUE_DARK = "#0A1E63"
BLUE_MID = "#13359B"
BLUE_LIGHT = "#1D4AC6"
BLUE_GLOW = "#2F66E8"
GOLD = "#FFD400"
GOLD_DEEP = "#F5B800"
WHITE = "#FFFFFF"
SUBTITLE_COLOR = "#E2ECFF"


def find_chrome() -> str:
    for candidate in CHROME_CANDIDATES:
        if os.path.sep in candidate:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        else:
            res = subprocess.run(["which", candidate], capture_output=True, text=True)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
    raise RuntimeError(
        "Google Chrome / Chromium est requis pour le rendu SVG haute précision."
    )


def extract_diver_paths(svg_path: Path) -> str:
    """Extrait tous les <path> du logo vectoriel officiel."""
    tree = ET.parse(svg_path)
    root = tree.getroot()
    paths = []
    for el in root:
        tag = el.tag.split("}")[-1]
        if tag == "path":
            d = el.attrib.get("d", "")
            el_id = el.attrib.get("id", "")
            if d:
                paths.append(f'<path id="{el_id}" d="{d}" fill="#000000"/>')
    if not paths:
        raise ValueError(f"Aucun <path> trouvé dans {svg_path}")
    return "\n      ".join(paths)


def diver_symbol_defs(diver_paths: str, mask_id: str = "diverMask") -> str:
    """
    Crée un <mask> vectoriel à partir des chemins noirs de camo-subaquatique.svg.
    Le carré [256..768, 256..768] blanc moins les chemins noirs donne la silhouette
    blanche exacte du plongeur sur fond transparent.
    """
    return f"""
    <mask id="{mask_id}" maskUnits="userSpaceOnUse" x="260" y="260" width="504" height="504">
      <rect x="260" y="260" width="504" height="504" fill="#FFFFFF"/>
      {diver_paths}
    </mask>
    """


def diver_group(
    tx: float,
    ty: float,
    scale: float,
    mask_id: str = "diverMask",
    cap_text_color: str = GOLD_DEEP,
    body_fill: str = WHITE,
    show_cap_text: bool = True,
    filter_attr: str = "",
) -> str:
    """
    Place le plongeur centré sur (tx, ty) avec un facteur d'échelle donné.
    Le plongeur dans le SVG source a son centre visuel autour de (523, 512)
    dans le repère 1024x1024 (hauteur ~472, largeur ~382).
    """
    cx, cy = 523.0, 512.0
    cap_text = ""
    if show_cap_text:
        cap_text = f"""
      <text x="492" y="422"
            text-anchor="middle"
            font-family="'Arial Rounded MT Bold', 'Helvetica Neue', Arial, sans-serif"
            font-weight="800"
            font-size="52"
            letter-spacing="2"
            fill="{cap_text_color}">CAMO</text>"""
    return f"""
    <g transform="translate({tx:.2f}, {ty:.2f}) scale({scale:.5f}) translate({-cx:.2f}, {-cy:.2f})" {filter_attr}>
      <rect x="260" y="260" width="504" height="504" fill="{body_fill}" mask="url(#{mask_id})"/>{cap_text}
    </g>"""


def build_profile_svg(diver_paths: str) -> str:
    """Photo de profil YouTube 800x800 px (optimisée pour le recadrage circulaire)."""
    # Cercle inscrit : rayon 400 px.
    # On garde une marge sécuritaire (~16%) afin que le haut du tuba et le menton
    # restent confortablement à l'intérieur du cercle YouTube.
    # Hauteur du plongeur source ~472 px -> à scale=1.18 -> ~557 px de haut (bien dans Ø 800 px).
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 800" width="800" height="800">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{BLUE_DARK}"/>
      <stop offset="55%" stop-color="{BLUE_MID}"/>
      <stop offset="100%" stop-color="{BLUE_LIGHT}"/>
    </linearGradient>
    <radialGradient id="halo" cx="50%" cy="46%" r="48%">
      <stop offset="0%" stop-color="{BLUE_GLOW}" stop-opacity="0.55"/>
      <stop offset="70%" stop-color="{BLUE_MID}" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="{BLUE_DARK}" stop-opacity="0"/>
    </radialGradient>
    <filter id="dropShadow" x="-15%" y="-15%" width="130%" height="130%">
      <feDropShadow dx="0" dy="8" stdDeviation="14" flood-color="#051138" flood-opacity="0.45"/>
    </filter>
    {diver_symbol_defs(diver_paths, "diverMaskProfile")}
  </defs>

  <!-- Fond bleu royal officiel -->
  <rect width="800" height="800" fill="url(#bgGrad)"/>
  <circle cx="400" cy="390" r="380" fill="url(#halo)"/>

  <!-- Ondes aquatiques discrètes -->
  <g fill="none" stroke="{WHITE}" stroke-opacity="0.06" stroke-width="3">
    <circle cx="400" cy="400" r="315"/>
    <circle cx="400" cy="400" r="355"/>
  </g>

  <!-- Plongeur CAMO Subaquatique centré dans la zone circulaire sécuritaire -->
  {diver_group(402, 398, 1.14, "diverMaskProfile", cap_text_color=GOLD_DEEP, filter_attr='filter="url(#dropShadow)"')}
</svg>
"""


def build_banner_svg(diver_paths: str) -> str:
    """
    Bannière YouTube 2560x1440 px.
    Zone de sécurité tous appareils (mobile/desktop/TV) : 1546x423 px centrée
      -> x de 507 à 2053, y de 508.5 à 931.5.
    """
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2560 1440" width="2560" height="1440">
  <defs>
    <linearGradient id="bannerBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#08184F"/>
      <stop offset="48%" stop-color="{BLUE_MID}"/>
      <stop offset="100%" stop-color="{BLUE_LIGHT}"/>
    </linearGradient>
    <radialGradient id="centerGlow" cx="44%" cy="50%" r="46%">
      <stop offset="0%" stop-color="{BLUE_GLOW}" stop-opacity="0.50"/>
      <stop offset="65%" stop-color="{BLUE_MID}" stop-opacity="0.10"/>
      <stop offset="100%" stop-color="#08184F" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="goldLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{GOLD}" stop-opacity="1"/>
      <stop offset="75%" stop-color="{GOLD_DEEP}" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="{GOLD}" stop-opacity="0"/>
    </linearGradient>
    <filter id="bannerShadow" x="-15%" y="-15%" width="130%" height="130%">
      <feDropShadow dx="0" dy="8" stdDeviation="12" flood-color="#040D2E" flood-opacity="0.45"/>
    </filter>
    {diver_symbol_defs(diver_paths, "diverMaskBanner")}
  </defs>

  <!-- Fond complet (TV 2560x1440) -->
  <rect width="2560" height="1440" fill="url(#bannerBg)"/>
  <ellipse cx="1180" cy="720" rx="1150" ry="620" fill="url(#centerGlow)"/>

  <!-- Courbes et bulles aquatiques subtiles pour habiller les zones desktop et TV -->
  <g fill="none" stroke="{WHITE}" stroke-opacity="0.06" stroke-width="3">
    <path d="M -80 280 Q 640 120 1280 260 T 2640 220"/>
    <path d="M -80 340 Q 640 180 1280 320 T 2640 280"/>
    <path d="M -80 1160 Q 640 1300 1280 1140 T 2640 1200"/>
    <path d="M -80 1220 Q 640 1360 1280 1200 T 2640 1260"/>
  </g>
  <g fill="{WHITE}" fill-opacity="0.06">
    <circle cx="240" cy="610" r="28"/>
    <circle cx="310" cy="545" r="14"/>
    <circle cx="275" cy="790" r="18"/>
    <circle cx="2290" cy="600" r="24"/>
    <circle cx="2355" cy="675" r="13"/>
    <circle cx="2240" cy="835" r="32"/>
    <circle cx="2155" cy="545" r="10"/>
    <circle cx="380" cy="870" r="11"/>
  </g>

  <!-- Liserés horizontaux discrets dans la bande desktop (2560x423) -->
  <rect x="0" y="508" width="2560" height="2" fill="{WHITE}" fill-opacity="0.08"/>
  <rect x="0" y="930" width="2560" height="2" fill="{WHITE}" fill-opacity="0.08"/>

  <!-- === ZONE DE SÉCURITÉ CENTRALE (x: 507..2053, y: 508..931) === -->
  <!-- Logo plongeur à gauche dans la zone de sécurité (x ~ 580..845, y ~ 555..885) -->
  {diver_group(712, 720, 0.68, "diverMaskBanner", cap_text_color=GOLD_DEEP, filter_attr='filter="url(#bannerShadow)"')}

  <!-- Bloc texte principal (centré dans la zone de sécurité 507..2053) -->
  <g filter="url(#bannerShadow)">
    <text x="890" y="704"
          font-family="'Helvetica Neue', 'Arial Black', Arial, sans-serif"
          font-weight="900"
          font-size="90"
          letter-spacing="1.5">
      <tspan fill="{GOLD}">CAMO</tspan>
      <tspan fill="{WHITE}" dx="10" font-weight="800">SUBAQUATIQUE</tspan>
    </text>
  </g>

  <!-- Barre d'accent dorée -->
  <rect x="893" y="732" width="1075" height="6" rx="3" fill="url(#goldLine)"/>

  <!-- Sous-titre français demandé -->
  <text x="893" y="794"
        font-family="'Helvetica Neue', Arial, sans-serif"
        font-weight="600"
        font-size="36"
        letter-spacing="1"
        fill="{SUBTITLE_COLOR}">Hockey &amp; Rugby subaquatiques  •  Montréal  •  camosub.ca</text>
</svg>
"""


def build_watermark_svg(diver_paths: str) -> str:
    """
    Filigrane vidéo YouTube 150x150 px (PNG transparent).
    Badge rond bleu royal avec fine bordure dorée et plongeur blanc à fort contraste
    pour rester parfaitement lisible en bas à droite des vidéos (y compris sur l'eau).
    """
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 150 150" width="150" height="150">
  <defs>
    <linearGradient id="wmBg" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{BLUE_DARK}" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="{BLUE_LIGHT}" stop-opacity="0.92"/>
    </linearGradient>
    {diver_symbol_defs(diver_paths, "diverMaskWm")}
  </defs>

  <!-- Badge circulaire semi-opaque à fort contraste sur fond transparent -->
  <circle cx="75" cy="75" r="70" fill="url(#wmBg)" stroke="{GOLD}" stroke-width="5"/>

  <!-- Plongeur vectoriel (sans micro-texte CAMO sur le bonnet pour rester net à 150px) -->
  {diver_group(75, 75, 0.212, "diverMaskWm", show_cap_text=False)}
</svg>
"""


def render_svg_to_png(chrome_bin: str, svg_path: Path, png_path: Path, width: int, height: int) -> None:
    """Rend un fichier SVG en PNG aux dimensions exactes via Chrome headless."""
    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  html, body {{
    margin: 0;
    padding: 0;
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: transparent;
  }}
  img, svg {{
    display: block;
    width: {width}px;
    height: {height}px;
  }}
</style>
</head>
<body>
{svg_path.read_text(encoding="utf-8")}
</body>
</html>
"""
    with tempfile.TemporaryDirectory() as tmpdir:
        html_path = Path(tmpdir) / "render.html"
        html_path.write_text(html, encoding="utf-8")
        cmd = [
            chrome_bin,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--default-background-color=00000000",
            "--force-device-scale-factor=1",
            f"--window-size={width},{height}",
            f"--screenshot={png_path}",
            f"file://{html_path}",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not png_path.exists():
            raise RuntimeError(
                f"Échec du rendu Chrome pour {svg_path.name}:\n{res.stderr}"
            )


def main() -> None:
    chrome_bin = find_chrome()
    diver_paths = extract_diver_paths(SOURCE_SVG)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    assets = [
        ("youtube-profile", build_profile_svg(diver_paths), 800, 800),
        ("youtube-banner", build_banner_svg(diver_paths), 2560, 1440),
        ("youtube-watermark", build_watermark_svg(diver_paths), 150, 150),
    ]

    for name, svg_content, width, height in assets:
        svg_path = OUT_DIR / f"{name}.svg"
        png_path = OUT_DIR / f"{name}.png"
        svg_path.write_text(svg_content, encoding="utf-8")
        render_svg_to_png(chrome_bin, svg_path, png_path, width, height)
        size_kb = png_path.stat().st_size / 1024
        print(f"✓ {png_path.relative_to(ROOT_DIR)} ({width}x{height} px, {size_kb:.1f} Ko)")


if __name__ == "__main__":
    main()
