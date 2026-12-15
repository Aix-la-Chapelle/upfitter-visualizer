# Evaluation: from prompts to a consistent vehicle catalog

A body builder needs catalog images of **one base vehicle** in many conversions
(ambulance, camper, service van, refrigerated delivery). This document records
what worked, what didn't and what it cost, using the BFL API.

## Summary

| # | Approach | Worked | Did not work | Cost per image |
|---|---|---|---|---|
| 1 | Prompts only | realistic single images | a different vehicle almost every time; invented logos | 0.75–1.5 credits, ~4 s |
| 2 | + one reference image | same vehicle across exterior views | mirrored views; insides of the vehicle not checkable | same, ~6 s |
| 3 | LoRA fine-tune, served via BFL | same vehicle in every exterior view, new angles, conversions; **no logos** (0 of 8 vs. 4 of 6 without; one seed) | mirrored view; everything seen *into* the vehicle | 2 credits, ~30 s warm |
| 4 | Better training data (LoRA v2) | **mirrored view and load-area depth right in this sample** (one seed, one image per test) | camper interiors (too few examples) | same as 3 |

Main lessons: start with the cheapest approach that works and measure it; a LoRA reproduces
what is in its data, including its gaps; fix gaps in the data, not in the prompt; and have
someone who knows real vehicle conversions review both training images and results.

