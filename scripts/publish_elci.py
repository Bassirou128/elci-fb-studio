import datetime
import json
import os
import textwrap
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "jours_366.json"
TEMPLATE_FILE = ROOT / "template_elci.png"
OUTPUT_IMAGE = ROOT / "post_du_jour.png"

FB_PAGE_ID = os.environ["FB_PAGE_ID"]
FB_PAGE_TOKEN = os.environ["FB_PAGE_TOKEN"]


def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def get_today_entry(entries: list[dict]) -> dict:
    today_mmdd = datetime.datetime.now(datetime.timezone.utc).strftime("%m-%d")
    for entry in entries:
        if entry.get("date") == today_mmdd:
            return entry
    # Si la date exacte n'est pas encore dans le JSON, on prend la première fiche disponible
    return entries[0]


def generate_image(entry: dict) -> Path:
    img = Image.open(TEMPLATE_FILE).convert("RGBA")
    img = img.resize((1280, 720))
    draw = ImageDraw.Draw(img)

    # Zone centrale du tableau noir (coordonnées alignées sur template_elci.png)
    cx = 640
    inner_top = 135
    inner_h = 450

    font_sub = load_font(44, bold=True)
    font_title = load_font(60, bold=True)
    font_small = load_font(30, bold=True)

    categorie = entry.get("categorie", "Leçon du jour")
    sous_titre = f"{categorie} :"
    titre = entry.get("titre", "").strip()
    jour_label = f"Jour {entry.get('jour', '')}"

    # Sous-titre orange souligné
    sub_bbox = draw.textbbox((0, 0), sous_titre, font=font_sub)
    sub_w = sub_bbox[2] - sub_bbox[0]
    sub_y = inner_top + 65
    draw.text((cx, sub_y), sous_titre, fill="#d9530f", font=font_sub, anchor="mm")
    draw.rectangle(
        [cx - sub_w // 2, sub_y + 30, cx + sub_w // 2, sub_y + 34],
        fill="#d9530f",
    )

    # Titre principal blanc (sur 1 à 2 lignes)
    lines = textwrap.wrap(titre, width=22)[:3]
    start_y = inner_top + 195 if len(lines) == 1 else inner_top + 165
    for i, line in enumerate(lines):
        draw.text((cx, start_y + i * 74), line, fill="#ffffff", font=font_title, anchor="mm")

    # Pastille verte en bas du tableau noir avec le numéro du jour
    pill_y = inner_top + inner_h - 62
    r = 46
    draw.ellipse([cx - r, pill_y - r, cx + r, pill_y + r], fill="#007a2e", outline="#ffffff", width=3)
    draw.text((cx, pill_y), jour_label.replace("Jour ", "J"), fill="#ffffff", font=font_small, anchor="mm")

    img.convert("RGB").save(OUTPUT_IMAGE, "PNG")
    return OUTPUT_IMAGE


def to_bold(text: str) -> str:
    res = []
    for ch in text:
        if "A" <= ch <= "Z":
            res.append(chr(ord(ch) - ord("A") + 0x1D5D4))
        elif "a" <= ch <= "z":
            res.append(chr(ord(ch) - ord("a") + 0x1D5EE))
        elif "0" <= ch <= "9":
            res.append(chr(ord(ch) - ord("0") + 0x1D7EC))
        else:
            res.append(ch)
    return "".join(res)


def to_italic(text: str) -> str:
    res = []
    for ch in text:
        if "A" <= ch <= "Z":
            res.append(chr(ord(ch) - ord("A") + 0x1D434))
        elif "a" <= ch <= "z":
            res.append("\U0001D455" if ch == "h" else chr(ord(ch) - ord("a") + 0x1D44E))
        else:
            res.append(ch)
    return "".join(res)


def build_caption(entry: dict) -> str:
    jour = entry.get("jour", "")
    categorie = entry.get("categorie", "La leçon du jour")
    titre = entry.get("titre", "").strip()

    lignes = [
        f"{to_bold('366 jours pour mieux s\'exprimer en français')} - {to_bold(f'Jour {jour}')}.",
        f"{to_italic(categorie + ' :')} {to_italic(titre)}",
        "",
        entry.get("regle", ""),
        "",
    ]

    exemples = entry.get("exemples", [])
    if exemples:
        lignes.append(f"🔹 {to_bold('À retenir :')}")
        numeros = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
        for i, ex in enumerate(exemples):
            puce = numeros[i] if i < len(numeros) else "•"
            lignes.append(f"{puce} {to_bold(ex.get('cas', ''))}")
            lignes.append(ex.get("texte", ""))
        lignes.append("")

    if entry.get("rappel"):
        lignes.append(f"🔹 {to_bold('La petite astuce :')}")
        lignes.append(entry["rappel"])
        lignes.append("")

    if entry.get("miniQuiz"):
        lignes.append(f"🔸 {to_bold('L\'exercice du jour :')}")
        lignes.append(entry["miniQuiz"])
        lignes.append("")

    lignes.extend([
        f"J'attends vos réponses en commentaire ! Et n'oubliez pas de {to_italic('liker')} la publication si ça vous a aidé !",
        "Abonne-toi à École en ligne C.I pour apprendre chaque jour !",
        "#EcoleEnLigneCI #366JoursDeFrancais #GrammaireFrancaise #ApprendreLeFrancais #CoteDIvoire",
    ])
    return "\n".join(lignes)


def publish_to_facebook(image_path: Path, caption: str) -> dict:
    url = f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}/photos"
    with open(image_path, "rb") as f:
        response = requests.post(
            url,
            data={
                "caption": caption,
                "published": "true",
                "access_token": FB_PAGE_TOKEN,
            },
            files={"source": (image_path.name, f, "image/png")},
            timeout=60,
        )
    if not response.ok:
        print("Réponse exacte de Facebook :", response.status_code, response.text)
    response.raise_for_status()
    return response.json()


def main() -> None:
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        entries = json.load(f)

    entry = get_today_entry(entries)
    image_path = generate_image(entry)
    caption = build_caption(entry)
    result = publish_to_facebook(image_path, caption)
    print(f"Publication réussie pour le jour {entry['jour']} :", result)


if __name__ == "__main__":
    main()
