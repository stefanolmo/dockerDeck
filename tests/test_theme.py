import re

import pytest

from dockerdeck import theme
from dockerdeck.theme import PRESETS, build_stylesheet, contrast, make_palette, mix, normalize_hex

ACCENTS = [h for _n, h in PRESETS] + ["#000000", "#ffffff", "#808080", "#ff00ff", "#123456", "#ffff00"]


@pytest.mark.parametrize("mode", ["dark", "light"])
@pytest.mark.parametrize("accent", ACCENTS)
def test_contrast_rules(mode, accent):
    p = make_palette(mode, accent)
    assert contrast(p.text, p.card) >= 7
    assert contrast(p.text, p.bg) >= 7
    assert contrast(p.muted, p.card) >= 4.5
    assert contrast(p.muted, p.bg) >= 4.5
    assert contrast(p.onacc, p.acc) >= 4.5, "text on the accent fill"
    assert contrast(p.acct, p.card) >= 4.5, "accent used as text"
    assert contrast(p.text, p.accdim) >= 4.5, "text on selected rows"
    for name in ("ok", "run", "warn", "danger", "purple"):
        assert contrast(getattr(p, name), p.card) >= 4.5, name


def test_palettes_differ_by_mode():
    d, l = make_palette("dark"), make_palette("light")
    assert d.dark and not l.dark
    assert d.bg != l.bg and d.text != l.text
    assert d.acc == l.acc


def test_normalize_hex():
    assert normalize_hex("#ABC") == "#aabbcc"
    assert normalize_hex("  #2DD4BF ") == "#2dd4bf"
    assert normalize_hex("nonsense") == theme.DEFAULT_ACCENT
    assert normalize_hex("#12345g", "#111111") == "#111111"


def test_mix():
    assert mix("#000000", "#ffffff", 0.5) == "#808080"
    assert mix("#102030", "#102030", 0.7) == "#102030"


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_stylesheet_is_resolved(app, mode):
    css = build_stylesheet(make_palette(mode, "#fb923c"))
    assert "{p." not in css and "{im[" not in css
    assert not re.search(r"\{\{|\}\}", css)
    assert make_palette(mode, "#fb923c").acc in css
    for path in re.findall(r"url\('([^']+)'\)", css):
        import os
        assert os.path.exists(path), path


def test_tokens_cover_all_colours():
    toks = dict(make_palette("dark").tokens())
    assert {"BG", "CARD", "ACC", "ONACC", "ACCT", "ACCDIM", "DANGER"} <= set(toks)
    assert all(re.fullmatch(r"#[0-9a-f]{6}", v) for v in toks.values())


def test_all_icons_draw(app):
    for name in theme.ICON_NAMES:
        ic = theme.make_icon(name, "#ffffff", on="#00ff00")
        assert not ic.pixmap(24, 24).isNull(), name


def test_images_have_retina_variants(app):
    from PySide6.QtGui import QImage
    css = build_stylesheet(make_palette("dark"))
    import os
    for path in re.findall(r"url\('([^']+)'\)", css):
        two = path[:-4] + "@2x.png"
        assert os.path.exists(two), two
        a, b = QImage(path), QImage(two)
        assert (b.width(), b.height()) == (a.width() * 2, a.height() * 2)
