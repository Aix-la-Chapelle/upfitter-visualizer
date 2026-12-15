# Developer journey: from sign-up to production calls

Notes from going through the BFL API as a new customer, step by step: sign-up → login and
account security → first key → first call → batch runs → cost tracking → data residency →
custom LoRA. Written the way I would report field feedback to a platform team: what happened,
why it matters, and a suggestion. Everything under "What happened" was observed directly;
conclusions drawn from it are labelled as such.

## Summary

| Stage | Experience | Biggest friction |
|---|---|---|
| Sign-up | ❌ blocked until I found the cause myself | Gmail addresses with dots: the account is created without the dots, so sign-in with the address as typed fails (reproduced with two addresses) |
| Login and account security | ⚠️ weak | login is password only, no two-step verification option found, on an account that holds a saved credit card, prepaid credits and API keys |
| First key | ✅ smooth | small: asked to pick a project when only "Default" exists |
| First call | ✅ worked first time | no free trial credits, so the first call needs a purchase |
| Batch runs | ✅ reliable | none: every job completed |
| Result lifetime | ⚠️ differs from docs | docs say 10 minutes; one result URL and task record lasted about 60 minutes, and the finished task briefly reported "Generating" |
| Cost tracking | ⚠️ unclear | billing was correct, but the settled cost documented for `get_result` was never returned (8 of 8 calls), and with the default `resolution: auto` the submit figure was the 4K price, an undocumented meaning; the balance shows a charge 67 to 85 seconds later |
| Data residency | ⚠️ easy to get wrong | FLUX 3.1 is not yet hosted in EU/EEA regions (documented), but the EU endpoint accepted it and completed the jobs on hosts named `isr`, without a warning |
| Custom LoRA | ⚠️ works, with gaps | no hosted training for FLUX.2 Klein LoRAs, so a local GPU (22 GB for the 9B model) or a third-party service is needed; newest open model not supported for upload; several behaviours undocumented |

## 1. Sign-up

**What happened**
1. Signed up with a normal Gmail address that has dots in the user name (like
   `example.user@gmail.com`), the way the address is written everywhere in real life.
2. Clicked the activation link in the email once, right away. The page first stayed empty.
   Later it showed `error=access_denied&error_code=otp_expired` ("Email link is invalid or
   has expired"). The account was not activated.
3. Signing in with the address and password: "invalid".
4. Signing up again with the same address: "email already exists".
5. "Forgot password": the reset email never arrived.
6. Only after investigating on my own and **removing the dots** (in the example,
   `exampleuser@gmail.com`) could I sign in.

**Reproduced** with a second, different Gmail address. Of the two addresses, one has a single
dot in the user name and the other several, so the problem does not depend on the number of
dots:
1. Signed up with the address as written, with its dots.
2. The confirmation email's link passes the address on to the next page (in its
   `redirect_to` parameter), and there it appears **without the dots**.
3. The activation link worked this time, on the first click.
4. Signing in with the address as written: "Login failed: Invalid login credentials (401)".
5. Signing in with the same address without the dots, same password: worked.

**Cross-check:** a sign-up with a dotted address at another email provider went through
without any problem.

**What this shows:** for Gmail addresses, the platform removes the dots when it creates the
account (seen directly in the confirmation link), but sign-in does not do the same, so the
address the user actually typed is rejected. Reproduced with two different Gmail addresses;
a dotted address at another provider was not affected.

**Why it probably happens (conclusion):** Gmail ignores dots, so `example.user@gmail.com` and
`exampleuser@gmail.com` reach the same inbox, and many platforms remove them for Gmail to stop
duplicate accounts. The bug is that only some steps apply this. In the first attempt the
password reset email also never arrived, which fits the same pattern. The expired activation
link in the first attempt did not happen again, so it was probably a separate, one-off issue.

**Why it matters:** this is the first minute with the product, and the user did nothing
wrong. Nothing on screen points to the cause: the sign-in error says "Invalid login
credentials (401)" although the password is correct, which points the user towards a password
reset. In the first attempt, the reset email never arrived either. Many developers would give
up here or open a support ticket.

