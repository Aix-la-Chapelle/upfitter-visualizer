"""Offline tests for tools/train_lora.py: fal is replaced by a fake."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import train_lora  # noqa: E402


class FakeFal:
    def __init__(self):
        self.calls = []

    def upload_file(self, path):
        self.calls.append(("upload", path))
        return "https://fal.example/dataset.zip"

    def subscribe(self, app, arguments, with_logs, on_queue_update):
        self.calls.append(("subscribe", app, arguments))
        return {
            "lora_file": {"url": "https://fal.example/lora.safetensors"},  # FLUX 3 trainer
            "diffusers_lora_file": {"url": "https://fal.example/lora2.safetensors"},  # FLUX.2 trainer
            "config_file": {"url": "https://fal.example/config.json"},
        }


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("FAL_KEY", "test")
    z = tmp_path / "ds.zip"
    z.write_bytes(b"zip")
    downloads = []
    monkeypatch.setattr(train_lora, "_download", lambda url, dest: downloads.append((url, dest)))
    return z, tmp_path / "out", downloads


def test_cost_estimate():
    assert train_lora.estimate_cost(1000) == 4.30
    assert train_lora.estimate_cost(50) == 0.43  # billed at the 100-step minimum


def test_cancel_spends_nothing(setup):
    z, out, _ = setup
    fal = FakeFal()
    with pytest.raises(SystemExit):
        train_lora.train(str(z), str(out), 1000, "upfvan", 1e-4, "1024", yes=False, fal=fal, ask=lambda _: "n")
    assert fal.calls == []


def test_flux3_sends_expected_arguments_and_writes_record(setup):
    z, out, downloads = setup
    fal = FakeFal()
    rec = train_lora.train(str(z), str(out), 1000, "upfvan", 1e-4, "1024", yes=True, fal=fal,
                           base="flux3-klein-base")
    _, app, args = fal.calls[1]
    assert app == "blackforestlabs/flux-3/klein/base/trainer"
    assert args == {"images_data_url": "https://fal.example/dataset.zip", "trigger_phrase": "upfvan",
                    "steps": 1000, "learning_rate": 1e-4, "resolution": "1024"}
    assert [d[1].name for d in downloads] == ["upfvan.safetensors", "config.json"]
    saved = json.loads((out / "training.json").read_text())
    assert saved["estimated_cost_usd"] == rec["estimated_cost_usd"] == 4.30


def test_missing_key_stops_early(setup, monkeypatch):
    z, out, _ = setup
    monkeypatch.delenv("FAL_KEY")
    with pytest.raises(SystemExit):
        train_lora.train(str(z), str(out), 1000, "upfvan", 1e-4, "1024", yes=True, fal=FakeFal())


def test_flux2_default_base_uses_its_own_fields_and_bfl_hints(setup):
    z, out, downloads = setup
    fal = FakeFal()
    rec = train_lora.train(str(z), str(out), 1000, "upfvan", None, "1024", yes=True, fal=fal)
    _, app, args = fal.calls[1]
    assert app == "fal-ai/flux-2-klein-9b-base-trainer"
    assert args == {"image_data_url": "https://fal.example/dataset.zip", "default_caption": "upfvan",
                    "steps": 1000, "learning_rate": 0.00005, "output_lora_format": "comfy"}
    assert downloads[0][0] == "https://fal.example/lora2.safetensors"
    assert rec["bfl_base_model"] == "flux-2-klein-base-9b"
    assert rec["bfl_endpoint"] == "flux-2-klein-base-9b-finetuned"


def test_unknown_base_is_rejected(setup):
    z, out, _ = setup
    with pytest.raises(SystemExit):
        train_lora.train(str(z), str(out), 1000, "upfvan", None, "1024", yes=True, fal=FakeFal(), base="sdxl")
