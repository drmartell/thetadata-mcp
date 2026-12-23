"""Keep evals/dataset.json honest: every expected tool must exist in the real tool list."""

import json
from pathlib import Path

DATASET_PATH = Path(__file__).parent.parent / "evals" / "dataset.json"


def _load_cases():
    return json.loads(DATASET_PATH.read_text())


def test_dataset_exists_and_is_nonempty():
    cases = _load_cases()
    assert len(cases) >= 20


def test_cases_have_required_fields():
    for i, case in enumerate(_load_cases()):
        assert isinstance(case.get("prompt"), str) and case["prompt"].strip(), i
        assert "expected_tool" in case, i
        assert isinstance(case.get("acceptable_alternatives", []), list), i


async def test_expected_tools_exist_in_tool_list(mcp_server):
    tools = await mcp_server.get_tools()
    for case in _load_cases():
        expected = case["expected_tool"]
        if expected is not None:
            assert expected in tools, f"{expected!r} not a real tool: {case['prompt'][:60]}"
        for alt in case.get("acceptable_alternatives", []):
            assert alt in tools, f"{alt!r} not a real tool: {case['prompt'][:60]}"


def test_dataset_covers_major_tool_families():
    cases = _load_cases()
    expected = {c["expected_tool"] for c in cases if c["expected_tool"]}
    for family in ["stock_", "option_", "index_", "calendar_"]:
        assert any(t.startswith(family) for t in expected), family


def test_dataset_has_no_tool_cases():
    cases = _load_cases()
    assert any(c["expected_tool"] is None for c in cases)
