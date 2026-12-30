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
TEMPLATE_FILE = ROOT / "template_elci.png"
OUTPUT_IMAGE = ROOT / "post_sci.png"

FB_PAGE_ID = os.environ["FB_PAGE_ID"]
FB_PAGE_TOKEN = os.environ["FB_PAGE_TOKEN"]
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

# Progression autorisée : Gemini n'a PAS le droit de sortir de ces chapitres
# (Tu peux en ajouter ici dès que la classe aborde un nouveau chapitre)
PROGRESSION_AUTORISEE = {
    "Mathématiques": (
        "Limites et continuité, Dérivations, Étude de fonctions, "
        "Fonction logarithme népérien (ln), Primitives. "
        "INTERDICTION d'aborder des chapitres non encore vus comme les nombres complexes, "
        "les équations différentielles, les intégrales ou les probabilités."
    ),
    "Physique-Chimie": (
        "S'appuyer STRICTEMENT sur les chapitres déjà publiés dans l'historique récent de la page "
        "(ne jamais anticiper un chapitre absent des publications/vidéos récentes)."
    ),
    "SVT (Sciences de la Vie et de la Terre)": (
        "S'appuyer STRICTEMENT sur les chapitres déjà publiés dans l'historique récent de la page "
        "(ne jamais anticiper un chapitre absent des publications/vidéos récentes)."
    ),
    "Philosophie": (
        "S'appuyer STRICTEMENT sur les notions, auteurs et thèmes déjà publiés dans l'historique récent de la page."
    ),
    "Histoire-Géographie": (
        "S'appuyer STRICTEMENT sur les chapitres, dates et thèmes déjà publiés dans l'historique récent de la page."
    ),
}

# Rotation équilibrée selon l'heure GMT du créneau
SLOT_SUBJECTS = {
    6: ("Mathématiques", True),         # 06h45 GMT
    12: ("SVT (Sciences de la Vie et de la Terre)", False),  # 12h30 GMT
    17: ("Physique-Chimie", True),      # 17h45 GMT
    20: ("Philosophie ou Histoire-Géographie", False),       # 20h15 GMT
}

ALL_SUBJECTS = [
    ("Mathématiques", True),
    ("SVT (Sciences de la Vie et de la Terre)", False),
    ("Physique-Chimie", True),
    ("Philosophie", False),
    ("Histoire-Géographie", False),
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


def pick_subject() -> tuple[str, bool]:
    now = datetime.datetime.now(datetime.timezone.utc)
    if now.hour in SLOT_SUBJECTS:
        # En soirée (20h), alterne automatiquement entre Philosophie et Histoire-Géographie selon le jour
        if now.hour == 20:
            return ("Philosophie", False) if now.day % 2 == 0 else ("Histoire-Géographie", False)
        return SLOT_SUBJECTS[now.hour]
    # En test manuel, alterne selon le jour/heure
    return ALL_SUBJECTS[(now.day + now.hour) % len(ALL_SUBJECTS)]


def fetch_recent_posts_and_comments(limit: int = 50) -> str:
    """Récupère les 50 dernières publications (textes, vidéos, quiz) et commentaires."""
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
            bloc = f"Post {idx} : {msg[:380]}"
            if comms:
                bloc += "\nCommentaires élèves : " + " | ".join(comms[:12])
            blocs.append(bloc)
        return "\n\n".join(blocs)
    except Exception as e:
        print("Erreur lors de la lecture Facebook :", e)
        return ""


def clean_latex_for_fb(text: str) -> str:
    """Supprime tout code LaTeX résiduel et aère la légende Facebook."""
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
        r"\approx": "≈",
        r"\pm": "±",
        r"\Delta": "Δ",
        r"\alpha": "α",
        r"\beta": "β",
        r"\quad": " ",
        r"\,": " ",
        r"\;": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)

    text = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", text)
    text = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", text)
    text = re.sub(r"\\(?:text|mathrm|mathbf|textit)\{([^{}]+)\}", r"\1", text)
    text = re.sub(r"\\[a-zA-Z]+", "", text)
    text = text.replace("$", "").replace("{", "").replace("}", "")
    text = re.sub(r"\*{1,2}([^*\n]+)\*{1,2}", r"\1", text)

    # Force des retours à la ligne propres devant les vrais choix A), B), C) sans couper "(A, B ou C)"
    text = re.sub(r"(?<!ou)[ \t]+([ABC]\))[ \t]+", r"\n\1 ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+(#\w+)", r"\n\n\1", text, count=1)
    text = re.sub(r"[ \t]*(Donne ta réponse|Écris ta réponse|Dis-nous en commentaire)", r"\n\n\1", text)
    return text.strip()


