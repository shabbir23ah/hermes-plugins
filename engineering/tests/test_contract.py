import json

import pytest

from orch.contract import (
    RESULT_SCHEMA,
    VERDICTS,
    ContractError,
    extract_json,
    parse_result,
    write_schema,
)


def good(**over):
    data = {
        "verdict": "pass", "commit": "abc1234", "summary": "ok",
        "findings": [], "evidence": ["pytest: ok"], "question": None,
    }
    data.update(over)
    return data


def fenced(data):
    return "```json\n" + json.dumps(data) + "\n```"


def test_extract_last_fenced_block_wins():
    text = f"first\n{fenced({'a': 1})}\nmiddle\n{fenced({'b': 2})}\ntrailing {{\"c\": 3}}"
    assert extract_json(text) == {"b": 2}


def test_extract_plain_trailing_object():
    text = 'I did things {not json} and finally {"a": 1}\n{"b": {"c": 2}}'
    assert extract_json(text) == {"b": {"c": 2}}


def test_extract_nested_braces_in_strings():
    obj = {"summary": 'has } and { and \\" quote', "n": {"x": "}"}}
    assert extract_json("noise " + json.dumps(obj)) == obj


def test_extract_no_json():
    with pytest.raises(ContractError, match="no JSON object found in worker output"):
        extract_json("nothing here {oops")


def test_parse_ok():
    r = parse_result(fenced(good()))
    assert r.verdict == "pass" and r.question is None
    assert r.to_dict() == good()


def test_parse_blocked_with_question_and_empty_commit():
    r = parse_result(fenced(good(verdict="blocked", commit="", question="which db?")))
    assert r.question == "which db?"


def test_validation_reports_all_problems():
    data = good(verdict="maybe", commit="XYZ", extra=1, question="why?")
    del data["summary"]
    with pytest.raises(ContractError) as ei:
        parse_result(fenced(data))
    msg = str(ei.value)
    assert "missing keys: summary" in msg
    assert "unexpected keys: extra" in msg
    assert "verdict must be one of" in msg
    assert "commit must be" in msg
    assert 'requires verdict "blocked"' in msg


def test_question_with_pass_rejected():
    with pytest.raises(ContractError, match="blocked"):
        parse_result(fenced(good(question="hm?")))


@pytest.mark.parametrize("commit", ["abc12", "ABCDEF1", "g" * 8, "a" * 41])
def test_bad_commit(commit):
    with pytest.raises(ContractError, match="commit"):
        parse_result(fenced(good(commit=commit)))


def test_limits_and_types():
    with pytest.raises(ContractError) as ei:
        parse_result(fenced(good(summary="", findings=["x"] * 101, evidence=[1, "y" * 2001])))
    msg = str(ei.value)
    assert "summary" in msg and "findings has more" in msg
    assert "evidence[0] must be a string" in msg and "evidence[1] is longer" in msg


def test_write_schema(tmp_path):
    out = write_schema(tmp_path / "s" / "schema.json")
    data = json.loads(out.read_text())
    assert data == RESULT_SCHEMA
    assert len(data["required"]) == 6
    assert data["additionalProperties"] is False
    assert data["properties"]["verdict"]["enum"] == list(VERDICTS)
    assert data["properties"]["question"]["type"] == ["string", "null"]
