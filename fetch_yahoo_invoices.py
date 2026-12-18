#!/usr/bin/env python3
"""
Extraction en lecture seule des factures, reçus, avis de paiement et relevés
depuis Yahoo Mail (IMAP SSL) vers ./factures_yahoo_2026/ avec index.csv.

Garanties lecture seule :
- Sélection des dossiers avec readonly=True
- Téléchargement exclusif via BODY.PEEK[...] (ne marque jamais comme lu)
- Aucune suppression, modification ou déplacement de courriels

Usage :
    export YAHOO_APP_PASSWORD="votre-mot-de-passe-d-application"
    python3 fetch_yahoo_invoices.py
"""

from __future__ import annotations

import argparse
import csv
import email
import email.policy
import hashlib
import html
import imaplib
import os
import re
import ssl
import sys
import unicodedata
from datetime import date, datetime, timedelta
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Configuration par défaut
# ---------------------------------------------------------------------------

IMAP_HOST = "imap.mail.yahoo.com"
IMAP_PORT = 993
DEFAULT_EMAIL = "rngadam@yahoo.com"
DEFAULT_START_DATE = "2026-01-01"
DEFAULT_END_DATE = "2026-12-17"
DEFAULT_OUTPUT_DIR = Path("./factures_yahoo_2026")

# Dossiers IMAP à ignorer par défaut
SKIP_FOLDERS_NORMALIZED = {
    "trash",
    "deleted",
    "deleted messages",
    "deleted items",
    "corbeille",
    "bulk",
    "bulk mail",
    "spam",
    "junk",
    "indesirables",
    "courrier indesirable",
    "draft",
    "drafts",
    "brouillons",
    "sent",
    "sent items",
    "sent messages",
    "envoyes",
    "elements envoyes",
}

# Mots-clés financiers (FR + EN, comparés sans accents et en minuscules)
FINANCIAL_KEYWORDS = [
    # Français
    "facture",
    "recu",
    "paiement",
    "releve",
    "avis de paiement",
    "avis de cotisation",
    "etat de compte",
    "confirmation de paiement",
    "confirmation de commande",
    "bordereau",
    "cotisation",
    "renouvellement",
    "abonnement",
    "prelevement",
    "solde a payer",
    "montant du",
    "montant a payer",
    "echeance",
    "assurances",
    "assurance",
    "prime d'assurance",
    "impot",
    "taxes",
    # Anglais
    "invoice",
    "receipt",
    "payment",
    "statement",
    "billing",
    "bill is ready",
    "your bill",
    "monthly bill",
    "order confirmation",
    "payment confirmation",
    "payment received",
    "amount due",
    "balance due",
    "past due",
    "autopay",
    "auto-pay",
    "subscription",
    "renewal",
    "insurance",
    "tax notice",
    "notice of assessment",
    "charge summary",
    "trip with uber",
    "your uber receipt",
]

# Mots-clés courts pour la recherche IMAP TEXT (ASCII sans accents)
IMAP_BODY_SEARCH_TERMS = [
    "facture",
    "invoice",
    "receipt",
    "payment",
    "statement",
    "paiement",
    "releve",
    "recu",
]

# Fournisseurs ciblés (clé normalisée -> nom propre affiché dans les noms de fichiers)
KNOWN_VENDORS: list[tuple[str, str]] = [
    ("hydro-quebec", "Hydro-Québec"),
    ("hydro quebec", "Hydro-Québec"),
    ("hydroquebec", "Hydro-Québec"),
    ("hydro", "Hydro-Québec"),
    ("revenu quebec", "Revenu Québec"),
    ("revenuquebec", "Revenu Québec"),
    ("cnesst", "CNESST"),
    ("communauto", "Communauto"),
    ("bixi", "BIXI"),
    ("stm.info", "STM"),
    ("stm", "STM"),
    ("bell.ca", "Bell"),
    ("bell canada", "Bell"),
    ("bell", "Bell"),
    ("telus", "Telus"),
    ("uber", "Uber"),
    ("bmo", "BMO"),
    ("vanguard", "Vanguard"),
    ("ovhcloud", "OVHcloud"),
    ("ovh", "OVHcloud"),
    ("google", "Google"),
    ("amazon", "Amazon"),
    ("desjardins", "Desjardins"),
    ("beneva", "Beneva"),
    ("intact", "Intact Assurances"),
    ("assurances", "Assurances"),
    ("assurance", "Assurances"),
    ("insurance", "Assurances"),
]