def generate_post_with_gemini(history_text: str, subject: str, needs_formula: bool) -> dict | None:
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY absente.")
        return None

    progression_rule = PROGRESSION_AUTORISEE.get(
        subject,
        "S'appuyer STRICTEMENT sur les chapitres déjà publiés dans l'historique récent de la page.",
    )

    formula_rule = (
        '4. Pour le champ "formule", écris UNE expression mathématique ou physique SIMPLE entre $...$, '
        'compatible avec matplotlib mathtext (sans \\text, sans \\mathrm complexe, sans flèche double). '
        'Exemple : "$f(x) = \\frac{2x+1}{x-3}$" ou "$U = R \\times I$".'
        if needs_formula
        else '4. Comme la matière est littéraire ou SVT, laisse le champ "formule" STRICTEMENT VIDE : "". '
        'Le champ "texte_tableau" doit contenir UNIQUEMENT une QUESTION COURTE, une accroche ou une phrase à trou '
        '(ex: "Conférence de Bandung : en quelle année ?"). '
        "INTERDICTION ABSOLUE d'y écrire la réponse, la date correcte ou la solution du quiz."
    )

    prompt = f"""Tu es un professeur expérimenté d'École en ligne C.I. (programme secondaire ivoirien : 3e, 2nde, 1re, Terminale).
Ton style doit être naturel, humain, clair et engageant (comme un vrai enseignant qui s'adresse à ses élèves).

Matière OBLIGATOIRE pour cette publication : {subject}

PROGRESSION AUTORISÉE (RÈGLE ABSOLUE) :
{progression_rule}

Voici les 50 dernières publications (textes, vidéos, quiz) et les commentaires des élèves sur la page :
---
{history_text or "Aucun historique disponible."}
---

Consignes strictes :
1. Analyse en priorité les publications et commentaires récents liés à la matière "{subject}" pour identifier les chapitres déjà vus et les difficultés ou erreurs fréquentes des élèves.
2. RESTE STRICTEMENT dans les chapitres de la PROGRESSION AUTORISÉE / déjà publiés sur la page. N'introduis JAMAIS un chapitre futur qui n'a pas encore été abordé par les élèves.
3. Crée un NOUVEL exercice ou une NOUVELLE question (ne copie jamais un exercice déjà posé mot pour mot : change les valeurs, l'angle ou la formulation), ciblé sur une incompréhension repérée en commentaire ou sur une notion déjà vue.
{formula_rule}
5. Dans la légende ("caption"), INTERDICTION ABSOLUE d'utiliser des symboles LaTeX ($, \\, \\frac, {{, }}) ou des étoiles Markdown (**). Écris en français naturel.
6. Structure de "caption" aérée avec des retours à la ligne (\\n) :
  - Titre court en majuscules
  - Saut de ligne + question ou mini-défi clair
  - Saut de ligne + 3 choix sur des lignes séparées (A) ...\\nB) ...\\nC) ...) OU question ouverte courte
  - Saut de ligne + appel naturel à répondre en commentaire
  - Saut de ligne + hashtags (#EcoleEnLigneCI #CoteDIvoire #Revision + hashtag de la matière)

Réponds UNIQUEMENT par un objet JSON valide :
{{
  "matiere": "Ex: Piège de Maths : ou SVT : ou Physique-Chimie : ou Philosophie : ou Histoire-Géo :",
  "titre": "Consigne courte (max 34 caractères, sans LaTeX)",
  "formule": "Expression entre $...$ pour Maths/PC uniquement, sinon vide",
  "texte_tableau": "Question courte ou accroche sans la réponse pour SVT/Philo/Hist-Géo (max 65 caractères), sinon vide",
  "niveau": "Ex: 3ème ou 2nde ou 1re D ou Tle C & D ou Tle A & D",
  "caption": "Légende naturelle prête à publier, sans aucun symbole $ ni \\\\"
}}"""

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.75, "responseMimeType": "application/json"},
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
            if all(data.get(k) for k in ("matiere", "titre", "niveau", "caption")):
                data["formule"] = (data.get("formule") or "").strip()
                data["texte_tableau"] = clean_latex_for_fb(data.get("texte_tableau") or "")
                data["titre"] = clean_latex_for_fb(data["titre"])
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


