"""End-to-end tool-call tests: MCP client -> generated tool -> mocked ThetaData backend."""

import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError


def _backend(payload, status=200):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, json=payload)

    return seen, handler


async def test_snapshot_trade_returns_unwrapped_rows(server_with_backend):
    rows = [{"symbol": "AAPL", "price": 250.5, "size": 100}]
    seen, handler = _backend({"response": rows})
    async with Client(server_with_backend(handler)) as client:
        result = await client.call_tool("stock_snapshot_trade", {"symbol": "AAPL"})
    assert result.data == {"result": rows}


async def test_request_url_has_symbol_and_injected_params(server_with_backend):
    seen, handler = _backend({"response": []})
    async with Client(server_with_backend(handler)) as client:
        await client.call_tool("stock_snapshot_trade", {"symbol": "AAPL"})
    url = str(seen[-1].url)
    assert urlparse(url).path == "/v3/stock/snapshot/trade"
    params = parse_qs(urlparse(url).query)
    assert params["symbol"] == ["AAPL"]
    # DateTransformTransport injects these on every request
    assert params["start_date"] == params["end_date"]
    assert params["format"] == ["json_new"]


async def test_explicit_dates_are_forwarded(server_with_backend):
    seen, handler = _backend({"response": []})
    async with Client(server_with_backend(handler)) as client:
        await client.call_tool(
            "stock_history_ohlc",
            {"symbol": "MSFT", "start_date": "2024-01-02", "end_date": "2024-01-05"},
        )
    params = parse_qs(urlparse(str(seen[-1].url)).query)
    assert params["start_date"] == ["2024-01-02"]
    assert params["end_date"] == ["2024-01-05"]


async def test_path_parameter_substitution(server_with_backend):
    seen, handler = _backend({"response": []})
    async with Client(server_with_backend(handler)) as client:
        await client.call_tool("option_list_strikes", {"symbol": "SPY", "expiration": "2025-01-17"})
    url = str(seen[-1].url)
    assert "/v3/option/list/strikes" in url
    params = parse_qs(urlparse(url).query)
    assert params["symbol"] == ["SPY"]
    assert params["expiration"] == ["2025-01-17"]


async def test_backend_500_raises_tool_error(server_with_backend):
    seen, handler = _backend({"error": "boom"}, status=500)
    async with Client(server_with_backend(handler)) as client:
        with pytest.raises(ToolError):
            await client.call_tool("stock_list_symbols", {})


async def test_missing_required_param_is_forwarded(server_with_backend):
    """FastMCP doesn't enforce required params; the request goes out without them."""
    seen, handler = _backend({"response": []})
    async with Client(server_with_backend(handler)) as client:
        await client.call_tool("stock_snapshot_trade", {})
    params = parse_qs(urlparse(str(seen[-1].url)).query)
    assert "symbol" not in params


async def test_unwrap_visible_through_tool_result(server_with_backend):
    """{"response": [...]} from the backend arrives unwrapped in the tool result."""
    payload = {"response": [{"symbol": "A"}, {"symbol": "AA"}]}
    seen, handler = _backend(payload)
    async with Client(server_with_backend(handler)) as client:
        result = await client.call_tool("stock_list_symbols", {})
    text = result.content[0].text
    assert json.loads(text)["result"] == payload["response"]
