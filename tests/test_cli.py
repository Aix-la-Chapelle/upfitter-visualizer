import logging

from upfitter_viz import cli


class DummyClient:
    def __init__(self, model="flux-3.1-image", region=None, **kw):
        self.model, self.region = model, region or "global"
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def generate(self, prompt, **kw):
        class R:
            saved_to, task_id, seconds, cost, settled_cost = "out/x.jpg", "t", 1.0, 0.75, None
            region, polling_host, delivery_host = "global", "api.example", "delivery.example"
        return R()


def test_v_hides_http_lines_and_vv_shows_them(monkeypatch):
    monkeypatch.setattr(cli, "BFLClient", DummyClient)
    assert cli.main(["generate", "x", "-v"]) == 0
    assert logging.getLogger("httpx").level == logging.WARNING  # no signed URLs in logs
    assert cli.main(["generate", "x", "-vv"]) == 0
    assert logging.getLogger("httpx").level == logging.INFO


def test_eu_is_refused_for_a_model_not_hosted_in_the_eu(monkeypatch, capsys):
    monkeypatch.setattr(cli, "BFLClient", DummyClient)
    assert cli.main(["generate", "x", "--region", "eu"]) == 2
    assert "not yet hosted in EU/EEA" in capsys.readouterr().err
    assert cli.main(["generate", "x", "--region", "eu", "--model", "flux-2-klein-9b"]) == 0