# Extensions et types MIME acceptés pour les pièces jointes
ALLOWED_EXTENSIONS = {
    ".pdf",
    ".csv",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".tif",
    ".tiff",
}

MIME_TO_EXT = {
    "application/pdf": ".pdf",
    "text/csv": ".csv",
    "application/csv": ".csv",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/tiff": ".tiff",
}

# Taille minimale (en octets) pour conserver une image inline (filtre les logos/pixels de suivi)
MIN_INLINE_IMAGE_BYTES = 20_000


# ---------------------------------------------------------------------------
# Utilitaires texte, normalisation et décodage
# ---------------------------------------------------------------------------

def strip_accents(text: str) -> str:
    """Supprime les accents et normalise en minuscules pour la recherche."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def decode_mime_header(value: str | None) -> str:
    """Décode un en-tête MIME potentiellement encodé (UTF-8, ISO-8859-1, etc.)."""
    if not value:
        return ""
    parts = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            enc = charset or "utf-8"
            try:
                parts.append(chunk.decode(enc, errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def sanitize_filename_component(text: str, max_len: int = 60) -> str:
    """
    Nettoie une portion de nom de fichier selon la convention :
    - Espaces uniquement (aucun underscore '_')
    - Supprime les caractères interdits par les systèmes de fichiers
    - Conserve les accents français (é, è, ê, à, ç, É, À, etc.)
    """
    if not text:
        return ""
    # Remplacer les underscores et séparateurs de chemin par des espaces
    cleaned = text.replace("_", " ").replace("/", " ").replace("\\", " ")
    # Supprimer les caractères interdits Windows/macOS/Drive
    cleaned = re.sub(r'[:*?"<>|\r\n\t]+', " ", cleaned)
    # Supprimer les caractères de contrôle
    cleaned = "".join(ch for ch in cleaned if ch.isprintable())
    # Réduire les espaces multiples
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rsplit(" ", 1)[0].strip(" .-") or cleaned[:max_len].strip(" .-")
    return cleaned


def html_to_plain_text(html_content: str) -> str:
    """Convertit grossièrement du HTML en texte brut pour l'analyse de mots-clés et montants."""
    # Retirer les blocs script et style
    text = re.sub(r"(?is)<(script|style|head).*?>.*?</\1>", " ", html_content)
    # Remplacer les balises de bloc par des sauts de ligne
    text = re.sub(r"(?i)</?(p|div|br|tr|li|h[1-6]|table)[^>]*>", "\n", text)
    # Retirer toutes les autres balises
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Détection : fournisseur, montant, devise, statut, pertinence
# ---------------------------------------------------------------------------

def match_vendor(sender: str, subject: str, body: str = "") -> str:
    """Identifie le nom propre du fournisseur à partir de l'expéditeur ou du sujet."""
    haystack = strip_accents(f"{sender} {subject}")
    for key, display_name in KNOWN_VENDORS:
        # Pour les sigles courts (stm, bmo, ovh, bell), exiger des bornes de mots
        if len(key) <= 4 and " " not in key and "." not in key:
            if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", haystack):
                return display_name
        else:
            if key in haystack:
                return display_name

    # Repli sur le nom d'affichage ou le domaine de l'expéditeur
    display_name, addr = parseaddr(sender)
    display_name = decode_mime_header(display_name).strip(' "\'')
    if display_name and "@" not in display_name:
        return sanitize_filename_component(display_name, max_len=35)

    if "@" in addr:
        domain = addr.split("@", 1)[1].lower()
        # Retirer les préfixes communs (mail., billing., noreply., etc.)
        parts = [p for p in domain.split(".") if p not in {"com", "ca", "org", "net", "io", "co", "fr", "qc", "gouv", "info", "mail", "email", "mg", "e", "em", "alerts", "billing", "noreply"}]
        if parts:
            vendor_guess = parts[-1].capitalize()
            return sanitize_filename_component(vendor_guess, max_len=35)

    # Dernier recours dans le corps
    if body:
        body_norm = strip_accents(body[:2000])
        for key, display_name in KNOWN_VENDORS:
            if len(key) > 4 and key in body_norm:
                return display_name

    return "Fournisseur"


