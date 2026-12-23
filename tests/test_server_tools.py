"""Tests for the MCP tools generated from the OpenAPI spec."""

from urllib.parse import urlparse

import httpx
from fastmcp import Client

import server
from subscription import extract_tier_from_spec


def spec_operation_ids(spec: dict) -> set[str]:
    ids = set()
    for path_item in spec["paths"].values():
        for method in ["get", "post", "put", "delete", "patch"]:
            op = path_item.get(method)
            if isinstance(op, dict) and op.get("operationId"):
                ids.add(op["operationId"])
    return ids


async def test_all_spec_operations_become_tools(mcp_server, spec):
    tools = await mcp_server.get_tools()
    assert set(tools.keys()) == spec_operation_ids(spec)


async def test_every_tool_has_single_tier_tag(mcp_server, spec):
    tools = await mcp_server.get_tools()
    for name, tool in tools.items():
        tier_tags = [t for t in tool.tags if t.startswith("tier:")]
        assert len(tier_tags) == 1, f"{name}: {tier_tags}"


async def test_tier_tags_match_spec(mcp_server, spec):
    tools = await mcp_server.get_tools()
    # Map operationId -> path to compare against x-min-subscription
    op_to_path = {}
    for path, path_item in spec["paths"].items():
        for method in ["get", "post", "put", "delete", "patch"]:
            op = path_item.get(method)
            if isinstance(op, dict) and op.get("operationId"):
                op_to_path[op["operationId"]] = path

    for name, tool in tools.items():
        tier = extract_tier_from_spec(spec, op_to_path[name])
        expected = f"tier:{tier}" if tier else "tier:unknown"
        assert expected in tool.tags, f"{name}: expected {expected}, got {tool.tags}"


async def test_descriptions_use_short_descriptions_with_tier_prefix(mcp_server, spec):
    tools = await mcp_server.get_tools()
    for name, tool in tools.items():
        if name in server.SHORT_DESCRIPTIONS:
            expected_tail = server.SHORT_DESCRIPTIONS[name]
            assert tool.description.endswith(expected_tail), name
            # Tier-prefixed for every real endpoint
            assert tool.description.startswith("["), name


async def test_format_param_stripped_from_all_tools(mcp_server):
    tools = await mcp_server.get_tools()
    for name, tool in tools.items():
        params = tool.parameters or {}
        assert "format" not in params.get("properties", {}), name
        assert "format" not in params.get("required", []), name


async def test_output_schemas_stripped(mcp_server):
    tools = await mcp_server.get_tools()
    for name, tool in tools.items():
        assert tool.output_schema is None, name


async def test_non_format_parameters_preserved(mcp_server):
    tools = await mcp_server.get_tools()
    trade = tools["stock_snapshot_trade"]
    assert "symbol" in trade.parameters["properties"]
    expirations = tools["option_list_expirations"]
    assert "symbol" in expirations.parameters["properties"]


async def test_base_url_from_env(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"response": []})

    monkeypatch.setenv("THETADATA_BASE_URL", "http://example.test/v3")
    mcp = server.create_mcp_server(transport=httpx.MockTransport(handler))
    async with Client(mcp) as client:
        await client.call_tool("stock_list_symbols", {})
    assert urlparse(str(seen[-1].url)).netloc == "example.test"


async def test_base_url_arg_overrides_env(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"response": []})

    monkeypatch.setenv("THETADATA_BASE_URL", "http://env.example/v3")
    mcp = server.create_mcp_server(
        base_url="http://arg.example/v9", transport=httpx.MockTransport(handler)
    )
    async with Client(mcp) as client:
        await client.call_tool("stock_list_symbols", {})
    url = str(seen[-1].url)
    assert url.startswith("http://arg.example/v9/")
