# ♟️ Brilliant Moves Analyzer

A tool to find "brilliant" chess moves in your games using Stockfish engine analysis.

## Features

- **GUI Interface** - User-friendly interface with buttons for all commands
- **HTML Reports** - Interactive reports with embedded chessboard
- **CSV Export** - Data export for further analysis
- **Caching** - Results are cached for faster re-analysis
- **Player Filter** - Analyze only your own games

## Installation

### Prerequisites

1. **Python 3.8+**
2. **Stockfish chess engine** - Download from [stockfishchess.org](https://stockfishchess.org/download/)

### Install Python Dependencies

```bash
python3 -m pip install chess flask
```

## Fastest Workflow (After Each Game)

Use one command in this project folder:

```bash
python3 quick_analyze.py --player "YourUsername"
```

What it does:

- Automatically picks the newest `.pgn` in the current folder (or use `python3 quick_analyze.py your_file.pgn`)
- Automatically fetches latest monthly PGN from Chess.com when `--player` is provided
- Analyzes only the newest game by default (`--last-games 1`)
- Writes HTML/CSV reports to `outputs/`
- Opens the HTML report automatically

Local-only mode (no download):

```bash
python3 quick_analyze.py --player "YourUsername" --no-fetch
```

## Usage

### GUI Mode (Recommended)

```bash
python run_gui.py
```

Or directly:

```bash
python brilliant_gui.py
```

#### GUI Features:

- **📊 Analysis Tab**
  - Select PGN file
  - Set Stockfish path
  - Optional player filter
  - Start/Stop analysis
  - Generate HTML reports

- **⚙️ Settings Tab**
  - Engine settings (depth, threads, hash)
  - Brilliant move criteria
  - Output filters

- **📄 Output Tab**
  - CSV/HTML output paths
  - Analysis log

- **❓ Help Tab**
  - Usage guide
  - Settings explanations

### Command Line Mode

```bash
python brilliant_tool.py games.pgn --player "YourUsername" --html report.html --open
```

#### Common Options:

| Option | Description | Default |
|--------|-------------|---------|
| `--player` | Filter by player name | None |
| `--depth` | Engine analysis depth | 14 |
| `--threads` | CPU threads | 4 |
| `--hash` | Hash table size (MB) | 256 |
| `--sacrifice` | Material sacrifice threshold (pawns) | 3 |
| `--last-games` | Analyze only the newest N games from a PGN (0 = all) | 0 |
| `--csv` | CSV output path | None |
| `--html` | HTML report path | None |
| `--open` | Open HTML in browser | False |

## What is a "Brilliant" Move?

A move is considered a brilliant candidate if it:

1. **Involves a significant material sacrifice** (≥3 pawns by default)
2. **Position was not already winning** (evaluation < +6.0)
3. **Position remains acceptable after the move** (evaluation ≥ -1.5)
4. **Move is near the engine's best choice** (within 0.5 pawns)

## HTML Report Features

- Interactive chessboard with piece movement
- Click on any game to load and analyze
- Quick-jump buttons for brilliant moves
- Navigate with arrow keys
- Links to Chess.com and Lichess for deeper analysis

### Keyboard Shortcuts (HTML Report)

| Key | Action |
|-----|--------|
| ← / → | Navigate moves |
| Home / End | Go to start/end |
| B | Next brilliant move |
| V | Previous brilliant move |

## Files

- `brilliant_tool.py` - Main analysis engine (CLI)
- `quick_analyze.py` - One-command quick analysis for latest game(s)
- `brilliant_gui.py` - GUI application
- `run_gui.py` - Launcher script
- `.brilliant_cache.json` - Analysis cache (auto-generated)

## License

MIT License
