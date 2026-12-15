"""Command line: `upviz generate`, `upviz edit`, `upviz batch`."""

from __future__ import annotations

import argparse
import logging
import sys

from .batch import load_catalog, run_batch, summarize
from .client import DEFAULT_MODEL, NOT_EU_HOSTED, REGIONS, BFLClient, BFLError


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"endpoint name (default {DEFAULT_MODEL})")
    p.add_argument(
        "--region",
        choices=sorted(REGIONS),
        help="global (default), us, or eu (EU regions only; refused for models BFL does not yet host there)",
    )
    p.add_argument("--mode", choices=["quality", "fast"])
    p.add_argument("--aspect-ratio", help="e.g. 16:9, 4:3, 1:1, auto")
    p.add_argument("--resolution", help="e.g. 1MP, 2k, 4k, auto")
    p.add_argument("--output-format", choices=["jpeg", "png"])
    p.add_argument("--seed", type=int, help="fixed seed (models that support it, e.g. FLUX.2 Klein)")
    p.add_argument("--width", type=int, help="FLUX.2 Klein: width in pixels")
    p.add_argument("--height", type=int, help="FLUX.2 Klein: height in pixels")
    p.add_argument("--finetune-id", help="name of a LoRA uploaded in the BFL dashboard (-finetuned endpoints)")
    p.add_argument("--finetune-strength", type=float, help="LoRA strength, default 1.0 on BFL's side")
    p.add_argument("-v", "--verbose", action="count", default=0,
                   help="-v: progress; -vv: also every HTTP request (includes short-lived signed URLs)")


def _params(args: argparse.Namespace) -> dict:
    return {
        "mode": args.mode,
        "aspect_ratio": args.aspect_ratio,
        "resolution": args.resolution,
        "output_format": args.output_format,
        "seed": args.seed,
        "width": args.width,
        "height": args.height,
        "finetune_id": args.finetune_id,
        "finetune_strength": args.finetune_strength,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="upviz", description="FLUX images for vehicle conversion catalogs")
    sub = parser.add_subparsers(dest="cmd", required=True)

    gen = sub.add_parser("generate", help="text to image")
    gen.add_argument("prompt")
    gen.add_argument("-o", "--out", default="out/image.jpg")
    _common(gen)

    edit = sub.add_parser("edit", help="edit one or more reference images")
    edit.add_argument("prompt")
    edit.add_argument("-i", "--image", action="append", required=True, help="file or URL; repeat for more")
    edit.add_argument("-o", "--out", default="out/edit.jpg")
    _common(edit)

    batch = sub.add_parser("batch", help="run a YAML catalog of prompts")
    batch.add_argument("catalog")
    batch.add_argument("-d", "--out-dir", default="out/batch")
    batch.add_argument("-c", "--concurrency", type=int, default=3)
    batch.add_argument("--force", action="store_true", help="regenerate images that already exist")
    _common(batch)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s")
    # httpx logs full URLs at INFO, including signed download links; show them only with -vv.
    logging.getLogger("httpx").setLevel(logging.INFO if args.verbose >= 2 else logging.WARNING)

    try:
        with BFLClient(model=args.model, region=args.region) as client:
            if client.region == "eu" and client.model in NOT_EU_HOSTED:
                print(f"error: region eu refused: BFL's integration guide says {client.model} is not yet hosted "
                      "in EU/EEA regions. For EU/EEA-only processing use an EU-hosted model (the guide names "
                      "FLUX 3 and FLUX.2); otherwise use --region global or us.", file=sys.stderr)
                return 2
            if args.cmd == "batch":
                jobs = load_catalog(args.catalog)
                overrides = {k: v for k, v in _params(args).items() if v is not None}
                for job in jobs:
                    job["params"].update(overrides)
                records = run_batch(client, jobs, args.out_dir, concurrency=args.concurrency, force=args.force)
                print(summarize(records))
                return 0 if all(r["status"] == "ok" for r in records) else 1
            images = args.image if args.cmd == "edit" else None
            res = client.generate(args.prompt, images=images, out_path=args.out, **_params(args))
            settled = "" if res.settled_cost is None else f", settled {res.settled_cost}"
            print(f"saved {res.saved_to}  (task {res.task_id}, {res.seconds}s, submit cost {res.cost}{settled})")
            print(f"endpoint {res.region}: processed by {res.polling_host}, delivered by {res.delivery_host}")
            return 0
    except BFLError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
