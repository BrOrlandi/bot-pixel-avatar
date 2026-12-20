from pathlib import Path

import pytest
from PIL import Image

from bot_pixel_avatar import pixel, style_reference_paths


def test_bundled_style_references_exist():
    refs = style_reference_paths()
    assert len(refs) == 3
    assert all(p.is_file() and p.suffix == ".png" for p in refs)


def test_catalog_match_by_key_or_name():
    cat = {"financas": {"nome": "Finanças", "assunto": "coin"}, "dev": {"name": "Developer Bot"}}
    assert pixel.find_catalog_entry(cat, "finanças")["assunto"] == "coin"
    assert pixel.find_catalog_entry(cat, "developer bot") is cat["dev"]
    assert pixel.find_catalog_entry(cat, "dev") is cat["dev"]
    assert pixel.find_catalog_entry(cat, "nobody") is None


def test_magenta_background_removed_and_fills_square():
    img = Image.new("RGB", (100, 100), (255, 0, 255))
    for x in range(40, 60):
        for y in range(30, 70):
            img.putpixel((x, y), (20, 120, 40))
    out = pixel.postprocess_sprite(img)
    assert out.size == (pixel.SIDE, pixel.SIDE)
    assert out.getpixel((0, 0))[3] == 0
    assert out.getpixel((pixel.SIDE // 2, pixel.SIDE // 2))[:3] == (20, 120, 40)
    bbox = out.getbbox()
    assert bbox[3] - bbox[1] > pixel.SIDE * 0.9


def test_white_background_keeps_inner_white():
    img = Image.new("RGB", (60, 60), (255, 255, 255))
    for x in range(10, 50):
        for y in range(10, 50):
            border = x in (10, 49) or y in (10, 49)
            img.putpixel((x, y), (0, 0, 0) if border else (255, 255, 255))
    out = pixel.remove_background(img)
    assert out.getpixel((0, 0))[3] == 0
    assert out.getpixel((30, 30))[3] == 255


def test_empty_after_background_removal_raises():
    img = Image.new("RGB", (32, 32), (255, 0, 255))
    with pytest.raises(ValueError, match="empty"):
        pixel.postprocess_sprite(img)


def test_prompt_mentions_references_only_when_present():
    assert pixel.REFERENCES_HINT in pixel.build_prompt("a cat", 3, True)
    assert pixel.REFERENCES_HINT not in pixel.build_prompt("a cat", 3, False)


def test_modes_and_build_subject():
    assert pixel.split_mode("robot, holding keys") == ("robot", "holding keys")
    assert pixel.split_mode("ícone") == ("icon", "")
    assert pixel.split_mode("robô: segurando café") == ("robot", "segurando café")
    assert pixel.split_mode("a red car") == (None, "a red car")
    assert "no robot" in pixel.subject_for_role("Finance Bot", "bills", "icon")
    assert "robot character" in pixel.subject_for_role("Finance Bot", "bills", "robot")

    subj = pixel.build_subject(name="Dev Bot", description="writes code", mode="robot", details="holding a wrench")
    assert "robot character" in subj
    assert "Extra direction from the user: holding a wrench" in subj
