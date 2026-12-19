"""Illustrations vectorielles des produits sans photo.

Chaque catégorie a un dessin simple (SVG) colorié avec la couleur du produit : le catalogue reste lisible
même quand le fournisseur n'a pas fourni d'image. Le dessin est généré côté serveur, sans fichier ni appel réseau.
"""

import unicodedata

DEFAULT_HEX = "#D9C7A7"


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or DEFAULT_HEX).lstrip("#")
    if len(h) != 6:
        h = DEFAULT_HEX.lstrip("#")
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return _rgb(DEFAULT_HEX)


def _mix(hex_color: str, other: tuple[int, int, int], t: float) -> str:
    r, g, b = _rgb(hex_color)
    return "#{:02x}{:02x}{:02x}".format(*(round(c + (o - c) * t) for c, o in zip((r, g, b), other, strict=True)))


def _light(c: str, t: float) -> str:
    return _mix(c, (255, 255, 255), t)


def _dark(c: str, t: float) -> str:
    return _mix(c, (30, 24, 20), t)


def _key(category: str) -> str:
    s = unicodedata.normalize("NFKD", (category or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    for word, key in (
        ("canape", "sofa"),
        ("fauteuil", "armchair"),
        ("basse", "coffee"),
        ("table", "table"),
        ("chaise", "chair"),
        ("rangement", "storage"),
        ("luminaire", "lamp"),
        ("tapis", "rug"),
        ("textile", "textile"),
        ("lit", "bed"),
        ("peinture", "paint"),
        ("decoration", "decor"),
    ):
        if word in s:
            return key
    return "decor"


WOOD = "#8a6142"


def _sofa(c, d, lt):
    return (
        f'<rect x="70" y="120" width="260" height="70" rx="18" fill="{c}"/>'
        f'<rect x="58" y="145" width="44" height="80" rx="16" fill="{d}"/>'
        f'<rect x="298" y="145" width="44" height="80" rx="16" fill="{d}"/>'
        f'<rect x="96" y="170" width="104" height="46" rx="10" fill="{lt}"/>'
        f'<rect x="200" y="170" width="104" height="46" rx="10" fill="{lt}"/>'
        f'<rect x="80" y="224" width="10" height="14" fill="{WOOD}"/><rect x="310" y="224" width="10" height="14" fill="{WOOD}"/>'
    )


def _armchair(c, d, lt):
    return (
        f'<rect x="135" y="95" width="130" height="100" rx="26" fill="{c}"/>'
        f'<rect x="118" y="150" width="34" height="78" rx="14" fill="{d}"/>'
        f'<rect x="248" y="150" width="34" height="78" rx="14" fill="{d}"/>'
        f'<rect x="150" y="178" width="100" height="44" rx="10" fill="{lt}"/>'
        f'<path d="M140 228 l-8 14 M260 228 l8 14" stroke="{WOOD}" stroke-width="7" stroke-linecap="round"/>'
    )


def _coffee(c, d, lt):
    return (
        f'<ellipse cx="200" cy="180" rx="120" ry="26" fill="{c}"/>'
        f'<ellipse cx="200" cy="174" rx="120" ry="26" fill="{lt}"/>'
        f'<path d="M110 190 l-10 48 M290 190 l10 48 M160 200 l-4 40 M240 200 l4 40" stroke="{d}" stroke-width="8" stroke-linecap="round"/>'
        f'<rect x="170" y="150" width="34" height="20" rx="4" fill="{_dark(c, 0.55)}"/>'
        f'<circle cx="232" cy="162" r="9" fill="#fff" opacity=".8"/>'
    )


def _table(c, d, lt):
    return (
        f'<rect x="80" y="120" width="240" height="18" rx="5" fill="{c}"/>'
        f'<rect x="80" y="134" width="240" height="8" fill="{d}"/>'
        f'<path d="M100 142 v96 M300 142 v96 M130 142 v80 M270 142 v80" stroke="{d}" stroke-width="10" stroke-linecap="round"/>'
        f'<path d="M180 120 v-26 h12 v26 z" fill="{lt}"/><circle cx="186" cy="88" r="10" fill="#9caf88"/>'
    )


def _chair(c, d, lt):
    return (
        f'<rect x="150" y="70" width="100" height="90" rx="14" fill="{c}"/>'
        f'<rect x="140" y="160" width="120" height="22" rx="8" fill="{lt}"/>'
        f'<path d="M150 182 l-10 58 M250 182 l10 58 M170 182 l-4 46 M230 182 l4 46" stroke="{d}" stroke-width="8" stroke-linecap="round"/>'
    )


def _storage(c, d, lt):
    shelves = "".join(
        f'<rect x="{x}" y="{y}" width="64" height="44" rx="4" fill="{lt}"/><circle cx="{x + 32}" cy="{y + 22}" r="4" fill="{d}"/>'
        for x in (122, 196, 270)
        for y in (88, 142, 196)
    )
    return f'<rect x="110" y="76" width="236" height="172" rx="8" fill="{c}"/>{shelves}'


def _lamp(c, d, lt):
    return (
        f'<path d="M150 70 h100 l26 74 h-152 z" fill="{c}"/>'
        f'<path d="M150 70 h100 l6 16 h-112 z" fill="{lt}" opacity=".7"/>'
        f'<rect x="196" y="144" width="8" height="84" fill="{d}"/>'
        f'<ellipse cx="200" cy="236" rx="46" ry="10" fill="{d}"/>'
        f'<ellipse cx="200" cy="150" rx="70" ry="10" fill="#fff3c4" opacity=".55"/>'
    )


def _rug(c, d, lt):
    fringe = "".join(f'<path d="M{x} 222 v12 M{x} 108 v-12" stroke="{d}" stroke-width="3"/>' for x in range(96, 312, 12))
    return (
        f'<rect x="90" y="108" width="220" height="114" rx="6" fill="{c}"/>'
        f'<rect x="108" y="124" width="184" height="82" rx="4" fill="none" stroke="{lt}" stroke-width="6"/>'
        f'<path d="M200 136 l34 29 l-34 29 l-34 -29 z" fill="{d}"/>{fringe}'
    )


def _textile(c, d, lt):
    return (
        f'<path d="M120 110 q80 -30 160 0 q14 54 0 108 q-80 30 -160 0 q-14 -54 0 -108 z" fill="{c}"/>'
        f'<path d="M140 130 q60 -18 120 0 M138 164 q62 -18 124 0 M140 198 q60 -18 120 0" stroke="{lt}" stroke-width="5" fill="none"/>'
        f'<circle cx="120" cy="110" r="7" fill="{d}"/><circle cx="280" cy="110" r="7" fill="{d}"/>'
        f'<circle cx="120" cy="218" r="7" fill="{d}"/><circle cx="280" cy="218" r="7" fill="{d}"/>'
    )


def _bed(c, d, lt):
    return (
        f'<rect x="70" y="86" width="40" height="150" rx="8" fill="{WOOD}"/>'
        f'<rect x="104" y="150" width="230" height="58" rx="10" fill="{lt}"/>'
        f'<rect x="170" y="146" width="164" height="64" rx="12" fill="{c}"/>'
        f'<rect x="114" y="130" width="60" height="28" rx="12" fill="#fff"/>'
        f'<rect x="104" y="206" width="236" height="14" fill="{d}"/>'
        f'<path d="M112 220 v18 M330 220 v18" stroke="{WOOD}" stroke-width="8" stroke-linecap="round"/>'
    )


def _paint(c, d, lt):
    return (
        f'<path d="M135 110 h130 v112 q0 16 -16 16 h-98 q-16 0 -16 -16 z" fill="#d7d9dc"/>'
        f'<rect x="135" y="140" width="130" height="58" fill="{c}"/>'
        f'<ellipse cx="200" cy="110" rx="65" ry="14" fill="#c4c7cb"/>'
        f'<ellipse cx="200" cy="110" rx="54" ry="10" fill="{c}"/>'
        f'<path d="M135 112 q65 -70 130 0" stroke="#8d9196" stroke-width="5" fill="none"/>'
        f'<path d="M188 110 q6 20 0 34" stroke="{d}" stroke-width="8" stroke-linecap="round" fill="none"/>'
    )


def _decor(c, d, lt):
    return (
        f'<path d="M160 236 q-30 -60 10 -110 q10 -14 0 -30 h60 q-10 16 0 30 q40 50 10 110 z" fill="{c}"/>'
        f'<path d="M170 96 h60" stroke="{d}" stroke-width="8" stroke-linecap="round"/>'
        f'<path d="M168 150 q32 18 64 0" stroke="{lt}" stroke-width="6" fill="none"/>'
        f'<path d="M200 92 q-30 -40 -50 -46 M200 92 q20 -50 46 -56 M200 92 q4 -40 0 -66" stroke="#7d8f68" stroke-width="5" fill="none" stroke-linecap="round"/>'
    )


DRAWINGS = {
    "sofa": _sofa,
    "armchair": _armchair,
    "coffee": _coffee,
    "table": _table,
    "chair": _chair,
    "storage": _storage,
    "lamp": _lamp,
    "rug": _rug,
    "textile": _textile,
    "bed": _bed,
    "paint": _paint,
    "decor": _decor,
}


def product_svg(category: str, color_hex: str, label: str = "") -> str:
    """SVG autonome (400×300) qui représente un produit de la catégorie donnée, dans sa couleur."""
    c = color_hex if color_hex and color_hex.startswith("#") else DEFAULT_HEX
    wall, floor = _light(c, 0.82), _light(c, 0.65)
    body = DRAWINGS[_key(category)](c, _dark(c, 0.3), _light(c, 0.35))
    title = label.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" role="img" aria-label="{title}" preserveAspectRatio="xMidYMid slice">'
        f'<rect width="400" height="300" fill="{wall}"/><rect y="226" width="400" height="74" fill="{floor}"/>'
        f'<ellipse cx="200" cy="242" rx="150" ry="12" fill="#000" opacity=".07"/>{body}</svg>'
    )
