"""Fabrique les images de l'application à partir du logo (pip install pillow).

Usage : python scripts/generer_icones.py logo.png
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

RACINE = Path(__file__).resolve().parent.parent
IMAGES = RACINE / "vocalyzer" / "ui" / "images"


def dorer(im: Image.Image) -> Image.Image:
    """Remplace les violets du logo par un dégradé d'or ; l'argent et le noir sont conservés."""
    a = np.asarray(im).astype(float)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hi, lo = a[..., :3].max(-1), a[..., :3].min(-1)
    sat = (hi - lo) / np.maximum(hi, 1)
    violet = (b > g) & (np.maximum(r, b) > g)
    force = np.clip((sat - 0.12) / 0.3, 0, 1)[..., None] * violet[..., None]
    # le violet profond est perçu sombre alors que son bleu est fort : on part de la luminance
    lum = np.clip((0.55 * r + 0.25 * g + 0.2 * b) / 215 + 0.12, 0, 1) * np.clip(hi / 110, 0, 1)
    rampe = np.array([[0, 10, 7, 2], [.25, 96, 62, 12], [.5, 184, 128, 32], [.75, 244, 200, 92], [1, 255, 246, 214]])
    or_ = np.stack([np.interp(lum, rampe[:, 0], rampe[:, k]) for k in (1, 2, 3)], -1)
    gris = np.repeat((0.4 * r + 0.4 * g + 0.2 * b)[..., None], 3, -1)
    base = np.where(violet[..., None], 0.35 * a[..., :3] + 0.65 * gris, a[..., :3])
    a[..., :3] = base * (1 - force) + or_ * force
    return Image.fromarray(a.clip(0, 255).astype("uint8"), "RGBA")


def tuile(motif: Image.Image, n: int, marge: float) -> Image.Image:
    """Motif centré sur un carré arrondi noir, comme une icône Windows 11."""
    k = 1024
    fond = Image.new("RGBA", (k, k))
    d = ImageDraw.Draw(fond)
    for y in range(k):
        t = y / k
        d.line((0, y, k, y), fill=(int(12 + 22 * t), int(11 + 15 * t), int(9 + 1 * t), 255))
    masque = Image.new("L", (k, k), 0)
    ImageDraw.Draw(masque).rounded_rectangle((8, 8, k - 9, k - 9), 210, fill=255)
    bord = Image.new("RGBA", (k, k))
    ImageDraw.Draw(bord).rounded_rectangle((16, 16, k - 17, k - 17), 202, outline=(217, 169, 58, 255), width=16)
    fond = Image.alpha_composite(fond, bord)
    m = motif.copy()
    c = int(k * (1 - 2 * marge))
    m.thumbnail((c, c), Image.LANCZOS)
    m = m if max(m.size) >= c else m.resize([int(v * c / max(motif.size)) for v in motif.size], Image.LANCZOS)
    pos = ((k - m.width) // 2, (k - m.height) // 2)
    a = Image.new("L", (k, k), 0)
    a.paste(m.getchannel("A"), pos)
    halo = Image.merge("RGBA", (*Image.new("RGB", (k, k), (220, 160, 40)).split(),
                                a.filter(ImageFilter.GaussianBlur(40)).point(lambda v: v // 2)))
    fond = Image.alpha_composite(fond, halo)
    fond.alpha_composite(m, pos)
    fond.putalpha(ImageChops.multiply(fond.getchannel("A"), masque))
    return fond.resize((n, n), Image.LANCZOS)


def main(src: str) -> None:
    logo = dorer(Image.open(src).convert("RGBA"))
    IMAGES.mkdir(parents=True, exist_ok=True)
    marque = logo.crop((0, 0, logo.width, 688))
    # la pointe du V descend jusqu'au texte : on efface seulement les lettres restantes
    marque = marque.crop(marque.getchannel("A").point(lambda v: 255 * (v > 24)).getbbox())
    m = marque.resize((round(marque.width * 300 / marque.height), 300), Image.LANCZOS)
    m.save(IMAGES / "logo.png")
    grand = [tuile(marque, n, 0.05) for n in (256, 128, 64, 48)]
    v = logo.crop((535, 105, 1130, 700))
    zone = Image.new("L", v.size, 0)      # isole le V et son onde
    ImageDraw.Draw(zone).polygon([(0, 105), (190, 105), (190, 0), (600, 0), (600, 122), (600, 150),
                                  (335, 595), (330, 595), (130, 300), (62, 180)], fill=255)
    v.putalpha(ImageChops.multiply(v.getchannel("A"), zone))
    petit = [tuile(v, n, 0.12) for n in (40, 32, 24, 20, 16)]
    tous = grand + petit
    tous[0].save(IMAGES / "icone.ico", append_images=tous[1:], sizes=[i.size for i in tous])
    tous[0].save(IMAGES / "icone.png")


if __name__ == "__main__":
    main(sys.argv[1])
