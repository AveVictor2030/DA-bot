"""`reelscan analyze <url-or-file> --out out/` and `reelscan render out/report.json` (SPEC § 8)."""

import argparse
import sys
from pathlib import Path

from reelscan.config import Settings, load_rubric
from reelscan.fake_claude import FakeClaude
from reelscan.pipeline.analyze import AnalysisError, make_client
from reelscan.pipeline.extract import ExtractError
from reelscan.pipeline.run import run
from reelscan.providers.base import FetchError
from reelscan.providers.localfile import LocalFile
from reelscan.report.render import render_file


def _fail(message: str, code: int = 1) -> int:
    print(f"reelscan: {message}", file=sys.stderr)
    return code


def _analyze(args: argparse.Namespace, settings: Settings) -> int:
    if args.source.startswith(("http://", "https://")):
        return _fail(
            "fetching from a URL needs the Instagram provider, which is not built yet. "
            "Pass a local video file.",
            2,
        )
    rubric = load_rubric()
    if args.fake_claude:
        client = FakeClaude(rubric)
    elif settings.anthropic_api_key:
        client = make_client(settings)
    else:
        return _fail("ANTHROPIC_API_KEY is not set (or pass --fake-claude)", 2)
    try:
        result = run(
            args.source,
            args.out,
            provider=LocalFile(),
            client=client,
            settings=settings,
            rubric=rubric,
            progress=lambda stage: print(f"{stage}…", file=sys.stderr),
        )
    except (FetchError, ExtractError, AnalysisError) as exc:
        return _fail(str(exc))
    print(f"wrote {result.json_path}")
    print(f"wrote {result.html_path}")
    tokens = (
        f"{result.input_tokens} in / {result.output_tokens} out"
        if result.input_tokens is not None
        else "unknown"
    )
    print(
        f"{result.seconds} s wall time · tokens {tokens} · "
        f"analysis attempts {result.analysis_attempts}"
    )
    return 0


def _render(args: argparse.Namespace, settings: Settings) -> int:
    if not args.report.is_file():
        return _fail(f"no report at {args.report}")
    print(f"wrote {render_file(args.report, settings.cta_text, settings.cta_url)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reelscan", description="Reel Breakdown")
    sub = parser.add_subparsers(dest="command", required=True)
    analyze = sub.add_parser("analyze", help="analyze one video into report.json + report.html")
    analyze.add_argument("source", help="a local video file (Instagram URLs come later)")
    analyze.add_argument("--out", type=Path, default=Path("out"), help="output directory")
    analyze.add_argument(
        "--fake-claude", action="store_true", help="use a placeholder client: no API call, no key"
    )
    render = sub.add_parser("render", help="re-render report.html from report.json")
    render.add_argument("report", type=Path, help="path to report.json (frames/ beside it)")
    args = parser.parse_args(argv)
    settings = Settings()
    if args.command == "analyze":
        return _analyze(args, settings)
    return _render(args, settings)


if __name__ == "__main__":
    sys.exit(main())
