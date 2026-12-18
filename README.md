# Upfitter Visualizer

Makes product catalog images with AI. I built it for converted vans like campers, ambulances and
service vans (upfitters/Aufbauhersteller), but the approach works for other products too. Under the
hood: a Python client for the FLUX API, my own fine-tuned LoRA and honest before/after tests.

*One of three projects with one idea: AI does the work, code sets the limits, a person decides, and I measure whether it works. **1. Make it useful (upfitter-visualizer)** · [2. Make it safe (flux-mcp)](https://github.com/Aix-la-Chapelle/flux-mcp) · [3. Make it allowed (ai-act-gdpr-check)](https://github.com/Aix-la-Chapelle/ai-act-gdpr-check)*

**The use case.** Body builders (upfitters) turn standard vans into special vehicles.
For brochures, configurators and sales they need many consistent product images, for
every variant, often before the first vehicle is built. This project shows how a team
like that could get from a first API call to a repeatable, measured image pipeline
with [FLUX](https://bfl.ai) from Black Forest Labs.

## Key results

Four experiments, each measured on real API calls (details and all numbers in
[EVALUATION.md](EVALUATION.md)):

| # | Approach | What happened |
|---|---|---|
| 1 | Prompts only (FLUX 3.1) | Good single images, but a different vehicle in almost every image, some with invented logos |
| 2 | One reference image | Same vehicle across exterior views, at no extra cost per image (about 2 s slower) |
| 3 | LoRA fine-tune (FLUX.2 Klein Base 9B), uploaded to BFL and served through its finetuned endpoint | LoRA off vs. on, same seed: the same vehicle in every exterior view, including a new aerial angle; manufacturer logos dropped from 4 of 6 images to 0 of 8 (one seed). Failed: the mirrored view and everything seen *into* the vehicle |
| 4 | Better training data (direction labels, mirrored copies, interiors) | v1 vs. v2, same seed: mirrored view and load-area depth right in this sample (one image per test); camper interiors still wrong |

Also measured along the way: cost and latency per image, cold starts on fine-tuned
endpoints (61 and 86 s for the first two calls, a median of about 30 s in the batch after),
and which hosts processed each job (named `us7`, `us10`, `eu9` and `isr`). Total spend for
all four experiments: about $10 (BFL credits as charged, plus LoRA training estimated from
fal's listed price per step). The developer experience along the way, from sign-up to custom
LoRAs, is in [DEVELOPER_JOURNEY.md](DEVELOPER_JOURNEY.md).

## Status

| Phase | What | Status |
|---|---|---|
| 1 | API client and CLI: generate, edit, batch catalogs with a cost/latency manifest | ✅ done, tested offline and against the live API |
| 2 | Evaluation of prompt-only vs. reference images (see [EVALUATION.md](EVALUATION.md)) | ✅ done, 12 real API images |
| 3 | LoRA fine-tune (FLUX.2 Klein Base 9B), uploaded to BFL and served via its API, LoRA on vs. off | ✅ done, 14 real API images |
| 4 | Better training data (direction labels, mirrored copies, interiors), LoRA v1 vs. v2 | ✅ done, mirroring and load-area depth right in this sample (one seed); camper interiors still open |

## Quickstart

```bash
git clone https://github.com/Aix-la-Chapelle/upfitter-visualizer
cd upfitter-visualizer
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # add ,lora for the fine-tuning tools: ".[dev,lora]"

cp .env.example .env          # add your key from the BFL dashboard
set -a; source .env; set +a

upviz generate "white panel van converted into a camper, pop-up roof, lake at sunset" -o out/camper.jpg
upviz edit "change the van colour to dark blue, keep everything else" -i out/camper.jpg -o out/camper-blue.jpg
upviz batch prompts/catalog.yaml -d out/catalog -v
```

The batch command prints a summary and writes `out/catalog/manifest.jsonl`, one line
per job with prompt, parameters, task id, cost, time and any error.

## Use it from Python

```python
from upfitter_viz import BFLClient, ModerationError

with BFLClient() as client:                      # reads BFL_API_KEY
    res = client.generate(
        "ambulance conversion, three-quarter front view, studio light",
        aspect_ratio="16:9",
        mode="fast",
        out_path="out/ambulance.jpg",
    )
    print(res.task_id, res.cost, res.seconds)
```

## Integration notes (what matters in production)

These are the points I would walk a customer's engineering team through:

1. **The API is asynchronous.** You submit a task, get an `id` and a `polling_url`, and
   poll until the status is `Ready`. For high volume, BFL also offers webhooks instead of
   polling (this client does not use them).
2. **Poll the `polling_url` you get back**, not a URL you build yourself. It can point
   to a different regional host than the one you submitted to.
3. **Download results immediately.** The result is a short-lived signed URL. Store the
   image in your own storage (S3, Azure Blob, ...) and serve it from there. Treat the URL
   like a temporary secret: `-v` logs progress without it, only `-vv` prints raw HTTP lines.
4. **Send your API key only to BFL.** The client sends it only to `*.bfl.ai` hosts over
   https: the base URL (also one set with `BFL_BASE_URL`) must be such a host, and so must
   every polling URL a response names. Results are downloaded with a separate HTTP client
   that has no `x-key` header.
5. **Retry only what is safe to retry.** Reads (polling, downloads) are retried on `429`,
   `5xx` and network errors, with exponential backoff and jitter (and `Retry-After` if
   present). A paid submit is retried only on `429` or when no connection was made: after a
   read timeout or a `5xx` the task may already exist and be charged, so the client stops
   and says so. That puts safety before availability: BFL's docs suggest retrying a `503`
   after a moment, but without an idempotency key a client cannot tell whether the first
   attempt created a task. `402` (credits) and `400/422` (bad request) are never retried.
6. **Treat moderation as a normal outcome, not a crash.** `Request Moderated` (input) and
   `Content Moderated` (output) come with a list of reasons. The batch runner logs them
   so you can fix prompts, and the run continues.
7. **Send only supported parameters.** Parameters differ per model, so check each endpoint's
   API reference. The client passes only the parameters you set.
8. **Make runs repeatable and measurable.** The manifest records cost and latency for
   every image, and reruns skip images that already exist. That's the basis for
   budgeting and for the evaluation (see EVALUATION.md). Set `resolution` explicitly: with
   the default `auto`, the cost in the submit response was the 4K price, while the bill
   followed the actual output size (see
   [DEVELOPER_JOURNEY.md](DEVELOPER_JOURNEY.md#6-cost-tracking)). The manifest also records
   the settled cost from `get_result` whenever the API returns it, and keeps the task id and
   submit cost of jobs that failed after they were submitted; one failed job never stops a
   batch.
9. **Keep prompts brand-neutral** unless you own the rights. The catalog uses generic
   vans with no logos.
10. **Choose where data is processed, and keep the evidence.** See below.

## Data residency: choosing the region

BFL offers a global endpoint and regional ones. The global endpoint routes each job to
any available region (in my runs: hosts named `us7`, `us10`, `eu9` and `isr`).

| Region | Endpoint | Routing (per BFL's integration guide) |
|---|---|---|
| `global` (default) | `api.bfl.ai` | Any region, automatic failover |
| `eu` | `api.eu.bfl.ai` | EU regions only |
| `us` | `api.us.bfl.ai` | US regions only |

**Not every model is hosted in the EU.** BFL's integration guide says FLUX 3.1 Image and
Video are not yet hosted in EU/EEA regions, and points EU/EEA-only workloads to EU-hosted
models such as FLUX 3 or FLUX.2. My EU-endpoint test with `flux-3.1-image` still completed,
processed and delivered by hosts named `isr`, without a warning. So the client refuses the
EU endpoint for models on that list, also when it is set through `BFL_BASE_URL`:

```bash
upviz generate "..." --region eu --model <an EU-hosted model>     # or: export BFL_REGION=eu
```

**Evidence, not just a setting:** every result records the hosts that actually handled
it (`polling_host`, `delivery_host`), in the CLI output and in the batch manifest, and
the batch summary lists them. A data protection officer can check these instead of
trusting the configuration.

Notes for a real deployment:
- An explicitly chosen region is never silently overridden by an environment variable.
- If outbound traffic is restricted, BFL advises allowing `delivery.*.bfl.ai` rather than
  individual regional hostnames, which can change.
- A hostname shows which cluster handled a job, not its country. Confirm with BFL in
  writing which models the EU endpoint serves and where.
- The endpoint choice is a technical control. The customer's legal team should still
  review BFL's data processing terms.

## Fine-tuning a LoRA and serving it on BFL

```bash
# 1. dataset: one plain base vehicle, then 24 captioned views of it
upviz batch prompts/lora_base.yaml -d out/lora_base
upviz batch prompts/lora_dataset.yaml -d out/lora_dataset
python tools/make_lora_dataset.py prompts/lora_dataset.yaml out/lora_dataset \
    --zip out/lora_dataset.zip --sheet out/lora_sheet.jpg      # review, then --exclude bad ids

#    v2 (experiment 4): add --flip for mirrored copies of side views, see lora_dataset_v2.yaml

# 2. train on fal (FLUX.2 Klein Base 9B); asks before spending. Try --steps 100 first.
pip install -e ".[lora]"        # fal-client + pillow; and FAL_KEY in .env
python tools/train_lora.py out/lora_dataset.zip --out out/lora

# 3. upload out/lora/upfvan.safetensors in the BFL dashboard:
#    Finetunes > Add Finetune, name "upfvan", base flux-2-klein-base-9b, FP8

# 4. generate through BFL, LoRA on vs. off with the same seed
upviz batch prompts/lora_eval.yaml -d out/lora_eval --model flux-2-klein-base-9b-finetuned
```

Results and trade-offs: [EVALUATION.md](EVALUATION.md), experiments 3 and 4.

## Prompting tips for vehicle images

- Start with the shot type and subject, then details, then light and background:
  *"Studio product photo of a white high-roof panel van converted into an ambulance,
  ..., soft even lighting, light grey seamless background"*.
- Name the camera angle (three-quarter front, side, from the rear doors). Catalogs need
  the same angle across variants.
- For edits, say what to change **and** what to keep: *"change the colour to dark blue,
  keep everything else"*.
- Use `mode: fast` to explore prompts and `quality` for final images. The catalog
  includes the same prompt in both modes so you can compare them.

## Project layout

```
src/upfitter_viz/client.py   API client: submit, poll, download, retries, errors
src/upfitter_viz/batch.py    parallel catalog runs + manifest
src/upfitter_viz/cli.py      `upviz` command line
prompts/catalog.yaml         experiment 1: prompt-only catalog (ambulance, camper, service, refrigerated)
prompts/catalog_v2.yaml      experiment 2: same catalog with one reference image for consistency
prompts/lora_*.yaml          experiments 3 and 4: LoRA datasets, base vehicle and evaluations
tools/make_lora_dataset.py   pack images + captions for training, contact sheet for review
tools/train_lora.py          train a LoRA on fal, record cost and time
EVALUATION.md                results, costs and recommendations from all experiments
DEVELOPER_JOURNEY.md         field notes from sign-up to production calls, with suggestions
tests/                       offline tests with a simulated API
```

Run the tests with `pytest`. They don't need an API key or network access.

## Disclaimer

Personal project, not affiliated with or endorsed by Black Forest Labs, fal or any vehicle manufacturer.
FLUX and other names belong to their owners. The images are AI-generated examples, not real products
or technical drawings. Using the APIs costs money; check current prices and terms yourself.

## License

MIT