**Suggestions: one approach that works for every provider**
1. Store the address exactly as typed, and send every email to that address.
2. Keep a separate matching key only for finding duplicates: lowercase it, and remove dots and
   `+suffixes` only for providers that ignore them (such as gmail.com and googlemail.com),
   never for other domains, where `example.user@` and `exampleuser@` can be different mailboxes.
3. Compute that key with one shared function in every step: sign-up, activation, sign-in,
   password reset and account linking. The bug is the inconsistency between steps.
4. Make one-time links robust: confirm with a button on the page rather than on opening the
   link, or use a short code, so a link scanner or preview cannot use the link up.
5. When a link has expired, or sign-in fails for an account that was never activated, say so
   and offer "send a new link", instead of an empty page and a raw error code.
6. Offer sign-in with Google: it identifies the account by a stable ID, not by its spelling.
7. Add release tests with dotted, `+` and mixed-case addresses for every step.

## 2. Login and account security

**What happened:** logging in to the dashboard needs only an email address and a password. I
found no option to turn on two-step verification for login (a code from an authenticator
app, or by email or SMS), and the documentation does not mention one.

**Why it matters:** the account holds a saved payment method (credit card), prepaid
credits, API keys and uploaded LoRAs. With a password alone, a leaked or reused password is
enough to buy more credits with the saved card, create new keys and spend the credits.
Combined with the sign-up problem above (a reset email that never arrived), a user who
loses access also has no reliable way back in. Enterprise security reviews often ask for
two-step verification or single sign-on before a team may use a service.

**Suggestions**
- Offer two-step verification at login, with an authenticator app and backup codes.
- For organisations, allow making it mandatory for all members, and offer single sign-on.
- Send an email when a new API key is created or credits are bought, so a stolen session is
  noticed.
- Ask for a second factor before buying credits with a saved card.

## 3. First API key

**What happened:** creating a key was quick. The dialog asked which project the key belongs
to, although "Default" was the only one.

**Suggestion:** preselect the project when there is only one.

## 4. Credits and the first call

**What happened**
- No free trial credits were available, so the first API call required buying credits.
- The first call worked immediately: submit, poll the returned `polling_url`, download.
- The launch discount on new models was a nice surprise.

**Suggestion:** a small free credit grant (enough for a few dozen images) would let developers
reach the first successful call before paying.

**What worked well**
- The credits endpoint gives a free way to check that a key works.
- The API returns the cost of each task, which made cost tracking per image easy. In the runs
  on 13 and 14 December it matched the bill; for what changed with `resolution: auto`, see
  section 6.

## 5. Running real workloads

**What happened:** dozens of calls across several models, three concurrent requests at a time:
**Every job completed, none blocked by moderation.** In these runs, fast mode cost half of
quality mode.

**Things a client has to get right (all documented, but easy to miss)**
- Poll the `polling_url` from the response, not a self-built URL: jobs were routed to
  different regional hosts (`us10`, `us7`, `eu9`, `isr`).
- Download results immediately: the docs say result URLs are signed and valid for 10 minutes.
  If a client crashes between "Ready" and the download, the image is paid for but lost.
  This client downloads each result as soon as it is ready and records it in a manifest,
  so a rerun skips images that are already done.
- Parameters differ per model (for example, FLUX.2 Klein takes `seed`, `width` and `height`),
  so a client should send only what each endpoint's reference lists.

**Documented vs observed: result lifetime.** One task via the EU endpoint (processed on
`isr`), checked several times against the delivery server's own clock (its `Date` header):

| Time after creation | Result URL | `get_result` for the task |
|---|---|---|
| 11 min | works (200) | Ready |
| 58 min | works (200) | Generating |
| 61 min | expired (403) | Task not found |

- The signed URL's expiry parameter was set one hour after creation. The URL still worked at
  58 minutes and was expired at 61, consistent with that expiry. A documented 10 minutes plus
  a one-hour clock offset would give 70 minutes, so a deliberate one-hour setting is the more
  likely explanation (conclusion, not confirmed).
- The task record also disappears after about an hour.
- Shortly before that, the finished task reported "Generating" (seen once). A client that polls
  at that moment waits for a result that never comes, until its own timeout.

