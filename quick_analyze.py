#!/usr/bin/env python3
"""
Quick one-command entrypoint for analyzing your latest chess game.
"""

import argparse
import calendar
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import chess.pgn


def find_newest_pgn(search_dir: Path) -> Path:
    pgn_files = list(search_dir.glob("*.pgn"))
    if not pgn_files:
        raise FileNotFoundError(f"No .pgn file found in {search_dir}")
    return max(pgn_files, key=lambda p: p.stat().st_mtime)


def parse_pgn_date(date_str: str):
    """Parse PGN date format 'YYYY.MM.DD'. Returns datetime or None."""
    if not date_str or "?" in date_str:
        return None
    try:
        return datetime.strptime(date_str, "%Y.%m.%d")
    except ValueError:
        return None


def newest_game_date_in_file(pgn_path: Path):
    """Return newest valid PGN game date from headers in a file, or None."""
    newest = None
    with open(pgn_path, "r", encoding="utf-8", errors="replace") as handle:
        while True:
            headers = chess.pgn.read_headers(handle)
            if headers is None:
                break
            dt = parse_pgn_date(headers.get("Date", ""))
            if dt and (newest is None or dt > newest):
                newest = dt
    return newest


def find_pgn_with_latest_game_date(search_dir: Path) -> Path:
    """Pick PGN whose games contain the latest header date (fallback: mtime)."""
    pgn_files = list(search_dir.glob("*.pgn"))
    if not pgn_files:
        raise FileNotFoundError(f"No .pgn file found in {search_dir}")

    best_file = None
    best_date = None

    for pgn in pgn_files:
        latest_in_file = newest_game_date_in_file(pgn)
        if latest_in_file and (best_date is None or latest_in_file > best_date):
            best_date = latest_in_file
            best_file = pgn
        elif latest_in_file == best_date and best_file is not None:
            if pgn.stat().st_mtime > best_file.stat().st_mtime:
                best_file = pgn

    if best_file is not None:
        return best_file

    return find_newest_pgn(search_dir)


def month_year_steps(now: datetime, months_back: int):
    """Yield (year, month) from current month backwards."""
    year = now.year
    month = now.month
    for _ in range(months_back):
        yield year, month
        month -= 1
        if month == 0:
            month = 12
            year -= 1


def fetch_latest_chesscom_pgn(username: str, months_back: int, out_dir: Path) -> Path | None:
    """Download latest available monthly PGN from Chess.com public API."""
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_user = username.strip().lower()

    for year, month in month_year_steps(datetime.now(), months_back):
        url = f"https://api.chess.com/pub/player/{safe_user}/games/{year}/{month:02d}/pgn"
        try:
            with urlopen(url, timeout=20) as response:
                body = response.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            if exc.code == 404:
                continue
            raise
        except URLError:
            continue

        if "[Event" not in body:
            continue

        filename = f"chess_com_{safe_user}_{year}-{month:02d}.pgn"
        target = out_dir / filename
        target.write_text(body, encoding="utf-8")
        return target

    return None


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Analyze your latest game quickly and open an HTML report."
    )
    ap.add_argument("pgn", nargs="?", help="Optional PGN path. If omitted, newest .pgn in current folder is used.")
    ap.add_argument(
        "--auto-select",
        choices=["latest-game-date", "newest-file"],
        default="latest-game-date",
        help="How to choose a PGN when no file is provided",
    )
    ap.add_argument("--player", default=None, help="Player name filter (optional)")
    ap.add_argument("--stockfish", default="stockfish", help="Path to Stockfish binary")
    ap.add_argument("--depth", type=int, default=14, help="Engine depth")
    ap.add_argument("--threads", type=int, default=4, help="Stockfish threads")
    ap.add_argument("--hash", type=int, default=256, help="Stockfish hash in MB")
    ap.add_argument("--last-games", type=int, default=1, help="Analyze only newest N games from the PGN")
    ap.add_argument("--min-count", type=int, default=0, help="Minimum brilliant count for report rows")
    ap.add_argument("--no-open", action="store_true", help="Do not open generated HTML report")
    ap.add_argument("--fetch-first", action="store_true", help="Deprecated alias; fetching is already default when --player is set")
    ap.add_argument("--no-fetch", action="store_true", help="Do not fetch from Chess.com; use only local PGN files")
    ap.add_argument("--fetch-months", type=int, default=6, help="How many months back to check when fetching PGN")
    ap.add_argument("--downloads-dir", default="downloads", help="Directory for downloaded PGN files")
    args = ap.parse_args()

    downloaded_pgn = None
    should_fetch = (not args.pgn) and (not args.no_fetch)
    fetch_user = (args.player or "").strip()
    if should_fetch and fetch_user:
        downloaded_pgn = fetch_latest_chesscom_pgn(
            username=fetch_user,
            months_back=max(1, args.fetch_months),
            out_dir=Path(args.downloads_dir),
        )

    if args.pgn:
        pgn_path = Path(args.pgn).expanduser().resolve()
    elif downloaded_pgn:
        pgn_path = downloaded_pgn.resolve()
    elif args.auto_select == "newest-file":
        pgn_path = find_newest_pgn(Path.cwd())
    else:
        pgn_path = find_pgn_with_latest_game_date(Path.cwd())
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
    if should_fetch and fetch_user:
        if downloaded_pgn:
            month_name = calendar.month_name[int(downloaded_pgn.stem[-2:])]
            print(f"Fetched latest Chess.com PGN for {fetch_user} ({month_name})")
        else:
            print(f"No downloadable Chess.com PGN found for {fetch_user} in the last {max(1, args.fetch_months)} month(s).")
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
