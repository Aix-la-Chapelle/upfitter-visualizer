"""Train a LoRA with fal's hosted trainers.

Two base models:
  flux2-klein-base-9b  (default) FLUX.2 [klein] Base 9B. The result can be uploaded
                       to the BFL dashboard (Customization > Finetunes) and served
                       through BFL's own API.
  flux3-klein-base     FLUX 3 Image Klein Base. Newer, but (Dec 2026) BFL's dashboard
                       does not accept LoRAs for it, so it can only be served on fal.

Uploads the dataset zip, starts training, follows the logs, then downloads the
LoRA weights and writes a small record (steps, estimated cost, duration, URLs).
Asks for confirmation before spending money unless --yes is given.

Needs:  pip install fal-client   and   FAL_KEY in the environment.

    python tools/train_lora.py out/lora_dataset.zip --out out/lora
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PRICE_PER_STEP = 0.0043  # USD, fal's listed price for both trainers; check fal.ai first
MIN_STEPS = 100


def _flux2_args(data_url, a):
    return {
        "image_data_url": data_url,
        # Used only for images without a caption file; this trainer fails without it.
        "default_caption": a["trigger"],
        "steps": a["steps"],
        "learning_rate": a["lr"],
        # "comfy" is the layout AI-Toolkit (BFL's recommended trainer) produces;
        # use "fal" if the BFL dashboard rejects the upload.
        "output_lora_format": a["lora_format"],
    }


def _flux3_args(data_url, a):
    return {
        "images_data_url": data_url,
        "trigger_phrase": a["trigger"],
        "steps": a["steps"],
        "learning_rate": a["lr"],
        "resolution": a["resolution"],
    }


BASES = {
    "flux2-klein-base-9b": {
        "trainer": "fal-ai/flux-2-klein-9b-base-trainer",
        "args": _flux2_args,
        "lora_key": "diffusers_lora_file",
        "default_lr": 0.00005,
        "max_steps": 20000,
        "bfl_base_model": "flux-2-klein-base-9b",
        "bfl_endpoint": "flux-2-klein-base-9b-finetuned",
    },
    "flux3-klein-base": {
        "trainer": "blackforestlabs/flux-3/klein/base/trainer",
        "args": _flux3_args,
        "lora_key": "lora_file",
        "default_lr": 0.0001,
        "max_steps": 10000,
        "bfl_base_model": None,
        "bfl_endpoint": None,
    },
}


def estimate_cost(steps: int) -> float:
    return round(max(steps, MIN_STEPS) * PRICE_PER_STEP, 2)


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as resp, dest.open("wb") as fh:
        fh.write(resp.read())


def train(zip_path: str, out_dir: str, steps: int, trigger: str, lr: float | None, resolution: str,
          yes: bool, fal=None, ask=input, base: str = "flux2-klein-base-9b",
          lora_format: str = "comfy") -> dict:
    if base not in BASES:
        raise SystemExit(f"unknown base {base!r}, choose one of {sorted(BASES)}")
    prof = BASES[base]
    lr = prof["default_lr"] if lr is None else lr
    if not os.environ.get("FAL_KEY"):
        raise SystemExit("FAL_KEY is not set. Load it with: set -a; source .env; set +a")
    zp = Path(zip_path)
    if not zp.exists():
        raise SystemExit(f"dataset not found: {zp}")
    if not MIN_STEPS <= steps <= prof["max_steps"]:
        raise SystemExit(f"steps must be between {MIN_STEPS} and {prof['max_steps']}")

    cost = estimate_cost(steps)
    print(f"Base: {base}\nTrainer: {prof['trainer']}\nDataset: {zp} ({zp.stat().st_size / 1e6:.1f} MB)\n"
          f"Steps: {steps}  Estimated cost: ${cost:.2f}")
    if not yes and ask("Start training? [y/N] ").strip().lower() != "y":
        raise SystemExit("cancelled, nothing was uploaded or charged")

    if fal is None:
        import fal_client as fal  # imported late so --help works without it

    start = time.monotonic()
    data_url = fal.upload_file(str(zp))
    print("dataset uploaded")

    def on_update(update):
        for log in getattr(update, "logs", None) or []:
            print("  ", log.get("message", log))

    arguments = prof["args"](data_url, {"trigger": trigger, "steps": steps, "lr": lr,
                                        "resolution": resolution, "lora_format": lora_format})
    result = fal.subscribe(
        prof["trainer"],
        arguments=arguments,
        with_logs=True,
        on_queue_update=on_update,
    )
    minutes = round((time.monotonic() - start) / 60, 1)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lora_url = result[prof["lora_key"]]["url"]
    config_url = result["config_file"]["url"]
    _download(lora_url, out / f"{trigger}.safetensors")
    _download(config_url, out / "config.json")
    record = {
        "base": base,
        "trainer": prof["trainer"],
        "lora_format": lora_format if base == "flux2-klein-base-9b" else None,
        # For the BFL dashboard upload: pick this base model, then call this endpoint.
        "bfl_base_model": prof["bfl_base_model"],
        "bfl_endpoint": prof["bfl_endpoint"],
        "trigger": trigger,
        "steps": steps,
        "learning_rate": lr,
        "resolution": resolution if base == "flux3-klein-base" else None,
        "estimated_cost_usd": cost,
        "minutes": minutes,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        # fal-hosted copy of the weights; inference endpoints take this URL.
        "lora_url": lora_url,
    }
    (out / "training.json").write_text(json.dumps(record, indent=2))
    print(f"done in {minutes} min -> {out / (trigger + '.safetensors')}")
    return record


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("zip")
    ap.add_argument("--out", default="out/lora")
    ap.add_argument("--base", default="flux2-klein-base-9b", choices=sorted(BASES))
    ap.add_argument("--steps", type=int, default=1000)
    ap.add_argument("--trigger", default="upfvan")
    ap.add_argument("--lr", type=float, help="default depends on the base model")
    ap.add_argument("--resolution", default="1024", choices=["512", "768", "1024"],
                    help="flux3-klein-base only")
    ap.add_argument("--lora-format", default="comfy", choices=["comfy", "fal"],
                    help="flux2-klein-base-9b only")
    ap.add_argument("--yes", action="store_true", help="skip the cost confirmation")
    a = ap.parse_args(argv)
    train(a.zip, a.out, a.steps, a.trigger, a.lr, a.resolution, a.yes,
          base=a.base, lora_format=a.lora_format)


if __name__ == "__main__":
    sys.exit(main())
