import sys

import generate_endpoint_docs as gen


def _spec(paths: dict) -> dict:
    return {"paths": paths}


class TestExtractEndpointsByTier:
    def test_groups_by_path_level_tier(self):
        spec = _spec(
            {
                "/stock/list/symbols": {
                    "x-min-subscription": "free",
                    "get": {"summary": "Symbols"},
                },
                "/option/history/greeks": {
                    "x-min-subscription": "professional",
                    "get": {"summary": "Greeks"},
                },
            }
        )
        tiers = gen.extract_endpoints_by_tier(spec)
        assert [e["path"] for e in tiers["free"]] == ["/stock/list/symbols"]
        assert [e["path"] for e in tiers["professional"]] == ["/option/history/greeks"]

    def test_operation_level_tier_overrides_path_level(self):
        spec = _spec(
            {
                "/x": {
                    "x-min-subscription": "free",
                    "get": {"x-min-subscription": "standard", "summary": "S"},
                }
            }
        )
        tiers = gen.extract_endpoints_by_tier(spec)
        assert "free" not in tiers
        assert tiers["standard"][0]["path"] == "/x"

    def test_summary_falls_back_to_description_first_line(self):
        spec = _spec(
            {
                "/x": {
                    "x-min-subscription": "free",
                    "get": {"description": "First line.\nSecond line."},
                }
            }
        )
        tiers = gen.extract_endpoints_by_tier(spec)
        assert tiers["free"][0]["summary"] == "First line."

    def test_endpoints_without_tier_skipped(self):
        spec = _spec({"/x": {"get": {"summary": "No tier"}}})
        assert gen.extract_endpoints_by_tier(spec) == {}

    def test_malformed_path_items_skipped(self):
        spec = _spec({"/bad": "not-a-dict", "/good": {"x-min-subscription": "free"}})
        tiers = gen.extract_endpoints_by_tier(spec)
        # "/good" has tier but no operations -> synthetic GET entry
        assert tiers["free"][0]["path"] == "/good"
        assert all(e["path"] != "/bad" for e in tiers["free"])

    def test_real_spec_covers_all_tiers(self, spec):
        tiers = gen.extract_endpoints_by_tier(spec)
        for tier in ["free", "value", "standard", "professional"]:
            assert tiers[tier], f"no endpoints for {tier}"


class TestGenerateMarkdown:
    def test_category_ordering_and_tier_heading(self):
        endpoints = [
            {"path": "/index/list/symbols", "summary": "Idx"},
            {"path": "/stock/list/symbols", "summary": "Stocks"},
            {"path": "/option/list/symbols", "summary": "Opts"},
            {"path": "/calendar/open_today", "summary": "Cal"},
        ]
        md = gen.generate_markdown("value", endpoints)
        assert md.startswith("# API Endpoints Value Tier")
        order = [
            md.index("#### Stock"),
            md.index("#### Option"),
            md.index("#### Index"),
            md.index("#### Calendar"),
        ]
        assert order == sorted(order)

    def test_summary_included_when_present(self):
        md = gen.generate_markdown("free", [{"path": "/stock/list/symbols", "summary": "Symbols"}])
        assert "- `/stock/list/symbols` - Symbols" in md

    def test_no_summary_omits_dash_description(self):
        md = gen.generate_markdown("free", [{"path": "/stock/list/symbols", "summary": ""}])
        assert "- `/stock/list/symbols`\n" in md or md.endswith("- `/stock/list/symbols`")

    def test_unknown_category_excluded(self):
        md = gen.generate_markdown(
            "free", [{"path": "/other/thing", "summary": "X"}, {"path": "/stock/a", "summary": "S"}]
        )
        assert "/other/thing" not in md
        assert "/stock/a" in md


class TestMain:
    def test_generates_cumulative_tier_files(self, tmp_path, monkeypatch):
        spec = _spec(
            {
                "/stock/free": {"x-min-subscription": "free", "get": {"summary": "F"}},
                "/stock/value": {"x-min-subscription": "value", "get": {"summary": "V"}},
                "/stock/std": {"x-min-subscription": "standard", "get": {"summary": "S"}},
                "/stock/pro": {"x-min-subscription": "professional", "get": {"summary": "P"}},
            }
        )
        spec_path = tmp_path / "spec.yaml"
        import yaml

        spec_path.write_text(yaml.safe_dump(spec))
        out = tmp_path / "docs"
        monkeypatch.setattr(
            sys, "argv", ["prog", "--spec", str(spec_path), "--output-dir", str(out)]
        )
        gen.main()

        free = (out / "endpoints_free.md").read_text()
        value = (out / "endpoints_value.md").read_text()
        standard = (out / "endpoints_standard.md").read_text()
        pro = (out / "endpoints_professional.md").read_text()

        assert "/stock/free" in free and "/stock/value" not in free
        assert "/stock/free" in value and "/stock/value" in value
        assert "/stock/std" not in value
        assert "/stock/std" in standard and "/stock/pro" not in standard
        assert "/stock/pro" in pro

    def test_regenerated_docs_match_checked_in_files(self, tmp_path, monkeypatch):
        """The committed endpoints_by_subscription docs are up to date with the spec."""
        out = tmp_path / "docs"
        monkeypatch.setattr(sys, "argv", ["prog", "--output-dir", str(out)])
        gen.main()

        for tier in ["free", "value", "standard", "professional"]:
            generated = (out / f"endpoints_{tier}.md").read_text()
            checked_in = gen.Path(f"endpoints_by_subscription/endpoints_{tier}.md").read_text()
            assert generated == checked_in, (
                f"endpoints_{tier}.md is stale; run generate_endpoint_docs.py"
            )