def has_keyword_match(text: str) -> tuple[bool, bool]:
    """
    Retourne (match_financial, match_vendor).
    - match_financial : présence d'un mot-clé financier (facture, invoice, receipt, etc.)
    - match_vendor : présence d'un fournisseur ciblé (Bell, Telus, Hydro, etc.)
    """
    norm = strip_accents(text)

    match_financial = False
    for kw in FINANCIAL_KEYWORDS:
        if len(kw) <= 4 and " " not in kw:
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", norm):
                match_financial = True
                break
        elif kw in norm:
            match_financial = True
            break

    match_vendor_flag = False
    for key, _ in KNOWN_VENDORS:
        if len(key) <= 4 and " " not in key and "." not in key:
            if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", norm):
                match_vendor_flag = True
                break
        elif key in norm:
            match_vendor_flag = True
            break

    return match_financial, match_vendor_flag


def parse_number(raw: str) -> float | None:
    """Convertit une chaîne numérique FR ou EN (ex. '1 234,56' ou '1,234.56') en float."""
    s = raw.strip().replace("\xa0", "").replace(" ", "")
    if not s:
        return None
    # Format français avec virgule décimale : 123,45 ou 1.234,56
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # Si exactement 2 chiffres après la virgule -> décimale FR
        if re.search(r",\d{2}$", s):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    try:
        val = float(s)
        if 0.01 <= val <= 1_000_000.0:
            return val
    except ValueError:
        return None
    return None


def detect_amount_and_currency(subject: str, body: str) -> tuple[str, str]:
    """
    Détecte le montant principal et la devise dans le sujet et le corps du courriel.
    Retourne (montant_formate_ex_45.99, devise_ex_CAD) ou ("", "") si absent/incertain.
    """
    text = f"{subject}\n{body[:8000]}"

    # 1. Recherche prioritaire près d'un libellé explicite (Total, Montant, Amount due, etc.)
    labeled_patterns = [
        # Libellé suivi d'un montant avec devise avant : Total: $45.99 / Total : CAD 45.99
        r"(?i)(?:montant\s+(?:total|pay[eé]|d[uû]|[aà]\s+payer)|total\s+(?:pay[eé]|factur[eé]|ttc|due|paid|charged)?|solde\s+[aà]\s+payer|amount\s+(?:due|paid|charged)|balance\s+due|payment\s+amount|grand\s+total)\s*[:\-]?\s*(?:(?P<cur_pre>CA\$|US\$|CAD|USD|EUR|€|\$)\s*)?(?P<num>\d{1,3}(?:[ \xa0,]\d{3})*(?:[.,]\d{2}))(?:\s*(?P<cur_post>CAD|USD|EUR|€|\$))?",
    ]

    for pat in labeled_patterns:
        for m in re.finditer(pat, text):
            cur_pre = (m.group("cur_pre") or "").strip()
            cur_post = (m.group("cur_post") or "").strip()
            if not cur_pre and not cur_post:
                continue
            val = parse_number(m.group("num"))
            if val is not None:
                currency = normalize_currency(cur_pre or cur_post, text)
                return f"{val:.2f}", currency

    # 2. Recherche générique d'un montant explicite avec symbole monétaire (ex: 45,99 $ ou $45.99)
    generic_patterns = [
        r"(?P<cur_pre>CA\$|US\$|\$|€)\s*(?P<num>\d{1,3}(?:[ \xa0,]\d{3})*(?:[.,]\d{2}))(?:\s*(?P<cur_post>CAD|USD|EUR))?",
        r"(?P<num>\d{1,3}(?:[ \xa0]\d{3})*(?:[.,]\d{2}))\s*(?P<cur_post>CA\$|US\$|\$|€|CAD|USD|EUR)\b",
    ]

    candidates: list[tuple[float, str]] = []
    # Chercher d'abord dans le sujet, puis dans le corps
    for scope in (subject, body[:5000]):
        for pat in generic_patterns:
            for m in re.finditer(pat, scope):
                val = parse_number(m.group("num"))
                if val is None:
                    continue
                cur_token = (m.groupdict().get("cur_pre") or "") + " " + (m.groupdict().get("cur_post") or "")
                currency = normalize_currency(cur_token.strip(), text)
                candidates.append((val, currency))
        if candidates:
            break

    if candidates:
        # Prendre le montant le plus plausible (souvent le premier dans le sujet, ou le max non absurde)
        val, currency = candidates[0] if len(candidates) == 1 else max(candidates[:5], key=lambda x: x[0])
        return f"{val:.2f}", currency

    return "", ""


