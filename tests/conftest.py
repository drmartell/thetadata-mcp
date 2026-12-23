import httpx
import pytest

import server


@pytest.fixture(scope="session")
def spec() -> dict:
    """The real OpenAPI spec loaded from the repo."""
    return server.load_openapi_spec()


@pytest.fixture(scope="session")
def mcp_server():
    """The real MCP server built from the OpenAPI spec."""
    return server.create_mcp_server()


@pytest.fixture
def server_with_backend():
    """Factory: build an MCP server whose ThetaData backend is a MockTransport.

    The handler is wrapped in DateTransformTransport, so callers see the
    rewritten request (injected dates/format) the real backend would receive.
    """

    def factory(handler):
        return server.create_mcp_server(transport=httpx.MockTransport(handler))

    return factory
