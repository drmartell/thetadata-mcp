import datetime
from urllib.parse import parse_qs, urlparse

import httpx

from server import DateTransformTransport

YESTERDAY = (datetime.datetime.now() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")


def _make_client(handler):
    return httpx.AsyncClient(
        base_url="http://testserver/v3",
        transport=DateTransformTransport(httpx.MockTransport(handler)),
    )


def _ok(request):
    return httpx.Response(200, json={"response": []})


def _capture():
    seen = []

    def handler(request):
        seen.append(request)
        return _ok(request)

    return seen, handler


async def get_params(client, url, seen):
    await client.get(url)
    return parse_qs(urlparse(str(seen[-1].url)).query)


class TestDateInjection:
    async def test_no_dates_defaults_to_yesterday(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/stock/list/symbols", seen)
        assert params["start_date"] == [YESTERDAY]
        assert params["end_date"] == [YESTERDAY]

    async def test_start_only_mirrors_to_end(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/x?start_date=2024-01-02", seen)
        assert params["start_date"] == ["2024-01-02"]
        assert params["end_date"] == ["2024-01-02"]

    async def test_end_only_mirrors_to_start(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/x?end_date=2024-03-04", seen)
        assert params["start_date"] == ["2024-03-04"]
        assert params["end_date"] == ["2024-03-04"]

    async def test_both_dates_unchanged(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/x?start_date=2024-01-02&end_date=2024-01-05", seen)
        assert params["start_date"] == ["2024-01-02"]
        assert params["end_date"] == ["2024-01-05"]

    async def test_other_params_preserved(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/x?symbol=AAPL&start_date=2024-01-02", seen)
        assert params["symbol"] == ["AAPL"]


class TestFormatInjection:
    async def test_missing_format_becomes_json_new(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/x", seen)
        assert params["format"] == ["json_new"]

    async def test_json_format_rewritten_to_json_new(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/x?format=json", seen)
        assert params["format"] == ["json_new"]

    async def test_other_format_preserved(self):
        seen, handler = _capture()
        async with _make_client(handler) as client:
            params = await get_params(client, "/x?format=csv", seen)
        assert params["format"] == ["csv"]


class TestResponseUnwrapping:
    async def test_sole_response_key_unwrapped(self):
        payload = {"response": [{"symbol": "AAPL"}]}

        def handler(request):
            return httpx.Response(200, json=payload)

        async with _make_client(handler) as client:
            resp = await client.get("/x")
        assert resp.json() == [{"symbol": "AAPL"}]

    async def test_multi_key_dict_not_unwrapped(self):
        payload = {"response": [1, 2], "meta": {"page": 1}}

        def handler(request):
            return httpx.Response(200, json=payload)

        async with _make_client(handler) as client:
            resp = await client.get("/x")
        assert resp.json() == payload

    async def test_non_dict_json_not_unwrapped(self):
        payload = [{"a": 1}]

        def handler(request):
            return httpx.Response(200, json=payload)

        async with _make_client(handler) as client:
            resp = await client.get("/x")
        assert resp.json() == payload

    async def test_non_json_response_passes_through(self):
        def handler(request):
            return httpx.Response(200, text="symbol\nAAPL\n", headers={"content-type": "text/csv"})

        async with _make_client(handler) as client:
            resp = await client.get("/x")
        assert resp.text == "symbol\nAAPL\n"

    async def test_invalid_json_passes_through(self):
        def handler(request):
            return httpx.Response(
                200, content=b"not-json{", headers={"content-type": "application/json"}
            )

        async with _make_client(handler) as client:
            resp = await client.get("/x")
        assert resp.content == b"not-json{"

    async def test_unwrap_preserves_status_code(self):
        def handler(request):
            return httpx.Response(404, json={"response": {"error": "not found"}})

        async with _make_client(handler) as client:
            resp = await client.get("/x")
        assert resp.status_code == 404
        assert resp.json() == {"error": "not found"}
