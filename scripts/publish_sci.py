import io
import json
import os
import random
import re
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
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

# Secours si l'API Gemini ou la lecture des commentaires est temporairement indisponible
FALLBACK_TOPICS = [
    {
        "matiere": "Piège de Maths :",
        "titre": "Simplifie pour x > 0 :",
        "formule": r"$\ln(e^{2x}) - 2\ln(x)$",
        "niveau": "Tle C & D",
        "caption": (
            "PIÈGE DE MATHS (TLE C & D)\n\n"
            "On teste les futurs bacheliers !\n"
            "Pour x > 0, quelle est la bonne simplification de l'expression sur le tableau ?\n\n"
            "A) 0\n"
            "B) 2x − 2 ln(x)\n"
            "C) Une autre réponse (laquelle ?)\n\n"
            "Donne ta réponse en commentaire !\n\n"
            "#EcoleEnLigneCI #Maths #BacCD #CoteDIvoire #Revision"
        ),
    },
    {
        "matiere": "Défi BEPC 3e :",
        "titre": "Calcule l'hypoténuse BC :",
        "formule": r"$AB = 6\ \mathrm{cm},\quad AC = 8\ \mathrm{cm}$",
        "niveau": "3ème",
        "caption": (
            "DÉFI MATHS 3E (BEPC)\n\n"
            "Le triangle ABC est rectangle en A.\n"
            "Avec AB = 6 cm et AC = 8 cm, combien mesure le côté [BC] ?\n\n"
            "A) 14 cm\n"
            "B) 10 cm\n"
            "C) 28 cm\n\n"
            "Écris ta réponse et la propriété utilisée en commentaire !\n\n"
            "#EcoleEnLigneCI #BEPC #Maths3e #CoteDIvoire #Revision"
        ),
    },
    {
        "matiere": "Physique-Chimie :",
        "titre": "Vitesse moyenne :",
        "formule": r"$v = \frac{d}{t}$",
        "niveau": "3e / 2nde",
        "caption": (
            "QUIZ PHYSIQUE-CHIMIE\n\n"
            "Un élève parcourt 18 km en 30 minutes.\n"
            "Quelle est sa vitesse moyenne en km/h ?\n\n"
            "A) 9 km/h\n"
            "B) 36 km/h\n"
            "C) 60 km/h\n\n"
            "Attention au piège des unités ! Donne ta réponse en commentaire.\n\n"
            "#EcoleEnLigneCI #PhysiqueChimie #CoteDIvoire #Revision"
        ),
    },
]


def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def fetch_recent_posts_and_comments(limit: int = 12) -> str:
    """Récupère les dernières publications (dont vidéos) et les commentaires des élèves."""
    url = f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}/posts"
    params = {
        "fields": "message,comments.limit(15){message}",
        "limit": limit,
        "access_token": FB_PAGE_TOKEN,
    }
    try:
        r = requests.get(url, params=params, timeout=30)
        if not r.ok:
            print("Lecture des posts récents impossible :", r.status_code, r.text)
            return ""
        data = r.json().get("data", [])
        blocs = []
        for idx, post in enumerate(data, 1):
            msg = (post.get("message") or "").strip().replace("\n", " ")
            if not msg:
                continue
            comms = [
                c.get("message", "").strip()
                for c in post.get("comments", {}).get("data", [])
                if c.get("message")
            ]
            bloc = f"Post {idx} : {msg[:260]}"
            if comms:
                bloc += "\nCommentaires : " + " | ".join(comms[:8])
            blocs.append(bloc)
        return "\n\n".join(blocs)
    except Exception as e:
        print("Erreur lors de la lecture Facebook :", e)
        return ""


def clean_latex_for_fb(text: str) -> str:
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
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = text.replace("$", "").replace("{", "").replace("}", "")
    # Force un retour à la ligne propre devant A), B), C) et les hashtags
    text = re.sub(r"\s*([ABC]\))", r"\n\1", text)
    text = re.sub(r"\s*(#\w+)", r"\n\n\1", text, count=1)
    text = re.sub(r"\s*(Donne ta réponse|Écris ta réponse|Quelle est)", r"\n\n\1", text)
    return text.strip()


