"""Pack generated images and their captions into a LoRA training zip.

For every job in the catalog whose image exists, the zip gets `<id>.jpg` plus
`<id>.txt` with the job's `caption` (the format fal's FLUX 3 Klein trainer reads).
Use --exclude for images you rejected in review. --sheet writes a contact sheet
(all images on one page, labelled) for a quick visual review; it needs Pillow.

Jobs may set `facing: left|right` (where the vehicle's front points). The caption
then gets ", facing left/right". With --flip, every such image is also added as a
mirrored copy `<id>-flip.jpg` with the opposite direction in its caption (needs Pillow).

    python tools/make_lora_dataset.py prompts/lora_dataset.yaml out/lora_dataset \
        --zip out/lora_dataset.zip --sheet out/lora_sheet.jpg --exclude rear-doors-open
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from upfitter_viz.batch import load_catalog  # noqa: E402

EXTS = ("jpg", "png")


def find_image(folder: Path, job_id: str) -> Path | None:
    for ext in EXTS:
        p = folder / f"{job_id}.{ext}"
        if p.exists():
            return p
    return None


OPPOSITE = {"left": "right", "right": "left"}


def _caption(caption: str, facing: str | None) -> str:
    return f"{caption}, facing {facing}" if facing else caption


def build_zip(catalog: str, folder: str, out_zip: str, exclude: set[str],
              flip: bool = False) -> list[tuple[str, Path, str]]:
    folder_p = Path(folder)
    picked, missing = [], []
    for job in load_catalog(catalog):
        if job["id"] in exclude:
            continue
        caption = (job.get("caption") or "").strip()
        if not caption:
            raise SystemExit(f"job {job['id']} has no caption")
        img = find_image(folder_p, job["id"])
        if img is None:
            missing.append(job["id"])
            continue
        facing = job.get("facing")
        if facing not in (None, "left", "right"):
            raise SystemExit(f"job {job['id']}: facing must be left, right or empty")
        picked.append((job["id"], img, _caption(caption, facing)))
        if flip and facing:
            picked.append((f"{job['id']}-flip", img, _caption(caption, OPPOSITE[facing])))
    unknown = exclude - {j["id"] for j in load_catalog(catalog)}
    if unknown:
        raise SystemExit(f"--exclude ids not in catalog: {sorted(unknown)}")
    Path(out_zip).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for job_id, img, caption in picked:
            if job_id.endswith("-flip"):
                zf.writestr(f"{job_id}{img.suffix}", _mirrored_bytes(img))
            else:
                zf.write(img, arcname=img.name)  # flat: no folders, no local paths
            zf.writestr(f"{job_id}.txt", caption + "\n")
    print(f"{len(picked)} images + captions -> {out_zip}")
    if missing:
        print(f"missing (not generated or failed): {', '.join(missing)}")
    if len(picked) < 20:
        print("warning: fewer than 20 images; BFL's FLUX.2 [klein] training example recommends 20-40")
    return picked


def _mirrored_bytes(img: Path) -> bytes:
    import io

    from PIL import Image, ImageOps  # optional dependency

    buf = io.BytesIO()
    with Image.open(img) as im:
        fmt = "PNG" if img.suffix.lower() == ".png" else "JPEG"  # keep the format the file name says
        mirrored = ImageOps.mirror(im if fmt == "PNG" else im.convert("RGB"))
        mirrored.save(buf, format=fmt, **({"quality": 95} if fmt == "JPEG" else {}))
    return buf.getvalue()


def contact_sheet(items: list[tuple[str, Path, str]], out: str, cols: int = 5, thumb: int = 300) -> None:
    from PIL import Image, ImageDraw  # optional dependency

    rows = (len(items) + cols - 1) // cols
    label_h = 22
    sheet = Image.new("RGB", (cols * thumb, rows * (thumb * 3 // 4 + label_h)), "white")
    draw = ImageDraw.Draw(sheet)
    for i, (job_id, img, _) in enumerate(items):
        im = Image.open(img).convert("RGB")
        if job_id.endswith("-flip"):
            from PIL import ImageOps
            im = ImageOps.mirror(im)
        im.thumbnail((thumb, thumb * 3 // 4))
        x, y = (i % cols) * thumb, (i // cols) * (thumb * 3 // 4 + label_h)
        sheet.paste(im, (x, y + label_h))
        draw.text((x + 4, y + 4), f"{i + 1}. {job_id}", fill="black")
    sheet.save(out, quality=85)
    print(f"contact sheet -> {out}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("catalog")
    ap.add_argument("folder", help="folder with the generated images")
    ap.add_argument("--zip", default="out/lora_dataset.zip")
    ap.add_argument("--sheet", help="also write a contact sheet image (needs Pillow)")
    ap.add_argument("--exclude", nargs="*", default=[], help="job ids to leave out")
    ap.add_argument("--flip", action="store_true", help="add mirrored copies of left/right-facing images")
    args = ap.parse_args(argv)
    items = build_zip(args.catalog, args.folder, args.zip, set(args.exclude), flip=args.flip)
    if args.sheet:
        contact_sheet(items, args.sheet)


if __name__ == "__main__":
    main()
