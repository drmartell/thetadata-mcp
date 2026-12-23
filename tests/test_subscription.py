from subscription import extract_tier_from_spec, get_tier_tag


def _spec(paths: dict) -> dict:
    return {"paths": paths}


class TestExtractTierFromSpec:
    def test_path_level_tier(self):
        spec = _spec({"/stock/list/symbols": {"x-min-subscription": "free", "get": {}}})
        assert extract_tier_from_spec(spec, "/stock/list/symbols") == "free"

    def test_operation_level_tier(self):
        spec = _spec({"/foo": {"get": {"x-min-subscription": "standard"}}})
        assert extract_tier_from_spec(spec, "/foo") == "standard"

    def test_operation_level_takes_precedence_over_missing_path_level(self):
        spec = _spec(
            {
                "/foo": {
                    "x-min-subscription": "value",
                    "get": {"x-min-subscription": "standard"},
                }
            }
        )
        # Path-level wins when present (it applies to all methods)
        assert extract_tier_from_spec(spec, "/foo") == "value"

    def test_unknown_path_returns_none(self):
        assert extract_tier_from_spec(_spec({}), "/nope") is None

    def test_no_tier_returns_none(self):
        spec = _spec({"/foo": {"get": {"operationId": "foo"}}})
        assert extract_tier_from_spec(spec, "/foo") is None

    def test_checks_multiple_methods(self):
        spec = _spec({"/foo": {"post": {"x-min-subscription": "professional"}}})
        assert extract_tier_from_spec(spec, "/foo") == "professional"

    def test_real_spec_has_tiers(self, spec):
        """Every path in the shipped spec should resolve to a known tier."""
        known = {"free", "value", "standard", "professional"}
        for path in spec["paths"]:
            assert extract_tier_from_spec(spec, path) in known, path


class TestGetTierTag:
    def test_known_tier(self):
        assert get_tier_tag("free") == "tier:free"
        assert get_tier_tag("professional") == "tier:professional"

    def test_none(self):
        assert get_tier_tag(None) == "tier:unknown"

    def test_empty_string(self):
        assert get_tier_tag("") == "tier:unknown"