def normalize_currency(token: str, full_text: str) -> str:
    """Normalise le code devise (CAD, USD, EUR)."""
    t = token.upper()
    if "EUR" in t or "€" in t:
        return "EUR"
    if "US$" in t or "USD" in t:
        return "USD"
    if "CA$" in t or "CAD" in t:
        return "CAD"
    # Si seulement '$', déduire selon le contexte du courriel (CAD par défaut au Québec)
    upper_ctx = full_text[:4000].upper()
    if "USD" in upper_ctx and "CAD" not in upper_ctx:
        return "USD"
    return "CAD"


def detect_payment_status(subject: str, body: str) -> str:
    """
    Détecte le statut de paiement : 'PAYÉ', 'À PAYER' ou '' si incertain.
    """
    norm = strip_accents(f"{subject}\n{body[:4000]}")

    paid_cues = [
        "merci pour votre paiement",
        "thank you for your payment",
        "paiement recu",
        "payment received",
        "paiement confirme",
        "payment confirmed",
        "paiement accepte",
        "payment successful",
        "recu de paiement",
        "payment receipt",
        "votre recu",
        "your receipt",
        "receipt from",
        "facture payee",
        "paid in full",
        "status: paid",
        "statut : paye",
        "statut: paye",
        "prelevement automatique effectue",
        "a ete preleve",
        "has been charged",
        "we charged your",
        "solde : 0,00",
        "solde: 0,00",
        "balance: $0.00",
        "amount due: $0.00",
    ]

    due_cues = [
        "solde a payer",
        "montant a payer",
        "montant du",
        "amount due",
        "balance due",
        "payment due",
        "past due",
        "en retard",
        "veuillez payer",
        "please pay",
        "pay now",
        "payer maintenant",
        "date d'echeance",
        "due date",
        "a regler avant",
        "facture a payer",
        "en attente de paiement",
    ]

    is_paid = any(cue in norm for cue in paid_cues)
    is_due = any(cue in norm for cue in due_cues)

    if is_paid and not is_due:
        return "PAYÉ"
    if is_due and not is_paid:
        return "À PAYER"
    return ""


def clean_subject_for_filename(subject: str, vendor: str) -> str:
    """Nettoie le sujet pour le nom de fichier (retire Re:/Fwd:, doublon fournisseur, etc.)."""
    s = re.sub(r"(?i)^(?:(?:re|fwd|fw|tr)\s*:\s*)+", "", subject).strip()
    # Retirer le nom du fournisseur s'il apparaît déjà en début de sujet
    if vendor and vendor != "Fournisseur":
        pattern = rf"(?i)^{re.escape(vendor)}\s*[:\-–—|]*\s*"
        s_stripped = re.sub(pattern, "", s).strip()
        if s_stripped:
            s = s_stripped
    s = sanitize_filename_component(s, max_len=55)
    return s or "Document"


def build_filename(
    date_str: str,
    vendor: str,
    subject: str,
    amount: str,
    currency: str,
    status: str,
    ext: str,
    extra_label: str = "",
) -> str:
    """
    Construit le nom de fichier selon la convention exacte :
    "YYYY-MM-DD Fournisseur Sujet Montant$ PAYÉ ou À PAYER.ext"
    - Espaces uniquement, aucun '_'
    - Omet montant et/ou statut si absent ou incertain
    """
    parts = [date_str]

    vendor_clean = sanitize_filename_component(vendor, max_len=30)
    if vendor_clean:
        parts.append(vendor_clean)

    subj_clean = clean_subject_for_filename(subject, vendor_clean)
    if subj_clean:
        parts.append(subj_clean)

    if extra_label:
        extra_clean = sanitize_filename_component(extra_label, max_len=30)
        if extra_clean and strip_accents(extra_clean) not in strip_accents(subj_clean):
            parts.append(extra_clean)

    if amount:
        if currency == "EUR":
            parts.append(f"{amount}€")
        elif currency == "USD":
            parts.append(f"{amount}$ USD")
        else:
            parts.append(f"{amount}$")

    if status in {"PAYÉ", "À PAYER"}:
        parts.append(status)

    stem = " ".join(p for p in parts if p)
    # Garantie finale : aucun underscore dans le nom de fichier
    stem = stem.replace("_", " ")
    stem = re.sub(r"\s+", " ", stem).strip(" .-")

    ext_clean = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    return f"{stem}{ext_clean}"


# ---------------------------------------------------------------------------
# Génération HTML propre pour les courriels sans pièce jointe
# ---------------------------------------------------------------------------

