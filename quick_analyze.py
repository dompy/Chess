#!/usr/bin/env python3
"""
Quick one-command entrypoint for analyzing your latest chess game.
"""

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def find_newest_pgn(search_dir: Path) -> Path:
    pgn_files = list(search_dir.glob("*.pgn"))
    if not pgn_files:
        raise FileNotFoundError(f"No .pgn file found in {search_dir}")
    return max(pgn_files, key=lambda p: p.stat().st_mtime)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Analyze your latest game quickly and open an HTML report."
    )
    ap.add_argument("pgn", nargs="?", help="Optional PGN path. If omitted, newest .pgn in current folder is used.")
    ap.add_argument("--player", default=None, help="Player name filter (optional)")
    ap.add_argument("--stockfish", default="stockfish", help="Path to Stockfish binary")
    ap.add_argument("--depth", type=int, default=14, help="Engine depth")
    ap.add_argument("--threads", type=int, default=4, help="Stockfish threads")
    ap.add_argument("--hash", type=int, default=256, help="Stockfish hash in MB")
    ap.add_argument("--last-games", type=int, default=1, help="Analyze only newest N games from the PGN")
    ap.add_argument("--min-count", type=int, default=0, help="Minimum brilliant count for report rows")
    ap.add_argument("--no-open", action="store_true", help="Do not open generated HTML report")
    args = ap.parse_args()

    pgn_path = Path(args.pgn).expanduser().resolve() if args.pgn else find_newest_pgn(Path.cwd())
    if not pgn_path.exists():
        raise FileNotFoundError(f"PGN file not found: {pgn_path}")

    output_dir = Path("outputs")
    output_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = pgn_path.stem.replace(" ", "_")
    html_path = output_dir / f"{base}_{stamp}_brilliant.html"
    csv_path = output_dir / f"{base}_{stamp}_brilliant.csv"

    cmd = [
        sys.executable,
        "brilliant_tool.py",
        str(pgn_path),
        "--stockfish",
        args.stockfish,
        "--depth",
        str(args.depth),
        "--threads",
        str(args.threads),
        "--hash",
        str(args.hash),
        "--last-games",
        str(args.last_games),
        "--min-count",
        str(args.min_count),
        "--csv",
        str(csv_path),
        "--html",
        str(html_path),
    ]

    if args.player:
        cmd.extend(["--player", args.player])
    if not args.no_open:
        cmd.append("--open")

    print(f"Using PGN: {pgn_path}")
    print(f"Writing HTML report to: {html_path}")
    print(f"Writing CSV report to: {csv_path}")

    completed = subprocess.run(cmd)
    if completed.returncode != 0:
        return completed.returncode

    print("Done.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
