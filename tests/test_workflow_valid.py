import os, yaml


def test_workflow_in_place_and_valid():
    path = ".github/workflows/retrieval-eval.yml"
    assert os.path.exists(path), "workflow not moved into .github/workflows/"
    assert not os.path.exists("retrieval-eval.yml"), "root copy should be removed"
    wf = yaml.safe_load(open(path, encoding="utf-8"))
    assert wf["name"] == "retrieval-eval"
    # PyYAML parses the GitHub Actions `on:` key as the boolean True (YAML 1.1 quirk).
    on_block = wf.get("on", wf.get(True))
    paths = on_block["pull_request"]["paths"]
    assert "curator/**" in paths and "eval_harness.py" in paths and "test_retrieval.py" in paths
