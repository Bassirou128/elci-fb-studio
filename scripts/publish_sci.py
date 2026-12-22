import io
import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_FILE = ROOT / "template_elci.png"
OUTPUT_IMAGE = ROOT / "post_sci.png"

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


def render_formula_png(formula: str, max_width: int = 900, max_height: int = 180) -> Image.Image:
    expr = formula.strip()
    if not (expr.startswith("$") and expr.endswith("$")):
        expr = f"${expr}$"

    fig = plt.figure(figsize=(10, 2.3), dpi=220)
    fig.patch.set_alpha(0.0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.text(0.5, 0.5, expr, fontsize=42, color="white", ha="center", va="center")

    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    buf.seek(0)

    formula_img = Image.open(buf).convert("RGBA")
    scale = min(max_width / formula_img.width, max_height / formula_img.height, 1.0)
    new_size = (int(formula_img.width * scale), int(formula_img.height * scale))
    return formula_img.resize(new_size, Image.Resampling.LANCZOS)


def generate_sci_image(matiere: str, titre: str, formule: str, niveau: str) -> Path:
    img = Image.open(TEMPLATE_FILE).convert("RGBA").resize((1280, 720))
    draw = ImageDraw.Draw(img)

    cx = 640
    inner_top = 135
    inner_h = 450

    font_sub = load_font(42, bold=True)
    font_title = load_font(38, bold=True)
    font_badge = load_font(26, bold=True)

    # Sous-titre orange souligné
    sub_bbox = draw.textbbox((0, 0), matiere, font=font_sub)
    sub_w = sub_bbox[2] - sub_bbox[0]
    sub_y = inner_top + 60
    draw.text((cx, sub_y), matiere, fill="#d9530f", font=font_sub, anchor="mm")
    draw.rectangle([cx - sub_w // 2, sub_y + 28, cx + sub_w // 2, sub_y + 32], fill="#d9530f")

    # Titre court
    draw.text((cx, inner_top + 135), titre, fill="#ffffff", font=font_title, anchor="mm")

    # Formule scientifique rendue proprement au centre du tableau noir
    formula_img = render_formula_png(formule)
    fx = cx - formula_img.width // 2
    fy = inner_top + 255 - formula_img.height // 2
    img.paste(formula_img, (fx, fy), formula_img)

    # Pastille verte niveau (ex: Tle C & D)
    pill_y = inner_top + inner_h - 62
    draw.rounded_rectangle([cx - 88, pill_y - 30, cx + 88, pill_y + 30], radius=24, fill="#007a2e", outline="#ffffff", width=3)
    draw.text((cx, pill_y), niveau, fill="#ffffff", font=font_badge, anchor="mm")

    img.convert("RGB").save(OUTPUT_IMAGE, "PNG")
    return OUTPUT_IMAGE


def publish_to_facebook(image_path: Path, caption: str) -> dict:
    url = f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}/photos"
    with open(image_path, "rb") as f:
        response = requests.post(
            url,
            data={"caption": caption, "published": "true", "access_token": FB_PAGE_TOKEN},
            files={"source": (image_path.name, f, "image/png")},
            timeout=60,
        )
    if not response.ok:
        print("Réponse exacte de Facebook :", response.status_code, response.text)
    response.raise_for_status()
    return response.json()


def main() -> None:
    matiere = os.environ.get("SCI_MATIERE", "Piège de Maths :")
    titre = os.environ.get("SCI_TITRE", "Simplifie pour x > 0 :")
    formule = os.environ.get("SCI_FORMULE", r"$\ln(e^{2x}) - 2\ln(x)$")
    niveau = os.environ.get("SCI_NIVEAU", "Tle C & D")
    caption = os.environ.get(
        "SCI_CAPTION",
        "PIÈGE DE MATHS (TERM C & D)\n\n"
        "On teste les futurs bacheliers !\n"
        "Quelle est la bonne simplification de l'expression affichée sur le tableau pour x > 0 ?\n\n"
        "A) 0\n"
        "B) 2x − 2 ln(x)\n"
        "C) Une autre réponse (laquelle ?)\n\n"
        "Donne ta réponse en commentaire !\n\n"
        "#EcoleEnLigneCI #Maths #BacCD #CoteDIvoire #Revision",
    )

    image_path = generate_sci_image(matiere, titre, formule, niveau)
    result = publish_to_facebook(image_path, caption)
    print("Publication scientifique réussie :", result)


if __name__ == "__main__":
    main()