def render_clean_email_html(
    date_iso: str,
    sender: str,
    subject: str,
    folder: str,
    amount: str,
    currency: str,
    status: str,
    html_body: str,
    text_body: str,
) -> bytes:
    """Génère une copie HTML propre et autonome du courriel avec en-tête récapitulatif."""
    meta_rows = [
        ("Date", date_iso),
        ("Expéditeur", sender),
        ("Objet", subject),
        ("Dossier IMAP", folder),
    ]
    if amount:
        meta_rows.append(("Montant détecté", f"{amount} {currency}".strip()))
    if status:
        meta_rows.append(("Statut", status))

    meta_html = "\n".join(
        f"<tr><th style='text-align:left;padding:4px 12px 4px 0;color:#555;white-space:nowrap;'>{html.escape(k)}</th>"
        f"<td style='padding:4px 0;color:#111;'>{html.escape(v)}</td></tr>"
        for k, v in meta_rows
    )

    if html_body.strip():
        body_section = html_body
    else:
        body_section = (
            "<pre style='white-space:pre-wrap;font-family:-apple-system,BlinkMacSystemFont,"
            "Segoe UI,Roboto,sans-serif;font-size:14px;line-height:1.5;'>"
            f"{html.escape(text_body)}</pre>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <title>{html.escape(subject or 'Document')}</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      margin: 24px auto;
      max-width: 900px;
      padding: 0 16px;
      color: #1a1a1a;
      background: #ffffff;
    }}
    .email-header {{
      background: #f5f7fa;
      border: 1px solid #d9e1ec;
      border-radius: 8px;
      padding: 16px 20px;
      margin-bottom: 24px;
      font-size: 14px;
    }}
    .email-body {{
      border-top: 1px solid #e5e7eb;
      padding-top: 16px;
    }}
  </style>
</head>
<body>
  <div class="email-header">
    <table style="border-collapse:collapse;width:100%;">
      {meta_html}
    </table>
  </div>
  <div class="email-body">
    {body_section}
  </div>
</body>
</html>
"""
    return doc.encode("utf-8")


# ---------------------------------------------------------------------------
# Gestion des dossiers IMAP et sauvegarde dédupliquée (SHA-256)
# ---------------------------------------------------------------------------

def parse_imap_list_line(line: bytes) -> tuple[str, str] | None:
    """Extrait (flags, nom_du_dossier) depuis une ligne retournée par IMAP LIST."""
    text = line.decode("utf-8", errors="replace")
    m = re.match(r'^\((?P<flags>[^)]*)\)\s+(?:"(?P<delim>[^"]*)"|NIL)\s+(?P<name>.+)$', text)
    if not m:
        return None
    flags = m.group("flags")
    name = m.group("name").strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return flags, name


def quote_imap_mailbox(name: str) -> str:
    """Entoure le nom de dossier de guillemets si nécessaire pour IMAP SELECT."""
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def load_existing_hashes(output_dir: Path) -> dict[str, str]:
    """Charge les empreintes SHA-256 des fichiers déjà présents dans le dossier de sortie."""
    hashes: dict[str, str] = {}
    if not output_dir.exists():
        return hashes
    for p in output_dir.iterdir():
        if p.is_file() and p.name != "index.csv":
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            hashes[digest] = p.name
    return hashes


def save_deduplicated_file(
    output_dir: Path,
    desired_filename: str,
    content: bytes,
    known_hashes: dict[str, str],
) -> tuple[str, bool]:
    """
    Sauvegarde le fichier uniquement si son SHA-256 n'existe pas déjà.
    Retourne (nom_fichier_final, est_nouveau).
    """
    digest = hashlib.sha256(content).hexdigest()
    if digest in known_hashes:
        return known_hashes[digest], False

    base = Path(desired_filename).stem
    ext = Path(desired_filename).suffix
    candidate = desired_filename
    counter = 2
    while (output_dir / candidate).exists():
        candidate = f"{base} {counter}{ext}"
        counter += 1

    (output_dir / candidate).write_bytes(content)
    known_hashes[digest] = candidate
    return candidate, True


def parse_message_date(msg: email.message.Message) -> date | None:
    """Parse la date d'un message email."""
    raw_date = msg.get("Date")
    if not raw_date:
        return None
    try:
        dt = parsedate_to_datetime(raw_date)
        return dt.date()
    except Exception:
        return None


