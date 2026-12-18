import numpy as np

from smartdeco.ai.vision.colors import delta_e, dominant_colors, hex_to_lab, lab_to_rgb, rgb_to_hex, rgb_to_lab
from smartdeco.ai.vision.palette import build_palette, normalize_style
from smartdeco.ai.vision.recolor import recolor


def two_tone(h=120, w=160):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[: h // 2] = (200, 180, 150)  # mur beige
    img[h // 2 :] = (90, 60, 40)  # sol bois
    return img


def test_lab_roundtrip():
    rgb = np.array([[12, 200, 90], [250, 250, 250]], dtype=np.uint8)
    back = lab_to_rgb(rgb_to_lab(rgb))
    assert np.abs(back.astype(int) - rgb.astype(int)).max() <= 2


def test_dominant_colors_finds_both_tones():
    colors = dominant_colors(two_tone(), k=2)
    assert len(colors) == 2
    assert abs(sum(c["ratio"] for c in colors) - 1) < 1e-6
    hexes = {c["hex"] for c in colors}
    assert any(delta_e(hex_to_lab(h), hex_to_lab("#C8B496")) < 3 for h in hexes)


def test_recolor_changes_only_masked_zone():
    img = two_tone()
    mask = np.zeros(img.shape[:2], dtype=bool)
    mask[: img.shape[0] // 2] = True
    out = recolor(img, mask, "#4A6FA5")
    # Le mur prend la teinte bleue…
    wall = out[10, 10]
    assert wall[2] > wall[0]
    # …le sol, loin du bord du masque, est inchangé.
    assert np.array_equal(out[-5, -5], img[-5, -5])


def test_recolor_keeps_texture():
    rng = np.random.default_rng(0)
    img = np.clip(rng.normal(180, 20, (64, 64, 3)), 0, 255).astype(np.uint8)
    mask = np.ones((64, 64), dtype=bool)
    out = recolor(img, mask, "#9CAF88")
    L_in = rgb_to_lab(img)[..., 0].std()
    L_out = rgb_to_lab(out)[..., 0].std()
    assert L_out > 0.5 * L_in


def test_palette_respects_avoid_and_liked():
    pal = build_palette("chaleureux", [], liked=["#4A6FA5"], avoid=["#C46A4A"])
    assert len(pal) == 5
    assert pal[2]["hex"] == "#4A6FA5"
    for c in pal:
        assert delta_e(hex_to_lab(c["hex"]), hex_to_lab("#C46A4A")) >= 25


def test_style_aliases():
    assert normalize_style("Salon cosy") == "chaleureux"
    assert normalize_style("tons naturels") == "naturel"
    assert normalize_style("inconnu") == "contemporain"


def test_rgb_to_hex():
    assert rgb_to_hex((255, 0, 16)) == "#FF0010"


def test_palette_has_no_duplicates():
    pal = build_palette("chaleureux", [], liked=["#D9C7A7", "#9CAF88"], avoid=[])
    hexes = [c["hex"] for c in pal]
    assert len(set(hexes)) == len(hexes)
