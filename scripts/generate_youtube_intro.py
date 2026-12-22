#!/usr/bin/env python3
"""
Génère la vidéo d'introduction (bande-annonce) de la chaîne YouTube
de CAMO Subaquatique (https://www.youtube.com/@camosub) à partir du
matériel multimédia présent dans le dépôt.

Sortie :
  local-media/youtube-intro.mp4  (1920x1080, 30 fps, H.264 + AAC)

Usage :
  .venv/bin/python3 scripts/generate_youtube_intro.py
"""

from __future__ import annotations

import glob
import math
import os
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "local-media"
OUT_MP4 = OUT_DIR / "youtube-intro.mp4"
PROFILE_SVG = ROOT_DIR / "images" / "logos" / "youtube" / "youtube-profile.svg"
SOURCE_SVG = ROOT_DIR / "images" / "logos" / "camo-subaquatique.svg"

WIDTH = 1920
HEIGHT = 1080
FPS = 30
XFADE_DUR = 0.6

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome",
    "chromium",
]

# Palette officielle CAMO Subaquatique
BLUE_DARK = "#08184F"
BLUE_MID = "#13359B"
BLUE_LIGHT = "#1D4AC6"
BLUE_GLOW = "#2F66E8"
GOLD = "#FFD400"
GOLD_DEEP = "#F5B800"
WHITE = "#FFFFFF"


def find_chrome() -> str:
    for c in CHROME_CANDIDATES:
        if os.path.sep in c:
            if os.path.isfile(c) and os.access(c, os.X_OK):
                return c
        else:
            found = shutil.which(c)
            if found:
                return found
    raise RuntimeError("Google Chrome / Chromium est requis pour les titres graphiques.")


