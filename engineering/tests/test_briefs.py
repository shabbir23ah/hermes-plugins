from pathlib import Path

import pytest

from orch import briefs, gitutil
from orch.errors import ValidationError
from orch.roles import role_from_dict

STAGES = ["dev", "audit", "qa"]


def mk(name, access, **extra):
    return role_from_dict({
        "name": name, "version": 1, "description": "d", "harness": "command", "command": ["true"],
        "access": access, "soul": "s", "instructions": "i", **extra,
    })


ROLES = {"dev": mk("dev", "write"), "audit": mk("audit", "read-only"), "qa": mk("qa", "test-only")}


def check(raw):
    return briefs.validate_briefs(raw, stages=STAGES, roles_by_name=ROLES)


def commit(repo: Path, msg="c"):
    return gitutil.commit_all(repo, msg)


PLAN = """# Plan

## TODO 1
one

## TODO 2: Admin
two
### Sub a
sub text
#### Deep
deep text
### Sub b
sub b text

## TODO 3
three
```
# not a heading
```
tail
"""


# ---- validation ----

def test_none_and_empty():
    assert check(None) == {}
    assert check({}) == {}
    assert check({"dev": None}) == {}


@pytest.mark.parametrize("raw, msg", [
    ({"ghost": {"text": "x"}}, "not a stage"),
    ({"dev": {"text": "x", "file": "a.md"}}, "either text or file"),
    ({"dev": {"test_commands": ["x"]}}, "only allowed for test-only"),
    ({"dev": {"file": "../a.md"}}, "no '..'"),
    ({"dev": {"file": "docs/../a.md"}}, "no '..'"),
    ({"dev": {"file": "/etc/a.md"}}, "relative path"),
    ({"dev": {"file": "docs/a.txt"}}, ".md"),
    ({"dev": {"file": "docs/a.txt#x.md"}}, ".md"),
    ({"dev": {"file": "a.md#"}}, "anchor"),
    ({"dev": {"text": "   "}}, "non-empty"),
    ({"dev": {"text": "x" * 20001}}, "at most"),
    ({"dev": {"nope": 1}}, "unknown key"),
    ({"qa": {"test_commands": [" "]}}, "non-empty strings"),
    ({"qa": {"test_commands": ["x"] * 21}}, "at most 20"),
    ({"qa": {"test_commands": "x"}}, "list"),
    ("nope", "mapping"),
    ({"dev": "text"}, "mapping"),
])
def test_validation_errors(raw, msg):
    with pytest.raises(ValidationError, match=msg):
        check(raw)


def test_valid_forms():
    out = check({
        "dev": {"file": "docs/plans/a.md#todo-3"},
        "audit": {"text": "  look  "},
        "qa": {"test_commands": [" bash x {base} "]},
    })
    assert out["dev"] == {"file": "docs/plans/a.md", "anchor": "todo-3"}
    assert out["audit"] == {"text": "look"}
    assert out["qa"] == {"test_commands": ["bash x {base}"]}


# ---- resolve ----

def resolve(raw, repo, ref=None):
    return briefs.resolve_briefs(
        raw, repo_dir=repo, ref=ref or gitutil.head(repo), stages=STAGES, roles_by_name=ROLES,
    )


def test_resolve_text_and_tests(git_repo):
    out = resolve({"dev": {"text": "do it"}, "qa": {"test_commands": ["t"]}}, git_repo)
    assert out["dev"] == {"source": "text", "file": None, "anchor": None, "text": "do it", "test_commands": []}
    assert out["qa"]["source"] == "none" and out["qa"]["text"] == "" and out["qa"]["test_commands"] == ["t"]
    assert resolve(None, git_repo) == {}


def test_resolve_file_pinned_to_ref(git_repo):
    (git_repo / "docs").mkdir()
    (git_repo / "docs" / "p.md").write_text("v1 text\n")
    ref = commit(git_repo)
    (git_repo / "docs" / "p.md").write_text("v2 text\n")  # changed afterwards, uncommitted
    out = resolve({"dev": {"file": "docs/p.md"}}, git_repo, ref)
    assert out["dev"]["text"] == "v1 text"
    assert out["dev"]["source"] == "file" and out["dev"]["file"] == "docs/p.md" and out["dev"]["anchor"] is None
    commit(git_repo)
    assert resolve({"dev": {"file": "docs/p.md"}}, git_repo, ref)["dev"]["text"] == "v1 text"


