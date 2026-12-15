"""Offline tests: the BFL API is simulated with httpx.MockTransport."""

import json

import httpx
import pytest

from upfitter_viz import BFLClient, InsufficientCreditsError, ModerationError, RequestValidationError
from upfitter_viz.client import SubmitUncertainError
from upfitter_viz.batch import load_catalog, run_batch

API = "https://api.bfl.ai"
POLL = "https://api.eu.bfl.ai/v1/get_result?id=task-1"  # regional host, on purpose
CDN = "https://delivery.example.com/sample.jpg"
IMAGE = b"\xff\xd8fake-jpeg"


class FakeBFL:
    """Scripted API: submit -> Pending -> Ready -> image download."""

    def __init__(self, submit_codes=(200,), poll_statuses=("Pending", "Ready"), poll_body=None):
        self.submit_codes = list(submit_codes)
        self.poll_statuses = list(poll_statuses)
        self.poll_body = poll_body or {}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if request.method == "POST":
            code = self.submit_codes.pop(0) if len(self.submit_codes) > 1 else self.submit_codes[0]
            if code != 200:
                return httpx.Response(code, json={"detail": "nope"})
            return httpx.Response(200, json={"id": "task-1", "polling_url": POLL, "cost": 4.5})
        if url == POLL:
            status = self.poll_statuses.pop(0) if len(self.poll_statuses) > 1 else self.poll_statuses[0]
            body = {"id": "task-1", "status": status, **self.poll_body}
            if status == "Ready":
                body["result"] = {"sample": CDN}
            return httpx.Response(200, json=body)
        if url == CDN:
            return httpx.Response(200, content=IMAGE)
        return httpx.Response(404)


def make_client(fake: FakeBFL, **kw) -> BFLClient:
    return BFLClient("test-key", transport=httpx.MockTransport(fake), sleep=lambda s: None, **kw)


def test_generate_happy_path(tmp_path):
    fake = FakeBFL()
    with make_client(fake) as client:
        res = client.generate("a camper van", out_path=tmp_path / "x.jpg", mode="fast")
    assert res.task_id == "task-1"
    assert res.cost == 4.5
    assert (tmp_path / "x.jpg").read_bytes() == IMAGE
    submit = fake.requests[0]
    assert submit.url == f"{API}/v1/flux-3.1-image"
    assert json.loads(submit.content) == {"prompt": "a camper van", "mode": "fast"}


def test_polls_the_returned_url_not_the_base_url():
    fake = FakeBFL()
    with make_client(fake) as client:
        client.generate("x")
    assert any(str(r.url) == POLL for r in fake.requests)


def test_api_key_is_not_sent_to_download_host():
    fake = FakeBFL()
    with make_client(fake) as client:
        client.generate("x")
    download = next(r for r in fake.requests if str(r.url) == CDN)
    assert "x-key" not in download.headers
    api_calls = [r for r in fake.requests if str(r.url) != CDN]
    assert all(r.headers["x-key"] == "test-key" for r in api_calls)


def test_retries_rate_limit_then_succeeds():
    fake = FakeBFL(submit_codes=(429, 429, 200))
    with make_client(fake) as client:
        res = client.generate("x")
    assert res.task_id == "task-1"
    assert sum(r.method == "POST" for r in fake.requests) == 3


def test_server_error_on_submit_is_not_retried():
    # A 5xx after sending may mean the task was accepted and charged: a retry could charge twice.
    fake = FakeBFL(submit_codes=(503, 200))
    with make_client(fake) as client, pytest.raises(SubmitUncertainError):
        client.generate("x")
    assert sum(r.method == "POST" for r in fake.requests) == 1


def test_out_of_credits_is_not_retried():
    fake = FakeBFL(submit_codes=(402,))
    with make_client(fake) as client, pytest.raises(InsufficientCreditsError):
        client.generate("x")
    assert sum(r.method == "POST" for r in fake.requests) == 1


def test_validation_error():
    fake = FakeBFL(submit_codes=(422,))
    with make_client(fake) as client, pytest.raises(RequestValidationError):
        client.generate("x", seed=42)


def test_moderation_reports_stage_and_reasons():
    fake = FakeBFL(
        poll_statuses=("Content Moderated",),
        poll_body={"result": None, "details": {"Moderation Reasons": ["Violence"]}},
    )
    with make_client(fake) as client, pytest.raises(ModerationError) as err:
        client.generate("x")
    assert err.value.stage == "Content Moderated"
    assert err.value.reasons == ["Violence"]


def test_edit_sends_local_image_as_base64(tmp_path):
    src = tmp_path / "van.jpg"
    src.write_bytes(b"abc")
    fake = FakeBFL()
    with make_client(fake) as client:
        client.generate("make it red", images=[src, "https://example.com/ref.png"])
    body = json.loads(fake.requests[0].content)
    assert body["images"] == ["YWJj", "https://example.com/ref.png"]


