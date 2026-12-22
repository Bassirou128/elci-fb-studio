import datetime
import io
import json
import os
import re
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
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
    return entries[0]


def render_formula_png(formula: str, max_width: int = 880, max_height: int = 165) -> Image.Image:
    """Rend une expression LaTeX ($...$) en image RGBA blanche à fond transparent."""
    expr = formula.strip()
    if not (expr.startswith("$") and expr.endswith("$")):
        expr = f"${expr}$"

    fig = plt.figure(figsize=(10, 2.2), dpi=220)
    fig.patch.set_alpha(0.0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.text(
        0.5,
        0.5,
        expr,
        fontsize=40,
        color="white",
        ha="center",
        va="center",
    )

    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    buf.seek(0)

    formula_img = Image.open(buf).convert("RGBA")
    # Redimensionne proportionnellement pour tenir dans le tableau noir
    scale = min(max_width / formula_img.width, max_height / formula_img.height, 1.0)
    new_size = (int(formula_img.width * scale), int(formula_img.height * scale))
    return formula_img.resize(new_size, Image.Resampling.LANCZOS)


def clean_latex_for_fb(text: str) -> str:
    """Supprime les délimiteurs $ et les commandes LaTeX courantes dans la légende Facebook."""
    if not text:
        return ""
    replacements = {
        r"\ln": "ln",
        r"\exp": "exp",
        r"\times": "×",
        r"\cdot": "·",
        r"\leq": "≤",
        r"\geq": "≥",
        r"\neq": "≠",
        r"\infty": "∞",
        r"\pi": "π",
        r"\rightarrow": "→",
        r"\Rightarrow": "⇒",
    }
    cleaned = text
    for src, dst in replacements.items():
        cleaned = cleaned.replace(src, dst)
    cleaned = re.sub(r"\^\{([^}]+)\}", r"^(\1)", cleaned)
    cleaned = cleaned.replace("$", "").replace("{", "").replace("}", "")
    return cleaned


def generate_image(entry: dict) -> Path:
    img = Image.open(TEMPLATE_FILE).convert("RGBA")
    img = img.resize((1280, 720))
    draw = ImageDraw.Draw(img)

    # Zone centrale du tableau noir (alignée sur template_elci.png)
    cx = 640
    inner_top = 135
    inner_h = 450

    font_sub = load_font(42, bold=True)
    font_title = load_font(56, bold=True)
    font_small = load_font(26, bold=True)

    categorie = entry.get("categorie", "Leçon du jour")
    sous_titre = f"{categorie} :"
    titre = entry.get("titre", "").strip()
    formule = entry.get("formule", "").strip()
    badge_text = entry.get("niveau") or f"J{entry.get('jour', '')}"

    # Sous-titre orange souligné
    sub_bbox = draw.textbbox((0, 0), sous_titre, font=font_sub)
    sub_w = sub_bbox[2] - sub_bbox[0]
    sub_y = inner_top + 60
    draw.text((cx, sub_y), sous_titre, fill="#d9530f", font=font_sub, anchor="mm")
    draw.rectangle(
        [cx - sub_w // 2, sub_y + 28, cx + sub_w // 2, sub_y + 32],
        fill="#d9530f",
    )

    if formule:
        # Mode scientifique : titre court en haut + formule LaTeX rendue en grand au centre
        if titre:
            font_titre_sci = load_font(38, bold=True)
            draw.text((cx, inner_top + 135), clean_latex_for_fb(titre), fill="#ffffff", font=font_titre_sci, anchor="mm")
        formula_img = render_formula_png(formule)
        fx = cx - formula_img.width // 2
        fy = inner_top + 255 - formula_img.height // 2
        img.paste(formula_img, (fx, fy), formula_img)
    else:
        # Mode classique (français / texte sans formule)
        lines = textwrap.wrap(titre, width=22)[:3]
        start_y = inner_top + 195 if len(lines) == 1 else inner_top + 165
        for i, line in enumerate(lines):
            draw.text((cx, start_y + i * 74), line, fill="#ffffff", font=font_title, anchor="mm")

    # Pastille verte en bas du tableau noir
    pill_y = inner_top + inner_h - 62
    r = 46 if len(badge_text) <= 4 else 58
    if len(badge_text) <= 4:
        draw.ellipse([cx - r, pill_y - r, cx + r, pill_y + r], fill="#007a2e", outline="#ffffff", width=3)
    else:
        draw.rounded_rectangle([cx - r - 20, pill_y - 32, cx + r + 20, pill_y + 32], radius=24, fill="#007a2e", outline="#ffffff", width=3)
    draw.text((cx, pill_y), badge_text, fill="#ffffff", font=font_small, anchor="mm")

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
    titre = clean_latex_for_fb(entry.get("titre", "").strip())

    lignes = [
        f"{to_bold('École en ligne C.I')} - {to_bold(f'Jour {jour}')}." if entry.get("formule") else f"{to_bold('366 jours pour mieux s\'exprimer en français')} - {to_bold(f'Jour {jour}')}.",
        f"{to_italic(categorie + ' :')} {to_italic(titre)}",
        "",
        clean_latex_for_fb(entry.get("regle", "")),
        "",
    ]

    exemples = entry.get("exemples", [])
    if exemples:
        lignes.append(f"🔹 {to_bold('À retenir :' if not entry.get('formule') else 'Propositions :')}")
        numeros = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
        for i, ex in enumerate(exemples):
            cas = clean_latex_for_fb(ex.get("cas", ""))
            texte = clean_latex_for_fb(ex.get("texte", ""))
            if entry.get("formule"):
                lignes.append(f"{to_bold(cas)} {texte}")
            else:
                puce = numeros[i] if i < len(numeros) else "•"
                lignes.append(f"{puce} {to_bold(cas)}")
                lignes.append(texte)
        lignes.append("")

    if entry.get("rappel"):
        lignes.append(f"🔹 {to_bold('La petite astuce :')}")
        lignes.append(clean_latex_for_fb(entry["rappel"]))
        lignes.append("")

    if entry.get("miniQuiz"):
        lignes.append(f"🔸 {to_bold('L\'exercice du jour :')}")
        lignes.append(clean_latex_for_fb(entry["miniQuiz"]))
        lignes.append("")

    hashtags = (
        "#EcoleEnLigneCI #Maths #BacCD #CoteDIvoire #Revision"
        if entry.get("formule")
        else "#EcoleEnLigneCI #366JoursDeFrancais #GrammaireFrancaise #ApprendreLeFrancais #CoteDIvoire"
    )
    lignes.extend([
        f"J'attends vos réponses en commentaire ! Et n'oubliez pas de {to_italic('liker')} la publication si ça vous a aidé !",
        "Abonne-toi à École en ligne C.I pour apprendre chaque jour !",
        hashtags,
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