**Suggestions:** state the real lifetime of result URLs and task records in the docs, and return
"Task not found" (or "Expired") for finished tasks instead of "Generating".

## 6. Cost tracking

**In short:** the account was billed correctly in every call. Two things make per-task cost
tracking harder than it needs to be: the settled cost documented for `get_result` was not
returned, and with the default `resolution: auto` the cost in the submit response is the 4K
price, which the docs do not explain.

**How I measured:** I noticed it while testing an agent integration
([flux-mcp](https://github.com/Aix-la-Chapelle/flux-mcp)) built on the same client code, and
then measured it with a small script (`flux-mcp-cost-check` in that repo): `flux-3.1-image`,
one call at a time on an otherwise idle account, one prompt at 16:9, mode, region and
resolution varied, and the balance from `/v1/credits` polled every 10 seconds until the charge
appeared. 21 calls on 15 December 2026.

**What happened: the settled cost was not returned.** The `get_result` reference documents a
response variant with a `cost` field, "Settled cost in credits for this request". For FLUX 3
Video, the release notes (4 August 2026) describe that design: the final polling response
includes the settled cost. For image requests, none of the 8 calls that checked for it
returned one, including 4 that read the result again after the charge had appeared in the
balance.

**What happened: with `auto`, the submit figure is the 4K price.** The API reference describes
the `cost` in the submit response as "Cost in credits for this request".

| `resolution` | Mode | Calls | `cost` in submit response | Charged (balance drop) | `output_mp` in submit response | Image size measured |
|---|---|---|---|---|---|---|
| not set (default `auto`) | fast | 9 | 5.5 | 0.75 | none | 1.0 MP (1 call) |
| not set (default `auto`) | quality | 8 | 14 | 1.5 | none | 1.0 MP (1 call) |
| `1MP` | fast | 1 | 0.75 | 0.75 | 1.0 | not measured |
| `1MP` | quality | 1 | 1.5 | 1.5 | 1.0 | not measured |
| `2MP` | fast | 1 | 1.2 | 1.2 | 2.0 | 2.0 MP |
| `4k` | fast | 1 | 5.5 | 5.5 | 16.8 | 16.8 MP |

- With an explicit resolution, the submit figure and the charge were identical, and both match
  BFL's pricing page during the launch discount: 1.2 credits is the 1.5K tier (about 2 MP), 5.5
  the 4K tier.
- With `auto`, the submit figure was exactly the 4K price (5.5 fast, 14 quality) and
  `output_mp` was empty. The images that were measured came out at 1 MP, and every `auto` call
  was charged the 1 MP price. For the first 13 calls, the dashboard's usage export shows the
  same charges. The `auto` calls ran on the EU and the global endpoint, with the same result.
- My reading (not confirmed): the API reference says `auto` picks the size from the prompt, so
  the 4K figure is an upper bound quoted before the size is chosen. With one prompt, this does
  not show what `auto` does for prompts that call for larger images.
- On 13 December, requests without `resolution` (experiment 1 in EVALUATION.md) reported the
  1K price, matching the bill, so the quote for `auto` seems to have changed since then. The
  `version` field only allows "latest", so I could not pin it.

**What happened: the balance updates late.** `/v1/credits` showed each charge 67 to 85 seconds
after the image was delivered (21 calls, polled every 10 seconds, so the true delay is up to 10
seconds shorter). A client that compares the balance right before and right after a call sees
"0 charged"; my own first fix made exactly that mistake.

**Why it matters:** budgets, quotas and per-customer cost reports are built per task. With the
settled cost missing, the submit figure is the only per-task number, and for `auto`, the
default and what agents get when they set nothing, it can be the 4K price for a 1 MP image.
The balance cannot replace it: it is account-wide and arrives about a minute late.

**Questions and suggestions for BFL**
- Is the submit `cost` for `auto` meant as an upper bound? If so, say so in the API reference.
- When is the settled cost returned in `get_result` for image requests? If it is not yet
  available for images, a note in the reference would avoid confusion.
- Mention that `/v1/credits` shows a charge about a minute after the task.

**How my integrations handle it:** both clients record the settled cost when it is returned,
and keep the task id and submit cost of jobs that fail after submitting. flux-mcp sends
`resolution: 1MP` for FLUX 3.1 unless the request sets a size, refuses sizes above a limit
(counting `auto` as 4K), counts the settled cost if present and otherwise the submit figure,
and uses the balance only as a session-level safety net.

## 7. Data residency

**What happened:** the integration guide says FLUX 3.1 Image and Video are not yet hosted in
EU/EEA regions, and points EU/EEA-only workloads to EU-hosted models such as FLUX 3 or
FLUX.2. I missed that at first. Requests with `flux-3.1-image` sent to the EU endpoint
(`api.eu.bfl.ai`) were accepted and completed, processed and delivered by hosts named
`api.isr.bfl.ai` and `delivery.isr.bfl.ai`. The global endpoint used `isr`, `us7`, `us10` and
`eu9`.

**Why it matters:** a customer who sets the EU endpoint for GDPR reasons expects EU-only
processing. For a model that is not hosted in the EU, the request still runs, and nothing in
the response says that it was routed elsewhere. A hostname shows the cluster, not its
country, and the docs do not list cluster locations.

**Suggestions**
- Have the EU endpoint reject models that are not hosted in the EU, with an error that names
  the EU-hosted alternatives, or at least add a warning to the response.
- Show EU availability on each model's page and in the API reference.
- Document which clusters the EU endpoint uses and where they are, or return the processing
  region in the response, so customers can log it as evidence.

**How my integrations handle it:** both clients refuse the EU endpoint for models on BFL's
"not yet hosted in EU/EEA" list, also when it is set through `BFL_BASE_URL`, and name the
alternatives; every result records the hosts that processed and delivered it.

## 8. Custom LoRA (fine-tuning and serving)

**What happened:** trained a LoRA with a third-party hosted trainer, uploaded it in the
dashboard (Finetunes) and generated through the `-finetuned` endpoint. The full loop worked.

**Gaps found along the way**
- BFL does not host training for FLUX.2 Klein LoRAs. The docs describe training on your own
  machine, and list a GPU with 22 GB of memory and 64 GB of RAM for the 9B base model (12 GB and
  32 GB for the 4B model). My laptop has neither, so training ran on a third-party service (fal):
  a second account, a second bill and a second place where the training images are stored.
  (BFL's separate hosted Finetuning API covers FLUX Pro and FLUX Ultra, not FLUX.2 Klein.)
- The dashboard accepts LoRAs for FLUX.2 Klein models only. A LoRA trained on the newer
  FLUX 3 Image Klein open weights cannot be served through the BFL API.
- The docs name AI-Toolkit and Diffusers as trainers. Whether other trainers' files work is not
  stated. A ComfyUI-format file from a hosted trainer **was accepted** (tested first with a
  cheap 100-step run).
- `finetune_strength` has no documented range. `0` is accepted and works as "LoRA off", which is
  useful for A/B comparisons.
- The first calls after an upload took 61–86 s; later calls about 30 s. Documenting this cold
  start would help customers plan batch jobs.

**Suggestions**
- Offer hosted LoRA training next to hosted LoRA serving, so the whole loop stays on one
  platform and in one data region.
- Support FLUX 3 Image Klein LoRAs, or state on the model page when it is planned.
- Document accepted LoRA formats, the strength range and the expected cold start.

## What I would prioritise

1. **Sign-up with dotted Gmail addresses:** it blocks people before they ever see the
   product, and they cannot fix it without guessing the cause.
2. **Two-step verification:** a basic requirement for an account that holds a saved card,
   credits and keys, and for passing enterprise security reviews.
3. **EU endpoint and models not hosted in the EU:** reject or warn, so a data-residency setting
   cannot silently run elsewhere.
4. **A clear per-task cost:** return the settled cost documented for `get_result`, and document
   what the submit `cost` means with `resolution: auto`; budgets and agents depend on it.
5. **A small free credit grant:** gets developers to a successful first call.
6. **Hosted LoRA training for FLUX.2 Klein:** removes the need for a large GPU or a second provider.
