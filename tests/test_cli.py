import json

from audience.cli import main
from audience.schemas import Envelope
from conftest import write_input

# Synthetic TEST lines (not real people). Used only to exercise the pipeline offline.
MANUAL_LINES = [
    {"url": "https://reddit.com/r/gimp/comments/t1/a", "excerpt": "I can't learn gimp quickly. It is hard to learn for photos edit beginners.", "title": "t1"},
    {"url": "https://quora.com/q/t2", "excerpt": "Why is gimp so hard to learn? I want to edit photos but the tutorials are confusing.", "title": "t2"},
    {"url": "https://youtube.com/watch?v=t3", "excerpt": "Gimp is hard to learn for a photo editing beginner, this tutorial helps.", "title": "t3"},
    {"url": "https://reddit.com/r/photography/comments/t4/b", "excerpt": "I struggle with gimp when I try to retouch photos, it is hard to learn.", "title": "t4"},
]


def _manual(folder, lines=MANUAL_LINES):
    (folder / "manual_sources.gimp.jsonl").write_text(
        "\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")


def test_end_to_end_offline_run_produces_valid_report(workspace, tmp_path_factory, capsys):
    _manual(workspace)
    out = tmp_path_factory.mktemp("out")
    code = main(["run", "--input", str(write_input(workspace)), "--out", str(out),
                 "--adapters", "manual", "--cache-dir", str(out / "cache")])
    assert code == 0, capsys.readouterr()
    (run_dir,) = list(out.glob("gimp-*"))
    env = Envelope.model_validate_json((run_dir / "report.json").read_text())
    assert env.schema_version == "1.0"
    assert env.status in ("complete", "partial")
    assert env.data.pain_points and env.data.coverage.evidence_kept == 4
    assert any("not population estimates" in x for x in env.limitations)
    assert all(k.baseline is None and k.target is None for o in env.data.content_opportunities for k in o.kpis)
    assert (run_dir / "summary.md").read_text().startswith("# Audience & Channel Intelligence: gimp")
    assert main(["validate", str(run_dir / "report.json")]) == 0


def test_empty_evidence_gives_failed_and_exit_1(workspace, tmp_path_factory):
    _manual(workspace, lines=[])
    out = tmp_path_factory.mktemp("out")
    code = main(["run", "--input", str(write_input(workspace)), "--out", str(out),
                 "--adapters", "manual", "--cache-dir", str(out / "cache")])
    assert code == 1
    (run_dir,) = list(out.glob("gimp-*"))
    assert json.loads((run_dir / "report.json").read_text())["status"] == "failed"


def test_missing_manual_file_is_partial_not_crash(workspace, tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    code = main(["run", "--input", str(write_input(workspace)), "--out", str(out),
                 "--adapters", "manual", "--cache-dir", str(out / "cache")])
    assert code == 1  # no evidence at all -> failed
    (run_dir,) = list(out.glob("gimp-*"))
    env = json.loads((run_dir / "report.json").read_text())
    assert env["data"]["coverage"]["adapters"]["manual"] == "error"


def test_invalid_input_exits_2(workspace, capsys):
    bad = workspace / "bad.json"
    bad.write_text('{"product_id": "gimp"}')
    assert main(["run", "--input", str(bad), "--out", str(workspace / "o")]) == 2


def test_missing_use_cases_and_no_facts_exits_2(workspace, capsys):
    # Profile with no fact features and no override use cases.
    p = workspace / "poc01" / "gimp.product_profile.json"
    data = json.loads(p.read_text())
    data["features"] = []
    p.write_text(json.dumps(data))
    inp = write_input(workspace, overrides={"category": "image editor", "customer_problems": ["x"]})
    assert main(["run", "--input", str(inp), "--out", str(workspace / "o"),
                 "--adapters", "manual"]) == 2


def test_validate_rejects_tampered_report(workspace, tmp_path_factory):
    _manual(workspace)
    out = tmp_path_factory.mktemp("out")
    main(["run", "--input", str(write_input(workspace)), "--out", str(out),
          "--adapters", "manual", "--cache-dir", str(out / "cache")])
    (run_dir,) = list(out.glob("gimp-*"))
    report = json.loads((run_dir / "report.json").read_text())
    if report["data"]["pain_points"]:
        report["data"]["pain_points"][0]["quotes"] = ["a quote nobody wrote"]
        path = run_dir / "tampered.json"
        path.write_text(json.dumps(report))
        assert main(["validate", str(path)]) == 1


def test_unknown_adapter_exits_2(workspace):
    assert main(["run", "--input", str(write_input(workspace)), "--out", str(workspace / "o"),
                 "--adapters", "carrier-pigeon"]) == 2