def test_eu_region_sends_to_eu_endpoint_and_records_hosts(monkeypatch):
    monkeypatch.delenv("BFL_BASE_URL", raising=False)
    monkeypatch.delenv("BFL_REGION", raising=False)
    fake = FakeBFL()
    with make_client(fake, region="eu", model="flux-2-klein-9b") as client:
        res = client.generate("x")
    assert str(fake.requests[0].url) == "https://api.eu.bfl.ai/v1/flux-2-klein-9b"
    assert res.region == "eu"
    assert res.polling_host == "api.eu.bfl.ai"
    assert res.delivery_host == "delivery.example.com"


def test_explicit_region_beats_base_url_env(monkeypatch):
    monkeypatch.setenv("BFL_BASE_URL", "https://api.us.bfl.ai")
    with make_client(FakeBFL(), region="eu", model="flux-2-klein-9b") as client:
        assert client.base_url == "https://api.eu.bfl.ai"


def test_region_from_env_and_default(monkeypatch):
    monkeypatch.delenv("BFL_BASE_URL", raising=False)
    monkeypatch.setenv("BFL_REGION", "EU")
    with make_client(FakeBFL(), model="flux-2-klein-9b") as client:
        assert client.region == "eu"
    monkeypatch.delenv("BFL_REGION")
    with make_client(FakeBFL()) as client:
        assert (client.region, client.base_url) == ("global", "https://api.bfl.ai")


def test_unknown_region_is_rejected():
    with pytest.raises(ValueError):
        BFLClient("k", region="asia")


def test_batch_writes_manifest_and_skips_existing(tmp_path):
    catalog = tmp_path / "c.yaml"
    catalog.write_text(
        "defaults: {mode: fast}\n"
        "jobs:\n"
        "  - {id: a, prompt: one}\n"
        "  - {id: b, prompt: two, params: {mode: quality}}\n"
    )
    jobs = load_catalog(catalog)
    assert jobs[1]["params"] == {"mode": "quality"}

    out = tmp_path / "out"
    with make_client(FakeBFL()) as client:
        first = run_batch(client, jobs, out)
        second = run_batch(client, load_catalog(catalog), out)
    assert {r["status"] for r in first} == {"ok"}
    assert second == []  # both images exist, nothing re-run
    lines = (out / "manifest.jsonl").read_text().splitlines()
    assert len(lines) == 2 and json.loads(lines[0])["task_id"] == "task-1"
    rec = json.loads(lines[0])
    assert rec["region"] == client.region
    assert rec["polling_host"] == "api.eu.bfl.ai"
    assert rec["delivery_host"] == "delivery.example.com"


def test_finetune_strength_zero_is_sent_not_dropped():
    # strength 0 = LoRA off; it must reach the API, not be filtered out like None
    fake = FakeBFL()
    with make_client(fake, model="flux-2-klein-base-9b-finetuned") as client:
        client.generate("x", finetune_id="upfvan", finetune_strength=0.0, seed=42, width=1024, height=768)
    body = json.loads(fake.requests[0].content)
    assert str(fake.requests[0].url).endswith("/v1/flux-2-klein-base-9b-finetuned")
    assert body == {"prompt": "x", "finetune_id": "upfvan", "finetune_strength": 0.0,
                    "seed": 42, "width": 1024, "height": 768}


def test_batch_survives_failures_and_records_submitted_jobs(tmp_path):
    # Job b: the poll answers with invalid JSON. Job c: saving the image fails.
    # Neither may stop the batch, and both were submitted, so both keep task id and cost.
    from upfitter_viz.batch import summarize
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            calls["n"] += 1
            prompt = json.loads(request.content)["prompt"]
            return httpx.Response(200, json={"id": f"task-{prompt}", "cost": 1.5,
                                             "polling_url": f"https://api.bfl.ai/v1/get_result?id={prompt}"})
        if request.url.path == "/v1/get_result":
            if request.url.params["id"] == "b":
                return httpx.Response(200, text="<html>not json</html>")
            return httpx.Response(200, json={"status": "Ready", "result": {"sample": "https://delivery.bfl.ai/r.jpg"}})
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0img")

    (tmp_path / "c.jpg.part").mkdir()  # makes writing job c's image fail
    jobs = [{"id": j, "prompt": j, "params": {}} for j in ("a", "b", "c")]
    with BFLClient("test-key", transport=httpx.MockTransport(handler), sleep=lambda s: None) as client:
        records = {r["id"]: r for r in run_batch(client, jobs, tmp_path, concurrency=1)}
    assert calls["n"] == 3
    assert records["a"]["status"] == "ok"
    for job in ("b", "c"):
        assert records[job]["status"] == "error"
        assert records[job]["task_id"] == f"task-{job}" and records[job]["cost"] == 1.5
    manifest = [json.loads(line) for line in (tmp_path / "manifest.jsonl").read_text().splitlines()]
    assert {m["id"] for m in manifest} == {"a", "b", "c"}
    assert "plus up to 3.000 for 2 submitted job(s) that failed later" in summarize(list(records.values()))
