import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from make_lora_dataset import build_zip  # noqa: E402


def test_zip_pairs_images_with_captions_and_respects_exclude(tmp_path):
    cat = tmp_path / "c.yaml"
    cat.write_text(
        "jobs:\n"
        "  - {id: a, prompt: p, caption: 'upfvan, front view'}\n"
        "  - {id: b, prompt: p, caption: 'upfvan, side view'}\n"
        "  - {id: c, prompt: p, caption: 'upfvan, rear view'}\n"
    )
    imgs = tmp_path / "imgs"
    imgs.mkdir()
    (imgs / "a.jpg").write_bytes(b"A")
    (imgs / "b.jpg").write_bytes(b"B")  # c was never generated
    out = tmp_path / "ds.zip"

    picked = build_zip(str(cat), str(imgs), str(out), exclude={"b"})

    assert [p[0] for p in picked] == ["a"]
    with zipfile.ZipFile(out) as zf:
        assert sorted(zf.namelist()) == ["a.jpg", "a.txt"]
        assert zf.read("a.txt").decode().strip() == "upfvan, front view"


def test_facing_captions_and_flip_augmentation(tmp_path):
    from PIL import Image

    cat = tmp_path / "c.yaml"
    cat.write_text(
        "jobs:\n"
        "  - {id: side, prompt: p, caption: 'upfvan, side view', facing: left}\n"
        "  - {id: rear, prompt: p, caption: 'upfvan, straight rear view'}\n"
    )
    imgs = tmp_path / "imgs"
    imgs.mkdir()
    im = Image.new("RGB", (40, 20), "white")
    im.paste((255, 0, 0), (0, 0, 20, 20))  # left half red
    im.save(imgs / "side.jpg", quality=95)
    Image.new("RGB", (4, 2), "white").save(imgs / "rear.jpg")
    out = tmp_path / "ds.zip"

    picked = build_zip(str(cat), str(imgs), str(out), exclude=set(), flip=True)

    assert [p[0] for p in picked] == ["side", "side-flip", "rear"]
    with zipfile.ZipFile(out) as zf:
        assert zf.read("side.txt").decode().strip() == "upfvan, side view, facing left"
        assert zf.read("side-flip.txt").decode().strip() == "upfvan, side view, facing right"
        assert zf.read("rear.txt").decode().strip() == "upfvan, straight rear view"
        import io
        flipped = Image.open(io.BytesIO(zf.read("side-flip.jpg"))).convert("RGB")
        r, g, b = flipped.getpixel((35, 10))  # red half is now on the right
        assert r > 200 and g < 80
        assert flipped.getpixel((5, 10))[1] > 200  # left half is white


def test_no_flip_keeps_v1_behaviour(tmp_path):
    cat = tmp_path / "c.yaml"
    cat.write_text("jobs:\n  - {id: a, prompt: p, caption: 'upfvan, front view', facing: left}\n")
    imgs = tmp_path / "imgs"
    imgs.mkdir()
    (imgs / "a.jpg").write_bytes(b"A")
    picked = build_zip(str(cat), str(imgs), str(tmp_path / "ds.zip"), exclude=set())
    assert [p[0] for p in picked] == ["a"]


def test_flipped_png_stays_png(tmp_path):
    import io

    from PIL import Image

    cat = tmp_path / "c.yaml"
    cat.write_text("jobs:\n  - {id: side, prompt: p, caption: 'upfvan, side view', facing: left}\n")
    imgs = tmp_path / "imgs"
    imgs.mkdir()
    Image.new("RGB", (8, 4), "white").save(imgs / "side.png")
    out = tmp_path / "ds.zip"

    build_zip(str(cat), str(imgs), str(out), exclude=set(), flip=True)

    with zipfile.ZipFile(out) as zf:
        data = zf.read("side-flip.png")
    assert data[:8] == b"\x89PNG\r\n\x1a\n"  # PNG bytes under a .png name, not JPEG
    assert Image.open(io.BytesIO(data)).format == "PNG"
