import json

from PIL import Image, ImageSequence

from bot_pixel_avatar import cli


def test_existing_sprite(tmp_path, capsys):
    source = tmp_path / "robot.png"
    sprite = Image.new("RGBA", (64, 64))
    sprite.paste("black", (5, 5, 59, 59))
    for left in (12, 36):
        sprite.paste("cyan", (left, 18, left + 8, 32))
    sprite.save(source)
    original = source.read_bytes()
    assert cli.main(["animate", str(source), "--eyes", "10,16,14,18:34,16,14,18", "--json"]) == 0
    with Image.open(json.loads(capsys.readouterr().out)["output"]) as gif:
        assert gif.info["loop"] == 0
        frames = [frame.convert("RGBA") for frame in ImageSequence.Iterator(gif)]
        assert len(frames) == 8
        assert all(frame.getpixel((0, 0))[3] == 0 for frame in frames)
        assert frames[0].getpixel((15, 19)) != frames[2].getpixel((15, 19))
        assert frames[0].getpixel((12, 23)) != frames[6].getpixel((12, 23))
    assert cli.main(["animate", str(source), "--eyes", "0,0,99,99"]) == 1
    assert cli.main(["animate", str(source), "-o", str(source)]) == 1
    assert source.read_bytes() == original


def test_generate_gif(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Image.new("RGBA", (48, 48), "red").save("fixed.png")
    catalog = tmp_path / "bots.json"
    catalog.write_text(json.dumps({"demo": {"image": "fixed.png"}}))
    args = ["generate", "--name", "demo", "--catalog", str(catalog)]
    for extra in (["--gif"], ["-o", "demo-icon.gif"]):
        assert cli.main(args + extra) == 0
        with Image.open("demo-icon.gif") as gif:
            assert gif.is_animated and gif.size == (48, 48)
    assert cli.main(args) == 0
    assert Image.open("demo-icon.png").format == "PNG"
