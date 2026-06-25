import os, pytest

LIVE = os.environ.get("PG_DSN") and os.environ.get("OLLAMA_HOST") and os.environ.get("ACTIVE_EMBED_MODEL")
pytestmark = pytest.mark.skipif(not LIVE, reason="нужны БД + Ollama + ACTIVE_EMBED_MODEL")


def test_build_configs_and_run(capsys):
    from eval_harness import build_configs, load_golden, run_ablation
    configs, baseline = build_configs()
    assert any(c.name == baseline for c in configs)
    run_ablation(configs, load_golden("golden_set.yaml"), baseline=baseline)  # must not raise
    out = capsys.readouterr().out
    assert "nDCG@10" in out      # matrix printed end-to-end (numbers ~0 on unlabeled golden — expected)