def find_ffmpeg() -> str:
    for candidate in [shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg"]:
        if candidate and os.path.isfile(candidate):
            return candidate
    nix_matches = sorted(glob.glob("/nix/store/*ffmpeg*-bin/bin/ffmpeg"))
    for m in nix_matches:
        if "headless" not in m and os.access(m, os.X_OK):
            return m
    if nix_matches:
        return nix_matches[0]
    raise RuntimeError("FFmpeg est introuvable (PATH, Homebrew ou /nix/store).")


def extract_diver_paths(svg_path: Path) -> str:
    import xml.etree.ElementTree as ET

    tree = ET.parse(svg_path)
    root = tree.getroot()
    paths = []
    for el in root:
        if el.tag.split("}")[-1] == "path":
            d = el.attrib.get("d", "")
            if d:
                paths.append(f'<path d="{d}" fill="#000000"/>')
    return "\n".join(paths)


def diver_svg_inline(diver_paths: str, size: int = 260, mask_id: str = "dm") -> str:
    return f"""
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="260 260 504 504" width="{size}" height="{size}">
      <defs>
        <mask id="{mask_id}" maskUnits="userSpaceOnUse" x="260" y="260" width="504" height="504">
          <rect x="260" y="260" width="504" height="504" fill="#FFFFFF"/>
          {diver_paths}
        </mask>
      </defs>
      <rect x="260" y="260" width="504" height="504" fill="{WHITE}" mask="url(#{mask_id})"/>
      <text x="492" y="422" text-anchor="middle"
            font-family="'Arial Rounded MT Bold', 'Helvetica Neue', Arial, sans-serif"
            font-weight="800" font-size="52" letter-spacing="2" fill="{GOLD_DEEP}">CAMO</text>
    </svg>"""


def render_html_to_png(chrome_bin: str, html: str, out_png: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "slide.html"
        html_path.write_text(html, encoding="utf-8")
        cmd = [
            chrome_bin,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--default-background-color=00000000",
            "--force-device-scale-factor=1",
            f"--window-size={WIDTH},{HEIGHT}",
            f"--screenshot={out_png}",
            f"file://{html_path}",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_png.exists():
            raise RuntimeError(f"Erreur Chrome ({out_png.name}): {res.stderr}")


def build_intro_card_html(diver_paths: str) -> str:
    diver = diver_svg_inline(diver_paths, size=310, mask_id="dmIntro")
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden;
    background: radial-gradient(circle at 50% 45%, {BLUE_GLOW} 0%, {BLUE_MID} 48%, {BLUE_DARK} 100%);
    font-family: 'Helvetica Neue', Arial, sans-serif;
    color: {WHITE};
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    position: relative;
  }}
  .rings {{
    position: absolute; inset: 0; pointer-events: none;
    background:
      radial-gradient(circle at 50% 45%, transparent 280px, rgba(255,255,255,0.06) 281px, transparent 284px),
      radial-gradient(circle at 50% 45%, transparent 430px, rgba(255,255,255,0.05) 431px, transparent 434px),
      radial-gradient(circle at 50% 45%, transparent 600px, rgba(255,255,255,0.04) 601px, transparent 604px);
  }}
  .logo {{ filter: drop-shadow(0 16px 32px rgba(4,12,45,0.5)); margin-bottom: 18px; }}
  h1 {{
    font-size: 98px; font-weight: 900; letter-spacing: 3px;
    text-shadow: 0 8px 24px rgba(4,12,45,0.45);
  }}
  h1 .gold {{ color: {GOLD}; }}
  .bar {{
    width: 680px; height: 6px; border-radius: 3px; margin: 22px 0 26px;
    background: linear-gradient(90deg, transparent, {GOLD}, transparent);
  }}
  .tagline {{
    font-size: 40px; font-weight: 600; color: #E2ECFF; letter-spacing: 1px;
  }}
  .handle {{
    margin-top: 34px;
    padding: 12px 32px; border-radius: 999px;
    background: rgba(255,255,255,0.12); border: 2px solid rgba(255,212,0,0.65);
    font-size: 28px; font-weight: 700; color: {GOLD}; letter-spacing: 1px;
  }}
</style></head><body>
  <div class="rings"></div>
  <div class="logo">{diver}</div>
  <h1><span class="gold">CAMO</span> SUBAQUATIQUE</h1>
  <div class="bar"></div>
  <div class="tagline">Hockey &amp; Rugby subaquatiques • Montréal</div>
  <div class="handle">youtube.com/@camosub</div>
</body></html>"""


def build_outro_card_html(diver_paths: str) -> str:
    diver = diver_svg_inline(diver_paths, size=250, mask_id="dmOutro")
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden;
    background: radial-gradient(circle at 50% 42%, {BLUE_GLOW} 0%, {BLUE_MID} 50%, {BLUE_DARK} 100%);
    font-family: 'Helvetica Neue', Arial, sans-serif;
    color: {WHITE};
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    position: relative;
  }}
  .logo {{ filter: drop-shadow(0 14px 28px rgba(4,12,45,0.5)); margin-bottom: 14px; }}
  h1 {{
    font-size: 84px; font-weight: 900; letter-spacing: 2.5px;
    text-shadow: 0 8px 24px rgba(4,12,45,0.45);
  }}
  h1 .gold {{ color: {GOLD}; }}
  .cta-pill {{
    margin-top: 34px;
    padding: 20px 52px; border-radius: 999px;
    background: {GOLD}; color: {BLUE_DARK};
    font-size: 38px; font-weight: 900; letter-spacing: 0.8px;
    box-shadow: 0 12px 30px rgba(4,12,45,0.45);
  }}
  .place {{
    margin-top: 28px; font-size: 32px; font-weight: 600; color: #E2ECFF;
  }}
  .links {{
    margin-top: 34px; display: flex; gap: 36px; align-items: center;
    font-size: 32px; font-weight: 700; color: {WHITE};
  }}
  .links span.dot {{ color: {GOLD}; }}
  .sub {{
    margin-top: 28px; font-size: 26px; font-weight: 600;
    color: rgba(255,255,255,0.8); letter-spacing: 2px; text-transform: uppercase;
  }}
</style></head><body>
  <div class="logo">{diver}</div>
  <h1><span class="gold">CAMO</span> SUBAQUATIQUE</h1>
  <div class="cta-pill">3 ESSAIS GRATUITS POUR LES NOUVEAUX JOUEURS</div>
  <div class="place">Piscine Joseph-Charbonneau • Montréal</div>
  <div class="links">
    <span>camosub.ca</span>
    <span class="dot">•</span>
    <span>youtube.com/@camosub</span>
  </div>
  <div class="sub">Abonnez-vous pour suivre nos matchs et tournois</div>
</body></html>"""


def build_lower_third_html(title: str, subtitle: str, diver_paths: str) -> str:
    diver = diver_svg_inline(diver_paths, size=76, mask_id="dmBadge")
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden;
    background: transparent;
    font-family: 'Helvetica Neue', Arial, sans-serif;
    position: relative;
  }}
  .vignette {{
    position: absolute; inset: 0;
    background: linear-gradient(180deg, rgba(6,16,52,0.18) 0%, transparent 25%, transparent 62%, rgba(6,16,52,0.78) 100%);
  }}
  .top-badge {{
    position: absolute; top: 44px; right: 56px;
    display: flex; align-items: center; gap: 14px;
    padding: 10px 24px 10px 14px; border-radius: 999px;
    background: rgba(8,24,79,0.76); border: 2px solid rgba(255,212,0,0.65);
    box-shadow: 0 8px 24px rgba(0,0,0,0.35);
  }}
  .top-badge span {{
    font-size: 24px; font-weight: 800; color: {WHITE}; letter-spacing: 1px;
  }}
  .top-badge span.g {{ color: {GOLD}; }}
  .lower-third {{
    position: absolute; left: 86px; bottom: 78px;
    border-left: 8px solid {GOLD};
    padding: 12px 36px 14px 28px;
    background: linear-gradient(90deg, rgba(8,24,79,0.88) 0%, rgba(19,53,155,0.68) 75%, rgba(19,53,155,0) 100%);
    border-radius: 0 14px 14px 0;
  }}
  .lt-title {{
    font-size: 56px; font-weight: 900; color: {WHITE};
    letter-spacing: 2px; text-transform: uppercase;
    text-shadow: 0 4px 14px rgba(0,0,0,0.45);
  }}
  .lt-sub {{
    margin-top: 6px; font-size: 30px; font-weight: 600;
    color: {GOLD}; letter-spacing: 0.5px;
    text-shadow: 0 2px 10px rgba(0,0,0,0.45);
  }}