def extract_bodies(msg: email.message.Message) -> tuple[str, str]:
    """Extrait (text_body, html_body) d'un message MIME."""
    text_parts: list[str] = []
    html_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = (part.get_content_disposition() or "").lower()
            if disp == "attachment":
                continue
            if ctype == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    text_parts.append(payload.decode(charset, errors="replace"))
            elif ctype == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    html_parts.append(payload.decode(charset, errors="replace"))
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                text_parts.append(decoded)

    text_body = "\n".join(text_parts).strip()
    html_body = "\n".join(html_parts).strip()
    if not text_body and html_body:
        text_body = html_to_plain_text(html_body)
    return text_body, html_body


def extract_qualifying_attachments(msg: email.message.Message) -> list[tuple[str, str, bytes]]:
    """
    Extrait les pièces jointes PDF/CSV/images pertinentes.
    Retourne une liste de tuples (nom_original, extension, octets).
    """
    results: list[tuple[str, str, bytes]] = []
    if not msg.is_multipart():
        return results

    for part in msg.walk():
        if part.is_multipart():
            continue
        ctype = (part.get_content_type() or "").lower()
        disp = (part.get_content_disposition() or "").lower()
        raw_filename = part.get_filename()
        filename = decode_mime_header(raw_filename) if raw_filename else ""

        ext = Path(filename).suffix.lower() if filename else ""
        if not ext and ctype in MIME_TO_EXT:
            ext = MIME_TO_EXT[ctype]

        # Vérifier que le type est PDF, CSV ou image
        is_allowed = (
            ext in ALLOWED_EXTENSIONS
            or ctype == "application/pdf"
            or ctype in {"text/csv", "application/csv"}
            or ctype.startswith("image/")
        )
        if not is_allowed:
            continue

        payload = part.get_payload(decode=True)
        if not payload:
            continue

        # Filtrer les petites images inline (logos, icônes, pixels de suivi)
        is_image = ctype.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff"}
        has_cid = bool(part.get("Content-ID"))
        if is_image and (disp == "inline" or (disp != "attachment" and has_cid)) and len(payload) < MIN_INLINE_IMAGE_BYTES:
            continue

        # S'assurer qu'une extension valide est définie
        if not ext:
            ext = MIME_TO_EXT.get(ctype, ".bin")
        if ext not in ALLOWED_EXTENSIONS:
            continue

        results.append((filename, ext, payload))

    return results


# ---------------------------------------------------------------------------
# Collecte IMAP principale
# ---------------------------------------------------------------------------

def collect_candidate_uids(
    imap: imaplib.IMAP4_SSL,
    start_d: date,
    end_d: date,
) -> list[bytes]:
    """
    Identifie les UIDs pertinents dans le dossier courant (en lecture seule via BODY.PEEK).
    Combine :
    1) Analyse locale des en-têtes (Date, From, Subject) sur toute la période
    2) Recherche IMAP TEXT sur les mots-clés financiers clés pour attraper les corps sans sujet explicite
    """
    since_str = start_d.strftime("%d-%b-%Y")
    before_str = (end_d + timedelta(days=1)).strftime("%d-%b-%Y")

    typ, data = imap.uid("search", None, "SINCE", since_str, "BEFORE", before_str)
    if typ != "OK" or not data or not data[0]:
        return []

    all_uids = data[0].split()
    candidate_uids: set[bytes] = set()

    # Pass 1 : inspection rapide des en-têtes par lots de 100 (BODY.PEEK -> ne marque pas comme lu)
    batch_size = 100
    for i in range(0, len(all_uids), batch_size):
        batch = all_uids[i : i + batch_size]
        uid_set = b",".join(batch).decode("ascii")
        typ, fetched = imap.uid(
            "fetch",
            uid_set,
            "(UID BODY.PEEK[HEADER.FIELDS (DATE FROM SUBJECT)])",
        )
        if typ != "OK" or not fetched:
            continue
        for item in fetched:
            if not isinstance(item, tuple) or len(item) < 2:
                continue
            meta, raw_headers = item[0], item[1]
            m_uid = re.search(rb"UID\s+(\d+)", meta)
            if not m_uid:
                continue
            uid = m_uid.group(1)
            hdr_msg = email.message_from_bytes(raw_headers, policy=email.policy.default)
            subj = decode_mime_header(hdr_msg.get("Subject"))
            sender = decode_mime_header(hdr_msg.get("From"))
            fin_hit, vendor_hit = has_keyword_match(f"{sender} {subj}")
            if fin_hit or vendor_hit:
                candidate_uids.add(uid)

    # Pass 2 : recherche IMAP sur le corps pour les termes financiers majeurs
    for term in IMAP_BODY_SEARCH_TERMS:
        try:
            typ, sdata = imap.uid("search", None, "SINCE", since_str, "BEFORE", before_str, "TEXT", f'"{term}"')
            if typ == "OK" and sdata and sdata[0]:
                candidate_uids.update(sdata[0].split())
        except imaplib.IMAP4.error:
            continue

    # Retourner dans l'ordre numérique des UIDs
    return sorted(candidate_uids, key=lambda u: int(u))


