# Logos YouTube — CAMO Subaquatique

Kit d'identité visuelle pour la chaîne YouTube officielle de **CAMO Subaquatique**, généré en haute résolution vectorielle à partir du logo officiel [`images/logos/camo-subaquatique.svg`](../camo-subaquatique.svg).

## Fichiers prêts pour YouTube Studio

Dans **YouTube Studio → Personnalisation → Image** :

| Fichier | Usage YouTube | Dimensions | Remarques |
| :--- | :--- | :--- | :--- |
| `youtube-profile.png` | **Photo de profil** | `800 × 800 px` | Marge sécuritaire prévue pour le recadrage circulaire de YouTube. |
| `youtube-banner.png` | **Image de bannière** | `2560 × 1440 px` | Logo et textes centrés dans la zone de sécurité tous appareils (`1546 × 423 px`). |
| `youtube-watermark.png` | **Filigrane vidéo** | `150 × 150 px` | PNG transparent à fort contraste (badge bleu royal + bordure or). |
| `local-media/youtube-intro.mp4` | **Bande-annonce de chaîne** | `1920 × 1080 px` (30 fps) | Montage d'introduction (~32 s, H.264 + AAC) à partir des photos du site (généré dans `local-media/`, ignoré par Git). |

Les fichiers `.svg` correspondants sont conservés dans ce même dossier pour l'archivage vectoriel.

## Régénération

Pour modifier le texte, les couleurs ou les proportions des visuels, éditez [`scripts/generate_youtube_logos.py`](../../../scripts/generate_youtube_logos.py) puis exécutez :

```bash
.venv/bin/python3 scripts/generate_youtube_logos.py
```

Pour regénérer la vidéo d'introduction (ou changer les photos / textes / durée), éditez [`scripts/generate_youtube_intro.py`](../../../scripts/generate_youtube_intro.py) puis exécutez :

```bash
.venv/bin/python3 scripts/generate_youtube_intro.py
```
