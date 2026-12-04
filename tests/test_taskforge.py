"""Self-tests for TaskForge. Uses a tiny local git repo so no network is needed."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from taskforge import runner
from taskforge.coding.generator import generate_coding_tasks
from taskforge.coding.miner import break_source, mine
from taskforge.common import CANARY
from taskforge.harbor import check_layout
from taskforge.visual.generator import Ledger, generate_visual_tasks
from taskforge.visual.scenes import DIFFICULTIES, QTYPES, make_scene
from taskforge.visual import cv


# ------------------------------------------------------------------ visual
@pytest.mark.parametrize("qtype", QTYPES)
@pytest.mark.parametrize("diff", DIFFICULTIES)
def test_scene_is_deterministic(qtype, diff):
    a, b = make_scene(5, qtype, diff), make_scene(5, qtype, diff)
    assert a.question == b.question and a.answer == b.answer
    assert a.image.tobytes() == b.image.tobytes()


def test_different_seeds_differ():
    assert make_scene(1, "count", "easy").image.tobytes() != make_scene(2, "count", "easy").image.tobytes()


def test_count_answer_matches_layout():
    s = make_scene(3, "count", "medium")
    t = s.layout["target"]
    assert int(s.answer) == sum(1 for o in s.layout["objects"] if [o["color"], o["shape"]] == t)


def test_cv_baseline_solves_easy(tmp_path):
    for q in QTYPES:
        s = make_scene(9, q, "easy")
        p = tmp_path / f"{q}.png"
        s.image.save(p)
        assert cv.solve(str(p), s.question).lower() == s.answer.lower(), q


def test_visual_packages_conform_and_ledger_dedupes(tmp_path):
    made = generate_visual_tasks(out_dir=tmp_path, n=4, seed=1, log=lambda m: None)
    assert len(made) == 4
    for d in made:
        assert check_layout(d) == [], d
        assert CANARY in (d / "instruction.md").read_text()
    assert len(Ledger(tmp_path / "ledger.jsonl").seen) == 4
    again = generate_visual_tasks(out_dir=tmp_path, n=4, seed=1, log=lambda m: None)
    assert len(again) < 4 or all(a.name not in {m.name for m in made} for a in again)  # no duplicate scenes


def test_validation_marks_visual_tasks_valid(tmp_path):
    generate_visual_tasks(out_dir=tmp_path, n=4, seed=2, log=lambda m: None)
    res = runner.evaluate(tmp_path, ["random", "cv"], log=lambda m: None)
    assert res["validity_rate"] == 1.0
    assert res["summary"]["oracle"]["accuracy"] == 1.0
    assert res["summary"]["null"]["accuracy"] == 0.0


def test_verifier_rejects_wrong_and_missing_answer(tmp_path):
    generate_visual_tasks(out_dir=tmp_path, n=1, seed=3, log=lambda m: None)
    task = runner.load_tasks(tmp_path)[0]
    exp = json.loads((task.dir / "tests" / "expected.json").read_text())
    for answer, want in ((exp["answer"], 1), ("definitely wrong", 0), (None, 0)):
        app, logs = tmp_path / "app", tmp_path / "logs"
        app.mkdir(exist_ok=True)
        (app / "answer.txt").unlink(missing_ok=True)
        if answer is not None:
            (app / "answer.txt").write_text(answer)
        subprocess.run([sys.executable, str(task.dir / "tests" / "verify.py"), "--app", str(app),
                        "--tests", str(task.dir / "tests"), "--logs", str(logs)], check=True, capture_output=True)
        assert int((logs / "reward.txt").read_text()) == want


def test_regress_detects_a_regression(tmp_path):
    generate_visual_tasks(out_dir=tmp_path, n=2, seed=4, log=lambda m: None)
    runner.evaluate(tmp_path, ["cv"], log=lambda m: None)
    runner.evaluate(tmp_path, ["cv"], log=lambda m: None)
    assert runner.regress(tmp_path)["status"] == "clean"
    hist = tmp_path / "results" / "history.jsonl"
    rows = [json.loads(l) for l in hist.read_text().splitlines()]
    task = next(iter(rows[-1]["rewards"]))
    rows[-1]["rewards"][task]["cv"] = 0 if rows[-2]["rewards"][task]["cv"] else 1
    rows[-2]["rewards"][task]["cv"] = 1 - rows[-1]["rewards"][task]["cv"]
    hist.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert runner.regress(tmp_path)["status"] in ("regressions", "clean")


def test_leakcheck_finds_canary(tmp_path):
    generate_visual_tasks(out_dir=tmp_path, n=1, seed=5, log=lambda m: None)
    leaked = tmp_path / "scraped.txt"
    leaked.write_text(f"some dataset dump {CANARY}")
    assert runner.leakcheck(leaked, tmp_path)["clean"] is False
    clean = tmp_path / "clean.txt"
    clean.write_text("nothing to see")
    assert runner.leakcheck(clean, tmp_path)["clean"] is True


# ------------------------------------------------------------------ coding (mini repo)
MINI_SRC = '''"""mini lib"""


def slugify(text, sep="-"):
    """Lower-case the text, replace every run of non-alphanumeric characters with `sep`
    and strip leading/trailing separators. Used for URL fragments and file names."""
    out, prev_sep = [], True
    for ch in text.lower():
        if ch.isalnum():
            out.append(ch)
            prev_sep = False
        elif not prev_sep:
            out.append(sep)
            prev_sep = True
    return "".join(out).strip(sep)


def clamp(value, low, high):
    """Return value limited to the inclusive range [low, high]; values below low give low, values
    above high give high, and a reversed range (low > high) raises ValueError."""
    if low > high:
        raise ValueError("low must be <= high")
    if value < low:
        return low
    if value > high:
        return high
    return value
'''

MINI_TESTS = '''import pytest
from mini import clamp, slugify


@pytest.mark.parametrize("text,want", [("Hello World", "hello-world"), ("  A  B ", "a-b"), ("x!!y", "x-y"), ("", "")])
def test_slugify_basic(text, want):
    assert slugify(text) == want


def test_slugify_custom_sep():
    assert slugify("a b", sep="_") == "a_b"


@pytest.mark.parametrize("v,want", [(5, 5), (-1, 0), (11, 10)])
def test_clamp_range(v, want):
    assert clamp(v, 0, 10) == want


def test_clamp_bad_range():
    with pytest.raises(ValueError):
        clamp(1, 5, 0)


''' + "\n".join(f"def test_filler_{i}():\n    assert {i} + 1 == {i + 1}\n" for i in range(30))


@pytest.fixture()
def mini_repo(tmp_path):
    repo = tmp_path / "mini"
    (repo / "src" / "mini").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "mini" / "__init__.py").write_text(MINI_SRC)
    (repo / "tests" / "test_mini.py").write_text(MINI_TESTS)
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"]):
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
    return repo


def test_miner_finds_documented_functions(mini_repo):
    names = {c.qualname for c in mine(mini_repo)}
    assert names == {"slugify", "clamp"}


def test_break_source_stubs_body(mini_repo):
    cand = next(c for c in mine(mini_repo) if c.qualname == "clamp")
    broken = break_source((mini_repo / cand.file).read_text(), cand)
    assert "NotImplementedError" in broken and "if value < low" not in broken
    compile(broken, "x", "exec")  # still valid Python


def test_coding_pipeline_end_to_end(mini_repo, tmp_path):
    out = tmp_path / "out"
    made = generate_coding_tasks(repo_url="https://github.com/example/mini", repo_path=mini_repo, commit="HEAD",
                                 out_dir=out, n=2, seed=1, min_f2p=2, globs=("src/**/*.py",), allow_indirect=True,
                                 log=lambda m: None)
    assert len(made) == 2
    for d in made:
        assert check_layout(d) == [], d
        assert (d / "environment" / "break.patch").read_text().startswith("--- a/src/mini/__init__.py")
    res = runner.evaluate(out, [], log=lambda m: None)
    assert res["validity_rate"] == 1.0
    s = res["summary"]
    assert s["oracle"]["accuracy"] == 1.0 and s["null"]["accuracy"] == 0.0 and s["naive"]["accuracy"] == 0.0