**Setup:** experiments 1–2 use `flux-3.1-image` (16:9, JPEG; experiment 1 left `resolution` at
the API default `auto`, experiment 2 set `1MP`; both were billed at the 1 MP price); experiments 3–4 use
`flux-2-klein-base-9b-finetuned` (1024×768, seed 42). Costs are BFL credits
(1 credit = $0.01) as reported by the API, during the December 2026 launch pricing, plus
fal's training fees (estimated) where noted. In these runs (13 and 14 December) the reported
costs match the per-image charges in the dashboard's usage export. On 15 December, requests
with resolution `auto` reported the 4K price instead (see
[DEVELOPER_JOURNEY.md](DEVELOPER_JOURNEY.md#6-cost-tracking)). Images are not published in
this repo; the manifests are kept locally.

## Experiment 1: prompt only (`prompts/catalog.yaml`)

7 images, 7 ok, 0 moderated, 0 errors. **9.75 credits**, median 4.2 s, max 5.4 s.

| Criterion | Result |
|---|---|
| Realism and lighting | Strong, especially studio and outdoor exteriors |
| Text in image | Large text correct ("AMBULANCE", "PLUMBING SERVICE"); small labels partly garbled |
| Prompt following | Mostly good; ladder missing on the service van |
| **Vehicle consistency** | **Failed:** a different van (and apparent brand) in almost every image |
| Brand safety | Invented, logo-like badges on some grilles |
| Scale | Camper interior far wider than a real van |
| Setting | Delivery van placed on an American street (not specified in prompt) |
| Quality vs. fast | Hard to tell apart at 1MP; fast costs half (0.75 vs. 1.5 credits) |

**Conclusion:** good single images, not usable as a catalog.

## Experiment 2: one reference image (`prompts/catalog_v2.yaml`)

Same idea, but every job passes the same generated van as a reference image, and
the prompts add: no logos, European setting, realistic interior width, explicit ladder.

5 images, 5 ok, 0 moderated, 0 errors. **4.5 credits**, median 6.2 s, max 6.4 s.

| Criterion | Result |
|---|---|
| **Vehicle consistency** | **Solved for exteriors:** same body, front, lights and wheels in all 4 |
| Brand safety | No logos or badges |
| Setting | European street and workshop as requested |
| Prompt following | Ladder present; interior width realistic |
| Camera angle | **Locked to the reference:** "rear doors open" became the side door, because the reference shows a front three-quarter view. *(Partly corrected later: with an explicit view instruction the angle does change; mirroring does not. See experiment 3.)* |
| Interiors | Can't be verified against the exterior vehicle |
| Small text | Background signs still garbled |
| Quality pass on a fast draft | Almost no visible change |

**Cost and speed of the reference:** no extra cost per image (0.75 fast / 1.5 quality,
same as without), about **2 s slower** (median 6.2 s vs. 4.2 s).

## Recommendations after experiment 2

*(Superseded in parts by experiments 3 and 4; see "Updated recommendations" at the end.)*

1. **Start with reference images, not fine-tuning.** One good reference image fixed
   the biggest problem (consistency) at no extra cost.
2. **Use one reference per camera angle.** The reference controls the viewpoint more
   than the prompt does. For rear or side views, provide a reference from that angle.
3. **Draft in fast mode, finish selectively.** Fast was good enough for drafts at half
   the price; a quality pass on a good draft added little.
4. **Put brand rules in every prompt** ("no logos, no badges, no brand names") and
   review outputs, because models invent logo-like details.
5. **Name the market's setting** (country, street style) for regional catalogs.
6. **Keep small text out of generated images.** Add labels and signage in post-production.
7. **Consider a LoRA for what references can't do:** new angles and interiors without
   a reference, and one consistent style without long prompts.

## Experiment 3: LoRA fine-tune, served through the BFL API

**Goal:** one consistent vehicle in situations reference images can't handle (new angles,
conversions, interiors), served through BFL's own API.

**Setup**

| Step | What | Cost / time |
|---|---|---|
| Dataset | 1 plain base vehicle (edited from the experiment 1 draft), then 24 views with FLUX 3.1 + that reference, each with a caption and the trigger word `upfvan` (`prompts/lora_base.yaml`, `prompts/lora_dataset.yaml`). 2 rejected in review (a requested mirrored view came out unmirrored), **22 used**. | 37.5 BFL credits |
| Training | FLUX.2 [klein] Base 9B, fal's hosted trainer, 1,000 steps, ComfyUI-format output (`tools/train_lora.py`). A 100-step smoke test came first, to check BFL accepts the file before paying for the full run. | about $0.43 (smoke, 2.8 min) + $4.30 (full, 8.9 min), estimated from fal's listed price per step |
| Serving | Uploaded in the BFL dashboard (Finetunes, base `flux-2-klein-base-9b`, FP8), called via `/v1/flux-2-klein-base-9b-finetuned` with `finetune_id` | 2 credits per 1024×768 image |
| Evaluation | 6 prompts × LoRA **off** (`finetune_strength` 0) and **on** (1.0), same seed (42); 2 prompts also at 0.8 (`prompts/lora_eval.yaml`). 14 images, 14 ok. | 28 credits |

**Why FLUX.2 Klein and not FLUX 3 Klein:** in December 2026 the BFL dashboard accepts LoRAs
only for FLUX.2 [klein] models. A FLUX 3 Klein LoRA could only be served on third-party
platforms. Training on FLUX.2 Klein Base made the full loop possible: train elsewhere,
upload to BFL, generate with this project's client.

**Results (same prompt and seed, LoRA off vs. on)**

| Criterion | LoRA off | LoRA on |
|---|---|---|
| Same vehicle as the training set | 0 of 6 (5 different vehicles) | **5 of 5 exterior and rear views** (the interior prompt failed, see below) |
| Cargo area seen through open rear doors (service van) | shelving fitted, but the load area is **far too shallow**: it ends right behind the doors | same vehicle and fit-out, but the **same depth error** |
| Manufacturer-style logos or badges | **4 of 6** (real and invented brands, unprompted) | **0 of 8** |
| New angle never in the data (top-down aerial) | different vehicle, **wrong proportions** (front end too large for the body) | **correct vehicle and angle** |
| Conversion (ambulance livery + light bar) | a different vehicle type with a box body | **same vehicle, conversion applied** |
| Mirrored view ("from the right side") | different vehicle; its high-roof section **does not match how a real conversion is built** (looks glued onto the cab) | **wrong: faces left**, like 14 of the 16 side-facing training images |
| Interior ("photo from the sliding door") | **fails:** physically wrong vehicle (hinged doors instead of a sliding door, a box on the roof, no proper cab) | **fails:** not an interior photo at all, but an exterior rear view with a kitchen squeezed into the door opening |
| Strength 0.8 vs. 1.0 | – | practically identical at this seed |

**Speed:** single requests right after uploading took 61 s and 86 s; inside the batch the median
was 29.9 s (max 83.5 s). The first calls seem to include loading the LoRA ("cold start").
FLUX 3.1 with a reference image took 4–6 s. The base (non-distilled) model is the main reason.

**Data residency, again:** the global endpoint processed these jobs in two clusters, `us7` and
`eu9`, recorded per image in the manifest.

**What this shows**

1. **Fine-tuning fixed what reference images couldn't:** one vehicle across new angles and
   conversions, without needing a reference per viewpoint.
2. **It also removed unwanted logos, in this sample.** The base model added manufacturer logos
   to a generic prompt in 4 of 6 images. The LoRA, trained only on plain-grille images, showed
   none in 8 (6 prompts at strength 1.0, two of them repeated at 0.8; one seed). That is
   promising, not proof: a test with several seeds per prompt would show how reliable it is. For a body builder, unwanted third-party trademarks are a real legal risk.
3. **The dataset's limits become the model's limits.** Of the 22 training images, 16 were
   side or three-quarter views, and 14 of those faced left (2 right, 6 straight front or rear
   views). The LoRA cannot produce the mirrored view. Flipping images is not a
   clean fix for vehicles: it also mirrors asymmetric details such as the sliding door.
   *(Experiment 4 tested flipping anyway, with direction labels in the captions: it fixed
   the mirrored view, with the trade-offs described there.)*
4. **Every view *into* the vehicle failed, with and without the LoRA.** The camper interior
   failed in both versions, and both service-van images squeezed a load area that is several
   metres long into a shallow box behind the doors. The exteriors were the strength; the
   insides are the weak point. The LoRA made interiors worse in one way: with no interiors
   in its training set, the trigger word came to mean "this van, seen from outside", so the
   interior prompt turned into an exterior view. Interiors and cargo areas need their own
   training images with correct depth (or a separate approach, e.g. editing real photos).
5. **Domain review catches what generic checks miss.** "Same vehicle?" and "any logos?" can be
   checked by anyone. Wrong proportions and conversions that could not be built were only
   spotted in review by someone who knows how vehicles are upfitted. For a body builder,
   those are the errors that cost credibility with their own customers.
6. **The trade-off is speed and cost:** about 2 credits and 30 s per image (warm) versus
   0.75–1.5 credits and 4–6 s with FLUX 3.1 + reference. Good for catalog batches, not for
   live previews.

**Correction to experiment 2:** the reference image does not simply lock the camera angle.
With an explicit view instruction ("straight rear view", "high angle", "close-up of the rear
doors") the model follows it; only mirroring failed.

## Experiment 4: fixing the gaps in the data (LoRA v2)

**Goal:** close the gaps experiment 3 found (mirrored view, interiors, cargo-area depth) by
changing the **training data**, then measure v1 vs. v2 on the same prompts and seed.

**What changed in the dataset** (`prompts/lora_dataset_v2.yaml`, `tools/make_lora_dataset.py --flip`)

| Change | Why |
|---|---|
| Every side-facing image labelled `facing left` / `facing right` in its caption | so the model can learn direction as a concept |
| Mirrored copy of each of the 16 side-facing images, with the opposite direction in its caption | to balance a dataset where 14 of the 16 side-facing images faced left |
| 8 interior / cargo-area images generated with FLUX 3.1, prompts stating real load-area dimensions | the v1 dataset had no interiors |
| **Expert review before training:** 2 of the 8 interiors rejected | one was mostly an exterior shot captioned "interior"; the cab view showed a logo on the steering wheel and, through the windscreen, another van's cargo area |

Final dataset: **44 images** (22 originals, 16 mirrored, 6 interiors).

**Trade-off of mirroring:** a mirrored van also has its sliding door on the other side and its
steering wheel on the other side (visible through the windscreen). Many vans offer sliding
doors on both sides, so it is plausible, but it is not the same vehicle configuration.

**Cost:** 12 BFL credits (interiors), about $4.30 training (10.3 min; estimated as above), 28 credits evaluation
(14 images, median 33.5 s, processed in `us7` and `eu9`).

**Results: v1 vs. v2, same prompt, seed 42, strength 1.0** (`prompts/lora_eval_v2.yaml`)

| Test | v1 | v2 |
|---|---|---|
| Facing right (gap) | faces left | **faces right** |
| Facing left (control) | correct | correct |
| Empty load area through the rear doors (gap) | shorter than real | **clearly deeper**, wheel arches, bulkhead far back |
| Service fit-out through the rear doors (gap) | load area ends early | **long aisle with shelving along both walls** |
| Camper interior through the sliding door (gap) | vehicle shrunk | **wrong: a room-sized interior, far too wide for a van** |
| Aerial view (regression check) | correct | correct |
| Ambulance conversion (regression check) | simple stripes | checkered livery and medical symbol, closer to real European ambulances |

**What this shows**

1. **Changing the data changed what the data caused, in this sample.** With balanced
   directions, direction words in the captions and deep load-area images, the right-facing view
   and the load-area depth came out right. This is one image per test at one seed, and several
   things changed at once, so it shows a direction, not a fix: calling it fixed would need
   several seeds per prompt, and telling which change did what would need one change at a time.
2. **Complex fit-outs need more examples.** Only 2 camper interiors were in the training set,
   and the camper result got worse. Empty or shelved load areas are simple geometry; a camper
   interior is furniture at the right scale in a narrow space.
3. **Measured iteration helps.** Keeping prompts and seed fixed made every change visible,
   including the one that did not improve; more seeds would make the results reliable.
4. **Expert review is part of the pipeline, not an afterthought.** It removed training images
   that would have taught the model the wrong thing, and it judged the results (proportions,
   depth, plausibility) better than any generic check.

## Updated recommendations

| Need | Approach |
|---|---|
| Quick drafts, a few angles | FLUX 3.1 + one reference image, fast mode |
| One vehicle across many angles, scenes and conversions | LoRA on FLUX.2 Klein Base, served via BFL's finetuned endpoint |
| Brand safety | Train the LoRA on brand-neutral images, keep a human review step |
| Technical plausibility | Review by someone who knows real conversions (proportions, how add-ons are mounted) before images go into sales material |
| Coverage of all angles | Collect training images for every view the catalog needs; label direction in captions; mirrored copies work as a stopgap (experiment 4) |
| Interiors and cargo areas | Load areas: a few deep, well-captioned interior images were enough (experiment 4). Complex fit-outs (camper furniture): many more examples, ideally real photos |
| Live previews | Not the Base model + LoRA: too slow; use a distilled model |

## Next

- More camper and fit-out interiors (ideally real photos) and retrain; camper interiors are
  the remaining gap after experiment 4.
- Test whether the LoRA works on the faster distilled `flux-2-klein-9b-finetuned` endpoint
  (BFL's docs say the base model must match, so this needs checking).
- Automated checks alongside human review: logo detection and vehicle consistency scores.
