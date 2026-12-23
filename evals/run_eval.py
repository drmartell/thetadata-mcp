#!/usr/bin/env python3
"""Tool-selection eval for the Theta Data MCP server.

Presents the server's real tool list (names + descriptions, exactly as an MCP
client sees them) to an LLM and scores whether it picks the expected tool for
each natural-language prompt in dataset.json.

Usage:
    uv sync --group eval
    uv run python evals/run_eval.py                        # auto-detect provider
    uv run python evals/run_eval.py --provider anthropic --model claude-haiku-4-5
    uv run python evals/run_eval.py --limit 5 --verbose --output results.json

Environment:
    OPENAI_API_KEY      OpenAI or any OpenAI-compatible endpoint
    OPENAI_BASE_URL     optional, for OpenAI-compatible endpoints
    ANTHROPIC_API_KEY   Anthropic
    EVAL_MODEL          default model name (overridden by --model)
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

DATASET_PATH = Path(__file__).parent / "dataset.json"

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5",
}

SYSTEM_PROMPT = """\
You are given a list of MCP tools for the Theta Data market-data API and a user
request. Choose the single best tool to satisfy the request.

Respond with ONLY a JSON object on one line:
  {"tool": "<tool_name>", "reason": "<one short sentence>"}
Use {"tool": null, "reason": "..."} if no tool fits the request.
Do not include any other text."""


def build_tool_catalog(tools: dict) -> list[dict]:
    """Reduce each tool to what a model needs for selection: name + description."""
    return [
        {"name": name, "description": (tool.description or "").strip()}
        for name, tool in sorted(tools.items())
    ]


def user_prompt(catalog: list[dict], prompt: str) -> str:
    return (
        "TOOLS:\n"
        + json.dumps(catalog, indent=1)
        + f'\n\nUSER REQUEST:\n"{prompt}"\n\nJSON answer:'
    )


def parse_answer(text: str) -> str | None:
    """Extract the tool name from the model's JSON answer."""
    text = text.strip()
    # Tolerate markdown fences
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    tool = data.get("tool")
    return tool if isinstance(tool, str) and tool else None


async def call_openai(catalog: list[dict], prompt: str, model: str) -> str:
    try:
        from openai import AsyncOpenAI
    except ImportError:
        sys.exit("openai package missing. Run: uv sync --group eval")
    client = AsyncOpenAI()
    resp = await client.chat.completions.create(
        model=model,
        temperature=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt(catalog, prompt)},
        ],
    )
    return resp.choices[0].message.content or ""


async def call_anthropic(catalog: list[dict], prompt: str, model: str) -> str:
    try:
        import anthropic
    except ImportError:
        sys.exit("anthropic package missing. Run: uv sync --group eval")
    client = anthropic.AsyncAnthropic()
    resp = await client.messages.create(
        model=model,
        max_tokens=150,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt(catalog, prompt)}],
    )
    return "".join(b.text for b in resp.content if b.type == "text")


def detect_provider() -> str:
    import os

    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    sys.exit(
        "No provider credentials found. Set OPENAI_API_KEY or ANTHROPIC_API_KEY, "
        "or pass --provider with the matching key set."
    )


async def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--provider", choices=["openai", "anthropic"])
    parser.add_argument("--model", help="Model name (default per provider or EVAL_MODEL)")
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--limit", type=int, help="Only run the first N cases")
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.0,
        help="Fail (exit 1) if accuracy is below this fraction",
    )
    parser.add_argument("--output", type=Path, help="Write full results JSON here")
    parser.add_argument("--verbose", action="store_true", help="Show model answers")
    args = parser.parse_args()

    provider = args.provider or detect_provider()
    import os

    model = args.model or os.getenv("EVAL_MODEL") or DEFAULT_MODELS[provider]
    call = call_openai if provider == "openai" else call_anthropic

    import server

    mcp = server.create_mcp_server()
    tools = await mcp.get_tools()
    catalog = build_tool_catalog(tools)

    cases = json.loads(args.dataset.read_text())
    if args.limit:
        cases = cases[: args.limit]

    print(f"Provider: {provider}  Model: {model}  Tools: {len(catalog)}  Cases: {len(cases)}\n")

    results = []
    passed = 0
    for i, case in enumerate(cases, 1):
        expected = case["expected_tool"]
        acceptable = [expected] + case.get("acceptable_alternatives", []) if expected else [None]
        raw = await call(catalog, case["prompt"], model)
        predicted = parse_answer(raw)
        # A prediction that names a non-existent tool counts as a miss
        ok = predicted in acceptable or (expected is None and predicted not in tools)
        passed += ok
        results.append(
            {
                "prompt": case["prompt"],
                "expected": expected,
                "predicted": predicted,
                "raw_answer": raw,
                "pass": ok,
            }
        )
        mark = "PASS" if ok else "FAIL"
        line = f"{i:>3}. [{mark}] {case['prompt'][:70]}"
        if not ok:
            line += f"  (expected {expected}, got {predicted})"
        print(line)
        if args.verbose:
            print(f"     model: {raw.strip()[:120]}")

    accuracy = passed / len(cases) if cases else 0.0
    print(f"\nAccuracy: {passed}/{len(cases)} = {accuracy:.1%}")

    if args.output:
        args.output.write_text(
            json.dumps(
                {"provider": provider, "model": model, "accuracy": accuracy, "results": results},
                indent=2,
            )
        )
        print(f"Wrote {args.output}")

    return 1 if accuracy < args.threshold else 0


if __name__ == "__main__":
    import asyncio

    sys.exit(asyncio.run(main()))
