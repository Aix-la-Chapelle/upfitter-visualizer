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
| Cost tracking | ⚠️ differs from billing | on 15 December the `cost` in the API response was about 7 to 9 times the amount charged (5.5 vs 0.75 credits in fast mode, 14 vs 1.5 in quality mode; 13 of 13 measured calls); the balance shows a charge about 80 seconds after the task |
| Data residency | ⚠️ unclear | EU endpoint processed a job on a cluster named `isr`; cluster locations not documented |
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
  on 13 and 14 December it matched the bill exactly; for a later change, see section 6.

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

**What happened:** every submit response includes the task's `cost`, described in the API
reference as "Cost in credits for this request", which a client can use for budgets and
per-image accounting. On 15 December, testing an
agent integration ([flux-mcp](https://github.com/Aix-la-Chapelle/flux-mcp)) built on the same
client code as this project, the reported cost no longer matched the amount charged. I then
measured it with a small script (`flux-mcp-cost-check` in that repo): one call at a time, the
same prompt and size (16:9, about 1 MP, `flux-3.1-image`), mode and region varied in
interleaved repetitions, the balance from `/v1/credits` polled every 10 seconds until the
charge appeared, and nothing else using the account.

| Mode | Region | Calls | Reported `cost` (each) | Charged (each) | Charge visible in the balance after |
|---|---|---|---|---|---|
| fast | eu | 4 | 5.5 | 0.75 | 76–79 s |
| fast | global | 3 | 5.5 | 0.75 | 77–81 s |
| quality | eu | 3 | 14 | 1.5 | 79–80 s |
| quality | global | 3 | 14 | 1.5 | 77–80 s |

- 13 of 13 calls showed the same gap, on the EU and the global endpoint alike. The charged
  amounts are the 1 MP prices with the 50% launch discount from the release notes; the
  reported amounts match no documented price, and the docs mention no hold or estimate for
  image requests. Earlier the
  same evening, one edit (`edit_image`) also reported 5.5 and was charged 0.75.
- On 13 and 14 December, the same client and model reported 0.75 and 1.5, which matched the
  bill. Something changed between the two days, or the difference depends on something I did
  not identify (conclusion, not confirmed).
- The balance showed each charge 76 to 81 seconds after the image was delivered, very
  consistently. A client that compares the balance right before and right after a call sees
  "0 charged"; my own first fix made exactly that mistake.
- Not a defect, but worth knowing for agent integrations: as documented, a request without
  `mode` runs as quality, the more expensive mode, and an agent rarely sets it.

**Why it matters:** the reported cost is the number a developer builds budgets, quotas and
customer billing on. A figure several times too high makes spending limits stop early and
invoices wrong; a figure too low would let spending run past a limit.

**Suggestions**
- Make the `cost` in the response equal to the amount charged, or document what it represents
  if it is meant to differ.
- Document that the balance updates with a short delay, or return the charged amount in
  `get_result` once the task is done.

**How the agent integration handles it:** flux-mcp now measures the real charge per session
(balance at the first call minus the latest balance), shows both figures, and lets its
budget count the larger one, so a budget can stop early but not late.

## 7. Data residency

**What happened:** a request sent to the EU endpoint (`api.eu.bfl.ai`) was processed and
delivered by hosts named `api.isr.bfl.ai` and `delivery.isr.bfl.ai`. The global endpoint also
used `isr`, `us7`, `us10` and `eu9`.

**Why it matters:** an EU customer's data protection team is likely to ask where `isr` is. A hostname
shows the cluster, not the country, and the docs do not list cluster locations.

**Suggestions**
- Document where each cluster is, or which clusters the EU endpoint can use.
- Return the processing region in the API response, so customers can log it as evidence.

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
3. **A reported cost that matches the bill:** developers build budgets and customer billing on
   it, and agents that spend on their own make an accurate figure more important.
4. **A small free credit grant:** gets developers to a successful first call.
5. **Cluster locations for data residency:** a common question in EU enterprise deals.
6. **Hosted LoRA training for FLUX.2 Klein:** removes the need for a large GPU or a second provider.