def test_resolve_missing_file(git_repo):
    ref = gitutil.head(git_repo)
    with pytest.raises(ValidationError) as e:
        resolve({"dev": {"file": "docs/nope.md"}}, git_repo, ref)
    assert str(e.value) == f"dev: brief file not found at {ref[:10]}: docs/nope.md"


def test_anchor_sections(git_repo):
    (git_repo / "plan.md").write_text(PLAN)
    ref = commit(git_repo)

    def sec(anchor):
        return resolve({"dev": {"file": f"plan.md#{anchor}"}}, git_repo, ref)["dev"]["text"]

    assert sec("todo-1") == "## TODO 1\none"
    two = sec("todo-2-admin")
    assert two.startswith("## TODO 2: Admin") and "### Sub a" in two and "#### Deep" in two
    assert "deep text" in two and "sub b text" in two and "three" not in two
    assert sec("sub-a") == "### Sub a\nsub text\n#### Deep\ndeep text"  # stops at same-level heading
    assert sec("deep") == "#### Deep\ndeep text"
    three = sec("todo-3")
    assert "# not a heading" in three and three.endswith("tail")
    assert sec("plan").startswith("# Plan") and "three" in sec("plan")


def test_anchor_missing_lists_slugs(git_repo):
    (git_repo / "plan.md").write_text(PLAN)
    ref = commit(git_repo)
    with pytest.raises(ValidationError) as e:
        resolve({"dev": {"file": "plan.md#nope"}}, git_repo, ref)
    msg = str(e.value)
    assert "anchor #nope not found" in msg and "todo-1" in msg and "todo-2-admin" in msg
    assert "not-a-heading" not in msg  # fenced code is not a heading


def test_anchor_slug_list_capped_at_ten(git_repo):
    (git_repo / "many.md").write_text("".join(f"## H{i}\nx\n" for i in range(15)))
    ref = commit(git_repo)
    with pytest.raises(ValidationError) as e:
        resolve({"dev": {"file": "many.md#zz"}}, git_repo, ref)
    assert "h9" in str(e.value) and "h10" not in str(e.value)


def test_oversize_resolved_text(git_repo):
    (git_repo / "big.md").write_text("x" * 40001)
    ref = commit(git_repo)
    with pytest.raises(ValidationError, match="narrower #anchor"):
        resolve({"dev": {"file": "big.md"}}, git_repo, ref)
    (git_repo / "ok.md").write_text("x" * 40000)
    ref = commit(git_repo)
    assert len(resolve({"dev": {"file": "ok.md"}}, git_repo, ref)["dev"]["text"]) == 40000


# ---- effective role ----

def test_effective_role():
    state = {"briefs": {"qa": {"source": "none", "text": "", "test_commands": ["a {base}", "b"]}}}
    eff = briefs.effective_role(ROLES["qa"], state)
    assert eff.test_commands == ("a {base}", "b") and ROLES["qa"].test_commands == ()
    with pytest.raises(ValidationError) as e:
        briefs.effective_role(ROLES["qa"], {})
    assert str(e.value) == "qa: no test commands; add them to this task's qa brief"
    assert briefs.effective_role(ROLES["dev"], {"briefs": {}}) is ROLES["dev"]
    own = mk("qa2", "test-only", test_commands=["own"])
    assert briefs.effective_role(own, {}).test_commands == ("own",)
    assert briefs.effective_role(own, {"briefs": {"qa2": {"test_commands": ["x"]}}}).test_commands == ("x",)


def test_describe():
    assert briefs.describe({"source": "file", "file": "a.md", "anchor": "x"}) == "file a.md#x"
    assert briefs.describe({"source": "text", "text": "hello\nworld"}) == "text hello world"
    assert briefs.describe({"source": "none"}) == "none"
    assert len(briefs.describe({"source": "text", "text": "y" * 200})) == len("text ") + 80


def test_git_is_unused_by_text_only(tmp_path):
    # text briefs never touch git, so a non-repo dir is fine
    out = briefs.resolve_briefs({"dev": {"text": "x"}}, repo_dir=tmp_path, ref="deadbeef", stages=STAGES, roles_by_name=ROLES)
    assert out["dev"]["text"] == "x"
