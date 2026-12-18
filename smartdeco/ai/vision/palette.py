"""Construction de la palette selon le style choisi et les couleurs existantes de la pièce."""

from __future__ import annotations

from .colors import color_name, delta_e, hex_to_lab

# Palettes de référence par style : (mur, sol, accent 1, accent 2, textile)
STYLE_PALETTES: dict[str, list[str]] = {
    "chaleureux": ["#EFE4D2", "#A47148", "#C46A4A", "#C9A227", "#D9C7A7"],
    "naturel": ["#EDE6DA", "#C8A27A", "#9CAF88", "#8B7D6B", "#E3D9C6"],
    "scandinave": ["#F4F2EE", "#D8C3A5", "#9A9A9A", "#A9C6DE", "#E9E4DC"],
    "minimaliste": ["#F5F3EF", "#C9C9C7", "#3E4043", "#B8AFA3", "#EFE9DF"],
    "industriel": ["#C9C9C7", "#6B4A33", "#3E4043", "#9E4A35", "#8B7D6B"],
    "bohème": ["#F2E8D5", "#A47148", "#C8702E", "#7A7A45", "#D9A5A0"],
    "moderne": ["#EDEDEB", "#9A9A9A", "#1F2E4A", "#C9A227", "#B8AFA3"],
    "contemporain": ["#ECE8E1", "#B8AFA3", "#1F5E66", "#C46A4A", "#D9C7A7"],
    "classique": ["#F2E8D5", "#6B4A33", "#5E3A4E", "#C69A3E", "#E3D9C6"],
    "méditerranéen": ["#F5F0E6", "#C46A4A", "#1F5E66", "#3FA7A3", "#E3C35A"],
    "tunisien": ["#F6F1E7", "#C8A27A", "#1F5E66", "#4A6FA5", "#C46A4A"],
    "japandi": ["#EEE8DF", "#C8A27A", "#3E4043", "#9CAF88", "#E3D9C6"],
    "art déco": ["#EFE9DF", "#1E1E1E", "#2F4F3A", "#C69A3E", "#5E3A4E"],
}
ROLES = ["wall", "floor", "accent", "accent", "textile"]

ALIASES = {
    "cosy": "chaleureux",
    "cocooning": "chaleureux",
    "tons naturels": "naturel",
    "nordique": "scandinave",
    "boho": "bohème",
    "boheme": "bohème",
    "industrial": "industriel",
    "modern": "moderne",
    "classic": "classique",
    "mediterraneen": "méditerranéen",
    "méditerranée": "méditerranéen",
    "oriental": "tunisien",
    "zen": "japandi",
}

AVOID_THRESHOLD = 25.0  # ΔE en-dessous duquel une couleur est considérée comme « à éviter »


def normalize_style(style: str) -> str:
    s = (style or "").strip().lower()
    if s in STYLE_PALETTES:
        return s
    if s in ALIASES:
        return ALIASES[s]
    for key in STYLE_PALETTES:
        if key in s:
            return key
    for alias, key in ALIASES.items():
        if alias in s:
            return key
    return "contemporain"


def build_palette(style: str, existing: list[dict], liked: list[str], avoid: list[str]) -> list[dict]:
    """
    Palette de 5 couleurs :
    - base de référence du style ;
    - les couleurs aimées remplacent les accents ;
    - un neutre déjà présent dans la pièce peut être conservé pour le sol (continuité) ;
    - toute couleur trop proche d'une couleur à éviter est remplacée par la plus proche des neutres du style.
    """
    key = normalize_style(style)
    base = list(STYLE_PALETTES[key])
    avoid_lab = [hex_to_lab(a) for a in avoid]

    # Accents : couleurs aimées du client en priorité.
    for i, hx in enumerate(liked[:2]):
        base[2 + i] = hx.upper()

    # Sol : garder la teinte existante si elle est dominante, neutre et compatible.
    for c in existing[:3]:
        lab = c.get("lab") or hex_to_lab(c["hex"]).tolist()
        chroma = (lab[1] ** 2 + lab[2] ** 2) ** 0.5
        if c.get("ratio", 0) > 0.15 and chroma < 25 and 25 < lab[0] < 75:
            base[1] = c["hex"].upper()
            break

    # Pas deux fois la même couleur : un doublon est remplacé par une couleur de référence du style non utilisée.
    spare = [c for c in STYLE_PALETTES[key] if c not in base]
    for i in range(1, len(base)):
        if any(delta_e(hex_to_lab(base[i]), hex_to_lab(base[j])) < 6 for j in range(i)):
            if spare:
                base[i] = spare.pop(0)

    neutrals = ["#F5F3EF", "#EFE9DF", "#D9C7A7", "#C9C9C7", "#B8AFA3", "#8B7D6B"]
    palette = []
    for role, hx in zip(ROLES, base, strict=False):
        if any(delta_e(hex_to_lab(hx), a) < AVOID_THRESHOLD for a in avoid_lab):
            candidates = [n for n in neutrals if all(delta_e(hex_to_lab(n), a) >= AVOID_THRESHOLD for a in avoid_lab)]
            hx = candidates[0] if candidates else "#F5F3EF"
        palette.append({"hex": hx, "name": color_name(hx), "role": role})
    return palette