def generate_post_with_gemini(history_text: str) -> dict | None:
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY absente, utilisation d'un sujet de secours.")
        return None

    prompt = f"""Tu es le professeur principal d'École en ligne C.I. (programme secondaire ivoirien : 3e, 2nde C, 1re D, Terminale C et D en Mathématiques, Physique-Chimie et SVT).

Analyse ces publications récentes (y compris les vidéos) et les commentaires des élèves :
---
{history_text or "Aucun historique disponible."}
---

Ta mission :
1. Si des commentaires montrent une incompréhension, une erreur fréquente ou une question d'un élève sur un post/vidéo récent, crée une NOUVELLE publication ciblée pour éclaircir ce point.
2. Sinon, propose un NOUVEAU défi différent des posts récents : INTERDICTION de répéter la même matière ou la même formule (ex: n'utilise PAS v = d/t ni la cinématique si le dernier post était en Physique-Chimie). Varie entre Mathématiques (fonctions, suites, limites, vecteurs, probabilités, géométrie 3e) et Physique-Chimie (chimie organique, réactions, électricité, forces).
3. Écris une formule compatible avec matplotlib mathtext (simple et sans commande exotique comme \\text ou \\mathrm complexe).

Réponds UNIQUEMENT par un objet JSON valide sans aucun texte autour :
{{
  "matiere": "Ex: Piège de Maths : ou Défi BEPC 3e : ou Physique-Chimie :",
  "titre": "Consigne très courte (max 32 caractères, sans LaTeX)",
  "formule": "$...$",
  "niveau": "Ex: Tle C & D ou 3ème ou 1re D",
  "caption": "Légende Facebook aérée avec retours à la ligne (\\n) : titre en majuscules, saut de ligne, énoncé, saut de ligne, chaque choix sur sa propre ligne (A) ...\\nB) ...\\nC) ...), saut de ligne, appel à commentaire, saut de ligne, hashtags #EcoleEnLigneCI #CoteDIvoire #Revision. SANS aucun symbole $ ni code LaTeX brut."
}}"""

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }
    models = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ]
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        try:
            print(f"Essai du modèle {model}...")
            res = requests.post(url, json=payload, timeout=45)
            if not res.ok:
                print(f"Modèle {model} indisponible ({res.status_code}), passage au suivant...")
                continue
            raw = res.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            raw = re.sub(r"^```json\s*|\s*```$", "", raw, flags=re.IGNORECASE).strip()
            data = json.loads(raw)
            if all(k in data and data[k] for k in ("matiere", "titre", "formule", "niveau", "caption")):
                data["caption"] = clean_latex_for_fb(data["caption"])
                print(f"Réponse réussie avec {model}.")
                return data
        except Exception as e:
            print(f"Erreur Gemini ({model}) :", e)
    return None


def render_formula_png(formula: str, max_width: int = 920, max_height: int = 200) -> Image.Image:
    expr = formula.strip()
    if not (expr.startswith("$") and expr.endswith("$")):
        expr = f"${expr}$"

    fig = plt.figure(figsize=(10, 2.4), dpi=240)
    fig.patch.set_alpha(0.0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.text(0.5, 0.5, expr, fontsize=48, color="white", ha="center", va="center")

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

    sub_bbox = draw.textbbox((0, 0), matiere, font=font_sub)
    sub_w = sub_bbox[2] - sub_bbox[0]
    sub_y = inner_top + 60
    draw.text((cx, sub_y), matiere, fill="#d9530f", font=font_sub, anchor="mm")
    draw.rectangle([cx - sub_w // 2, sub_y + 28, cx + sub_w // 2, sub_y + 32], fill="#d9530f")

    draw.text((cx, inner_top + 135), titre, fill="#ffffff", font=font_title, anchor="mm")

    formula_img = render_formula_png(formule)
    fx = cx - formula_img.width // 2
    fy = inner_top + 258 - formula_img.height // 2
    img.paste(formula_img, (fx, fy), formula_img)

    pill_y = inner_top + inner_h - 62
    half_w = max(88, len(niveau) * 11 + 24)
    draw.rounded_rectangle([cx - half_w, pill_y - 30, cx + half_w, pill_y + 30], radius=24, fill="#007a2e", outline="#ffffff", width=3)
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
    # Mode manuel : si l'utilisateur remplit une formule dans GitHub Actions
    manual_formule = os.environ.get("SCI_FORMULE", "").strip()
    if manual_formule:
        post = {
            "matiere": os.environ.get("SCI_MATIERE", "Piège de Maths :").strip() or "Piège de Maths :",
            "titre": os.environ.get("SCI_TITRE", "Résous :").strip() or "Résous :",
            "formule": manual_formule,
            "niveau": os.environ.get("SCI_NIVEAU", "Tle C & D").strip() or "Tle C & D",
            "caption": os.environ.get("SCI_CAPTION", "").strip() or (
                f"{os.environ.get('SCI_MATIERE', 'QUIZ SCIENTIFIQUE')}\n\n"
                "Observe bien l'expression affichée sur le tableau !\n"
                "Donne ta réponse et ton raisonnement en commentaire.\n\n"
                "#EcoleEnLigneCI #Maths #CoteDIvoire #Revision"
            ),
        }
    else:
       # Mode automatique intelligent : analyse des posts + commentaires récents
        print("Étape 1 : Lecture des derniers posts et commentaires Facebook...")
        history = fetch_recent_posts_and_comments(limit=12)
        print(f"Étape 1 OK : {len(history)} caractères récupérés.")
        if history:
            print("Aperçu récupéré :\n", history[:400], "\n---")
        else:
            print("Attention : aucun post/commentaire récupéré.")

        print("Étape 2 : Envoi à Gemini pour analyse et création du sujet...")
        post = generate_post_with_gemini(history)
        if post:
            print("Étape 2 OK : Sujet généré par Gemini.")
        else:
            print("Étape 2 ÉCHEC : Bascule sur un sujet de secours (FALLBACK_TOPICS).")
            post = random.choice(FALLBACK_TOPICS)

        print("Étape 3 : Sujet retenu ->", post["matiere"], "|", post["titre"], "|", post["formule"])
    try:
        image_path = generate_sci_image(post["matiere"], post["titre"], post["formule"], post["niveau"])
    except Exception as e:
        print("Formule non supportée par mathtext, bascule sur un sujet de secours :", e)
        post = random.choice(FALLBACK_TOPICS)
        image_path = generate_sci_image(post["matiere"], post["titre"], post["formule"], post["niveau"])

    result = publish_to_facebook(image_path, post["caption"])
    print("Publication scientifique réussie :", result)


if __name__ == "__main__":
    main()