</style></head><body>
  <div class="vignette"></div>
  <div class="top-badge">
    {diver}
    <span><span class="g">CAMO</span> SUBAQUATIQUE</span>
  </div>
  <div class="lower-third">
    <div class="lt-title">{title}</div>
    <div class="lt-sub">{subtitle}</div>
  </div>
</body></html>"""


def generate_soundtrack(wav_path: Path, duration: float, sample_rate: int = 44100) -> None:
    """
    Synthétise une trame sonore instrumentale douce, rythmée et 100% libre de droits
    (nappes aquatiques + arpège lumineux + pulsation douce, progression Cmaj7 - Am7 - Fmaj7 - G6).
    """
    n_samples = int(duration * sample_rate)
    bpm = 112.0
    beat_dur = 60.0 / bpm

    # Progression d'accords (fréquences Hz)
    chords = [
        [130.81, 261.63, 329.63, 392.00, 493.88],  # Cmaj7
        [110.00, 220.00, 261.63, 329.63, 392.00],  # Am7
        [87.31,  174.61, 220.00, 261.63, 329.63],  # Fmaj7
        [98.00,  196.00, 246.94, 293.66, 329.63],  # G6
    ]
    arp_pattern = [1, 2, 3, 4, 3, 2, 3, 4]

    frames = bytearray()
    two_pi = 2.0 * math.pi

    for i in range(n_samples):
        t = i / sample_rate
        beat = t / beat_dur
        bar = int(beat // 4)
        chord = chords[bar % len(chords)]

        # Enveloppe globale (fondu d'entrée 1.0s, fondu de sortie 2.2s)
        env = 1.0
        if t < 1.0:
            env *= t / 1.0
        if t > duration - 2.2:
            env *= max(0.0, (duration - t) / 2.2)

        # Nappe chaleureuse (pad)
        pad = 0.0
        for idx, freq in enumerate(chord):
            w = 0.22 if idx == 0 else 0.14
            # Légère modulation aquatique
            lfo = 1.0 + 0.002 * math.sin(two_pi * 0.35 * t + idx)
            pad += w * math.sin(two_pi * freq * lfo * t)
        pad *= 0.42

        # Arpège cristallin en croches (8th notes)
        step = int(beat * 2)
        step_t = (beat * 2 - step) * (beat_dur / 2.0)
        arp_note = chord[arp_pattern[step % len(arp_pattern)]] * 2.0
        arp_env = math.exp(-step_t * 9.0) * (1.0 - math.exp(-step_t * 140.0))
        arp = 0.20 * arp_env * (
            math.sin(two_pi * arp_note * t) + 0.25 * math.sin(two_pi * arp_note * 2.0 * t)
        )

        # Pulsation douce sur chaque temps (kick feutré)
        beat_t = (beat - int(beat)) * beat_dur
        kick_freq = 52.0 + 95.0 * math.exp(-beat_t * 32.0)
        kick_env = math.exp(-beat_t * 14.0) * (1.0 - math.exp(-beat_t * 250.0))
        kick = 0.24 * kick_env * math.sin(two_pi * kick_freq * beat_t)

        sample = (pad + arp + kick) * env * 0.72
        sample = max(-0.95, min(0.95, sample))
        val = int(sample * 32767)
        frames += struct.pack("<hh", val, val)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)


def make_photo_clip(
    ffmpeg: str,
    photo_path: Path,
    overlay_png: Path,
    out_clip: Path,
    duration: float,
    motion: str,
) -> None:
    """Crée un clip 1080p fluide (effet Ken Burns + overlay transparent)."""
    total_frames = int(round(duration * FPS))
    # Pré-échelle en 2x (3840x2160) pour un zoompan sans tremblement
    if motion == "zoom_in":
        zp = (
            f"zoompan=z='1.0+0.10*on/{total_frames}':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    elif motion == "zoom_out":
        zp = (
            f"zoompan=z='1.10-0.10*on/{total_frames}':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    elif motion == "pan_right":
        zp = (
            f"zoompan=z='1.10':"
            f"x='(iw-iw/zoom)*on/{total_frames}':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    else:  # pan_left
        zp = (
            f"zoompan=z='1.10':"
            f"x='(iw-iw/zoom)*(1-on/{total_frames})':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )

    fc = (
        f"[0:v]scale=3840:2160:force_original_aspect_ratio=increase,"
        f"crop=3840:2160,setsar=1,{zp},format=rgba[bg];"
        f"[1:v]format=rgba[ov];"
        f"[bg][ov]overlay=0:0:shortest=1,format=yuv420p[v]"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-t", f"{duration:.2f}", "-i", str(photo_path),
        "-loop", "1", "-t", f"{duration:.2f}", "-i", str(overlay_png),
        "-filter_complex", fc,
        "-map", "[v]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p",
        str(out_clip),
    ]
    subprocess.run(cmd, check=True)


def make_card_clip(ffmpeg: str, card_png: Path, out_clip: Path, duration: float, zoom_in: bool = True) -> None:
    """Crée un clip 1080p pour une carte titre (intro / outro) avec micro-zoom élégant."""
    total_frames = int(round(duration * FPS))
    z_expr = f"1.0+0.04*on/{total_frames}" if zoom_in else f"1.04-0.04*on/{total_frames}"
    fc = (
        f"[0:v]scale=3840:2160,setsar=1,"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p[v]"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-t", f"{duration:.2f}", "-i", str(card_png),
        "-filter_complex", fc,
        "-map", "[v]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-r", str(FPS), "-pix_fmt", "yuv420p",
        str(out_clip),
    ]
    subprocess.run(cmd, check=True)


def main() -> None:
    chrome = find_chrome()
    ffmpeg = find_ffmpeg()
    diver_paths = extract_diver_paths(SOURCE_SVG)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Définition du montage (8 scènes, ~31 s net avec fondus enchaînés de 0.6 s)
    photo_scenes = [
        {
            "photo": ROOT_DIR / "images" / "hockey-drill.jpg",
            "title": "Hockey sous-marin",
            "subtitle": "Vitesse, stratégie et jeu d'équipe en apnée",
            "duration": 4.4,
            "motion": "zoom_in",
        },
        {
            "photo": ROOT_DIR / "images" / "hockey.jpg",
            "title": "Action au fond du bassin",
            "subtitle": "Un sport collectif spectaculaire en 3 dimensions",
            "duration": 4.4,
            "motion": "pan_right",
        },
        {
            "photo": ROOT_DIR / "images" / "rugby.jpg",
            "title": "Rugby subaquatique",
            "subtitle": "Agilité, passes sous-marines et intensité",
            "duration": 4.4,
            "motion": "zoom_in",
        },
        {
            "photo": ROOT_DIR / "images" / "rugby-drill.jpg",
            "title": "Entraînements & initiations",
            "subtitle": "Ouvert à tous les niveaux, dans une ambiance accueillante",
            "duration": 4.2,
            "motion": "zoom_out",
        },
        {
            "photo": ROOT_DIR / "competitions" / "uwh-nationals-2025" / "match8" / "20-depart.png",
            "title": "Matchs & tournois",
            "subtitle": "Suivez nos équipes partout au Québec et au Canada",
            "duration": 4.2,
            "motion": "pan_left",
        },
        {
            "photo": ROOT_DIR / "competitions" / "uwh-nationals-2025" / "match9" / "20-postmatch.jpg",
            "title": "Une communauté passionnée",
            "subtitle": "Piscine Joseph-Charbonneau • Montréal",
            "duration": 4.2,
            "motion": "zoom_in",
        },
    ]

    intro_dur = 4.0
    outro_dur = 5.2
    durations = [intro_dur] + [s["duration"] for s in photo_scenes] + [outro_dur]
    total_dur = sum(durations) - XFADE_DUR * (len(durations) - 1)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        clips: list[Path] = []

        print("1/4 Rendu des cartes titres et bandeaux graphiques...")
        intro_png = tmp / "intro.png"
        render_html_to_png(chrome, build_intro_card_html(diver_paths), intro_png)
        intro_clip = tmp / "clip_00.mp4"
        make_card_clip(ffmpeg, intro_png, intro_clip, intro_dur, zoom_in=True)
        clips.append(intro_clip)

        for idx, scene in enumerate(photo_scenes, start=1):
            ov_png = tmp / f"ov_{idx:02d}.png"
            render_html_to_png(
                chrome,
                build_lower_third_html(scene["title"], scene["subtitle"], diver_paths),
                ov_png,
            )
            clip_path = tmp / f"clip_{idx:02d}.mp4"
            print(f"2/4 Montage scène {idx}/{len(photo_scenes)} : {scene['title']}...")
            make_photo_clip(
                ffmpeg,
                scene["photo"],
                ov_png,
                clip_path,
                scene["duration"],
                scene["motion"],
            )
            clips.append(clip_path)

        outro_png = tmp / "outro.png"
        render_html_to_png(chrome, build_outro_card_html(diver_paths), outro_png)
        outro_clip = tmp / f"clip_{len(clips):02d}.mp4"
        make_card_clip(ffmpeg, outro_png, outro_clip, outro_dur, zoom_in=False)
        clips.append(outro_clip)

        print(f"3/4 Synthèse de la bande sonore ({total_dur:.1f} s)...")
        wav_path = tmp / "soundtrack.wav"
        generate_soundtrack(wav_path, total_dur)

        print("4/4 Assemblage final 1080p H.264 + AAC avec transitions fondues...")
        inputs: list[str] = []
        for c in clips:
            inputs += ["-i", str(c)]
        inputs += ["-i", str(wav_path)]
        audio_idx = len(clips)

        # Chaîne de filtres xfade
        filter_parts = []
        cur_label = "[0:v]"
        cur_offset = durations[0] - XFADE_DUR
        for i in range(1, len(clips)):
            next_label = f"[v{i}]" if i < len(clips) - 1 else "[vout]"
            filter_parts.append(
                f"{cur_label}[{i}:v]xfade=transition=fade:duration={XFADE_DUR:.2f}:offset={cur_offset:.2f}{next_label}"
            )
            cur_label = next_label
            if i < len(clips) - 1:
                cur_offset += durations[i] - XFADE_DUR

        # Ajout fondu d'entrée/sortie vidéo
        filter_parts[-1] = filter_parts[-1].replace("[vout]", "[vxf]")
        filter_parts.append(
            f"[vxf]fade=t=in:st=0:d=0.6,fade=t=out:st={total_dur - 0.8:.2f}:d=0.8,format=yuv420p[vout]"
        )

        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            *inputs,
            "-filter_complex", ";".join(filter_parts),
            "-map", "[vout]",
            "-map", f"{audio_idx}:a",
            "-c:v", "libx264", "-preset", "medium", "-crf", "21",
            "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(OUT_MP4),
        ]
        subprocess.run(cmd, check=True)

    size_mb = OUT_MP4.stat().st_size / (1024 * 1024)
    print(f"✓ Vidéo générée : {OUT_MP4.relative_to(ROOT_DIR)} ({WIDTH}x{HEIGHT}, {total_dur:.1f} s, {size_mb:.2f} Mo)")


if __name__ == "__main__":
    main()
