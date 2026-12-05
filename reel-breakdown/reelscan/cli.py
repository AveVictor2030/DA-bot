"""CLI entry points for Reel Breakdown."""

import argparse
import os
from pathlib import Path

from reelscan.config import Settings
from reelscan.pipeline.run import run
from reelscan.report.render import load_report_json, render_html


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reelscan")
    sub = parser.add_subparsers(dest="command", required=True)

    analyze = sub.add_parser("analyze")
    analyze.add_argument("url_or_file")
    analyze.add_argument("--out", required=True, type=Path)
    analyze.add_argument("--fake-analysis", type=Path)

    render = sub.add_parser("render")
    render.add_argument("report_json", type=Path)
    render.add_argument("--out", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings()
    if args.command == "analyze":
        fake = args.fake_analysis
        if fake is None and os.environ.get("REELSCAN_FAKE_ANALYSIS_JSON"):
            fake = Path(os.environ["REELSCAN_FAKE_ANALYSIS_JSON"])
        source = None
        target = args.url_or_file
        if settings.apify_token and "instagram.com" in target.lower():
            from reelscan.providers.apify import ApifyInstagram

            source = ApifyInstagram(settings, download_dir=settings.data_dir / "downloads")
        result = run(
            target,
            args.out,
            settings=settings,
            source=source,
            fake_analysis_path=fake,
        )
        print(result.json_path)
        print(result.html_path)
        return 0
    report, frame_map = load_report_json(args.report_json)
    out = args.out or args.report_json.with_suffix(".html")
    out.write_text(render_html(report, frame_map, settings), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
