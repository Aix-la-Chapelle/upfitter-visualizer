import logging

from upfitter_viz import cli


class DummyClient:
    def __init__(self, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def generate(self, prompt, **kw):
        class R:
            saved_to, task_id, seconds, cost = "out/x.jpg", "t", 1.0, 0.75
            region, polling_host, delivery_host = "global", "api.example", "delivery.example"
        return R()


def test_v_hides_http_lines_and_vv_shows_them(monkeypatch):
    monkeypatch.setattr(cli, "BFLClient", DummyClient)
    assert cli.main(["generate", "x", "-v"]) == 0
    assert logging.getLogger("httpx").level == logging.WARNING  # no signed URLs in logs
    assert cli.main(["generate", "x", "-vv"]) == 0
    assert logging.getLogger("httpx").level == logging.INFO