def generate_sci_image(matiere: str, titre: str, formule: str, texte_tableau: str, niveau: str) -> Path:
    img = Image.open(TEMPLATE_FILE).convert("RGBA").resize((1280, 720))
    draw = ImageDraw.Draw(img)

    cx = 640
    inner_top = 135
    inner_h = 450

    font_sub = load_font(42, bold=True)
    font_title = load_font(38, bold=True)
    font_body = load_font(42, bold=True)
    font_badge = load_font(26, bold=True)

    # En-tête orange souligné
    sub_bbox = draw.textbbox((0, 0), matiere, font=font_sub)
    sub_w = sub_bbox[2] - sub_bbox[0]
    sub_y = inner_top + 60
    draw.text((cx, sub_y), matiere, fill="#d9530f", font=font_sub, anchor="mm")
    draw.rectangle([cx - sub_w // 2, sub_y + 28, cx + sub_w // 2, sub_y + 32], fill="#d9530f")

    # Consigne courte
    draw.text((cx, inner_top + 135), titre, fill="#ffffff", font=font_title, anchor="mm")

    # Zone centrale : soit formule rendue proprement (Maths/PC), soit texte naturel multi-lignes (SVT/Philo/Hist-Géo)
    if formule:
        formula_img = render_formula_png(formule)
        fx = cx - formula_img.width // 2
        fy = inner_top + 258 - formula_img.height // 2
        img.paste(formula_img, (fx, fy), formula_img)
    elif texte_tableau:
        lines = textwrap.wrap(texte_tableau, width=30)[:3]
        start_y = inner_top + 255 - ((len(lines) - 1) * 28)
        for i, line in enumerate(lines):
            draw.text((cx, start_y + i * 56), line, fill="#f3f4f6", font=font_body, anchor="mm")

    # Pastille verte du niveau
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
    manual_formule = os.environ.get("SCI_FORMULE", "").strip()
    if manual_formule:
        post = {
            "matiere": os.environ.get("SCI_MATIERE", "Piège de Maths :").strip() or "Piège de Maths :",
            "titre": os.environ.get("SCI_TITRE", "Résous :").strip() or "Résous :",
            "formule": manual_formule,
            "texte_tableau": "",
            "niveau": os.environ.get("SCI_NIVEAU", "Tle C & D").strip() or "Tle C & D",
            "caption": clean_latex_for_fb(
                os.environ.get("SCI_CAPTION", "").strip()
                or (
                    f"{os.environ.get('SCI_MATIERE', 'QUIZ SCIENTIFIQUE')}\n\n"
                    "Observe bien l'expression affichée sur le tableau !\n"
                    "Donne ta réponse et ton raisonnement en commentaire.\n\n"
                    "#EcoleEnLigneCI #Maths #CoteDIvoire #Revision"
                )
            ),
        }
    else:
        subject, needs_formula = pick_subject()
        print(f"Étape 1 : Matière du créneau -> {subject} (formule: {needs_formula})")
        history = fetch_recent_posts_and_comments(limit=50)
        print(f"Étape 1 OK : {len(history)} caractères récupérés sur les 50 derniers posts.")

        print("Étape 2 : Envoi à Gemini pour analyse de la progression et création d'un sujet ciblé...")
        post = generate_post_with_gemini(history, subject, needs_formula)
        if not post:
            print("Étape 2 ÉCHEC : Gemini indisponible — publication annulée pour éviter toute répétition.")
            return

        print("Étape 3 : Sujet retenu ->", post["matiere"], "|", post["titre"], "|", post["formule"] or post["texte_tableau"])

    try:
        image_path = generate_sci_image(
            post["matiere"],
            post["titre"],
            post.get("formule", ""),
            post.get("texte_tableau", ""),
            post["niveau"],
        )
    except Exception as e:
        print("Erreur de rendu de la formule :", e)
        print("Publication annulée pour éviter un affichage cassé.")
        return

    result = publish_to_facebook(image_path, post["caption"])
    print("Publication réussie :", result)


if __name__ == "__main__":
    main()