def run(args: argparse.Namespace) -> int:
    password = os.environ.get("YAHOO_APP_PASSWORD", "").strip()
    if not password:
        print(
            "Erreur : la variable d'environnement YAHOO_APP_PASSWORD n'est pas définie.\n"
            "Définissez-la avant d'exécuter le script :\n"
            '  export YAHOO_APP_PASSWORD="votre-mot-de-passe-application"\n'
            f"  python3 {Path(__file__).name}",
            file=sys.stderr,
        )
        return 1

    start_d = date.fromisoformat(args.start_date)
    end_d = date.fromisoformat(args.end_date)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    known_hashes = load_existing_hashes(output_dir)
    index_rows: list[dict[str, str]] = []

    print(f"Connexion SSL en lecture seule à {IMAP_HOST}:{IMAP_PORT} ({args.email})...")
    ssl_ctx = ssl.create_default_context()
    imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, ssl_context=ssl_ctx)

    try:
        imap.login(args.email, password)
        print("Connexion réussie.")

        # Lister les dossiers IMAP
        typ, mailboxes = imap.list()
        if typ != "OK" or not mailboxes:
            print("Impossible de lister les dossiers IMAP.", file=sys.stderr)
            return 1

        folders_to_scan: list[str] = []
        if args.folders:
            folders_to_scan = [f.strip() for f in args.folders.split(",") if f.strip()]
        else:
            for line in mailboxes:
                if not isinstance(line, bytes):
                    continue
                parsed = parse_imap_list_line(line)
                if not parsed:
                    continue
                flags, folder_name = parsed
                if "\\Noselect" in flags:
                    continue
                norm_name = strip_accents(folder_name.split("/")[-1].strip())
                if not args.include_sent and norm_name in SKIP_FOLDERS_NORMALIZED:
                    continue
                if args.include_sent and norm_name in (SKIP_FOLDERS_NORMALIZED - {"sent", "sent items", "sent messages", "envoyes", "elements envoyes"}):
                    continue
                folders_to_scan.append(folder_name)

        print(f"Dossiers IMAP analysés ({len(folders_to_scan)}) : {', '.join(folders_to_scan)}")

        total_saved = 0
        total_dupes = 0
        total_emails_matched = 0

        for folder in folders_to_scan:
            # LECTURE SEULE STRICTE : readonly=True
            typ, _ = imap.select(quote_imap_mailbox(folder), readonly=True)
            if typ != "OK":
                print(f"  [Ignoré] Impossible d'ouvrir le dossier : {folder}")
                continue

            uids = collect_candidate_uids(imap, start_d, end_d)
            print(f"  Dossier '{folder}' : {len(uids)} courriel(s) candidat(s) entre {start_d} et {end_d}.")

            for uid in uids:
                # BODY.PEEK[] garantit que le drapeau \Seen n'est jamais modifié
                typ, msg_data = imap.uid("fetch", uid, "(BODY.PEEK[])")
                if typ != "OK" or not msg_data:
                    continue

                raw_email = None
                for part in msg_data:
                    if isinstance(part, tuple) and len(part) >= 2:
                        raw_email = part[1]
                        break
                if not raw_email:
                    continue

                msg = email.message_from_bytes(raw_email, policy=email.policy.default)
                msg_date = parse_message_date(msg)
                if msg_date is None:
                    continue
                if msg_date < start_d or msg_date > end_d:
                    continue

                date_str = msg_date.isoformat()
                sender = decode_mime_header(msg.get("From"))
                subject = decode_mime_header(msg.get("Subject"))
                text_body, html_body = extract_bodies(msg)

                attachments = extract_qualifying_attachments(msg)
                att_names = " ".join(name for name, _, _ in attachments)

                # Vérifier la pertinence globale (sujet + expéditeur + corps + pièces jointes)
                fin_hit, vendor_hit = has_keyword_match(f"{sender} {subject} {att_names} {text_body[:4000]}")
                amount, currency = detect_amount_and_currency(subject, text_body)
                status = detect_payment_status(subject, text_body)

                # Si seul un fournisseur générique (ex. Google/Amazon) matche sans indice financier ni pièce jointe ni montant -> ignorer
                if not fin_hit and not attachments and not amount:
                    continue
                if not fin_hit and not vendor_hit:
                    continue

                vendor = match_vendor(sender, subject, text_body)
                total_emails_matched += 1

                if attachments:
                    for idx, (orig_name, ext, payload) in enumerate(attachments):
                        extra = ""
                        if len(attachments) > 1 and orig_name:
                            extra = Path(orig_name).stem
                        desired_name = build_filename(
                            date_str=date_str,
                            vendor=vendor,
                            subject=subject,
                            amount=amount,
                            currency=currency,
                            status=status,
                            ext=ext,
                            extra_label=extra,
                        )
                        saved_name, is_new = save_deduplicated_file(output_dir, desired_name, payload, known_hashes)
                        if is_new:
                            total_saved += 1
                        else:
                            total_dupes += 1

                        index_rows.append(
                            {
                                "Date": date_str,
                                "Expéditeur": sender,
                                "Objet": subject,
                                "Montant détecté": amount,
                                "Devise": currency if amount else "",
                                "Nom du fichier sauvegardé": saved_name,
                                "Dossier IMAP": folder,
                            }
                        )
                else:
                    # Pas de pièce jointe -> sauvegarder une copie HTML propre si le corps contient une facture/reçu
                    if fin_hit or amount:
                        html_bytes = render_clean_email_html(
                            date_iso=date_str,
                            sender=sender,
                            subject=subject,
                            folder=folder,
                            amount=amount,
                            currency=currency,
                            status=status,
                            html_body=html_body,
                            text_body=text_body,
                        )
                        desired_name = build_filename(
                            date_str=date_str,
                            vendor=vendor,
                            subject=subject,
                            amount=amount,
                            currency=currency,
                            status=status,
                            ext=".html",
                        )
                        saved_name, is_new = save_deduplicated_file(output_dir, desired_name, html_bytes, known_hashes)
                        if is_new:
                            total_saved += 1
                        else:
                            total_dupes += 1

                        index_rows.append(
                            {
                                "Date": date_str,
                                "Expéditeur": sender,
                                "Objet": subject,
                                "Montant détecté": amount,
                                "Devise": currency if amount else "",
                                "Nom du fichier sauvegardé": saved_name,
                                "Dossier IMAP": folder,
                            }
                        )

        # Trier l'index chronologiquement et écrire index.csv (UTF-8 BOM pour Excel / Google Sheets)
        index_rows.sort(key=lambda r: (r["Date"], r["Nom du fichier sauvegardé"]))
        index_path = output_dir / "index.csv"
        fieldnames = [
            "Date",
            "Expéditeur",
            "Objet",
            "Montant détecté",
            "Devise",
            "Nom du fichier sauvegardé",
            "Dossier IMAP",
        ]
        with index_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(index_rows)

        print("\n--- Résumé ---")
        print(f"Courriels pertinents traités : {total_emails_matched}")
        print(f"Nouveaux fichiers sauvegardés : {total_saved}")
        print(f"Doublons évités (SHA-256)     : {total_dupes}")
        print(f"Dossier de sortie             : {output_dir.resolve()}")
        print(f"Index récapitulatif           : {index_path.resolve()}")
        return 0

    finally:
        try:
            imap.logout()
        except Exception:
            pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extrait en lecture seule les factures et reçus 2026 depuis Yahoo Mail (IMAP SSL)."
    )
    parser.add_argument("--email", default=os.environ.get("YAHOO_EMAIL", DEFAULT_EMAIL), help="Adresse Yahoo Mail")
    parser.add_argument("--start-date", default=DEFAULT_START_DATE, help="Date de début inclusive (YYYY-MM-DD)")
    parser.add_argument("--end-date", default=DEFAULT_END_DATE, help="Date de fin inclusive (YYYY-MM-DD)")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Dossier de sortie local")
    parser.add_argument("--folders", default="", help="Liste de dossiers IMAP séparés par des virgules (ex: INBOX,Archive)")
    parser.add_argument("--include-sent", action="store_true", help="Inclure également le dossier Envoyés/Sent")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
