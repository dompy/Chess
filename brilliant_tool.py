#!/usr/bin/env python3
import argparse
import json
import os
import webbrowser
from collections import deque
from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Dict
from urllib.parse import quote

import chess
import chess.pgn
import chess.engine

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

def best_reply(engine, board: chess.Board, depth: int) -> Optional[chess.Move]:
    info = engine.analyse(board, chess.engine.Limit(depth=depth))
    pv = info.get("pv")
    if not pv:
        return None
    return pv[0]

def sacrifice_if_taken(engine, before: chess.Board, after_my_move: chess.Board, my_color: chess.Color,
                       depth: int, threshold: int) -> bool:
    """Return True if engine's best reply wins >= threshold pawns of material from my POV."""
    reply = best_reply(engine, after_my_move, depth)
    if reply is None:
        return False

    tmp = after_my_move.copy(stack=False)
    tmp.push(reply)

    bmat = material_balance_white(before)
    amat = material_balance_white(tmp)

    swing_white = amat - bmat
    swing = swing_white if my_color == chess.WHITE else -swing_white

    return swing <= -threshold


def material_balance_white(board: chess.Board) -> int:
    """Material balance from White POV (positive = White ahead)."""
    s = 0
    for p, v in PIECE_VALUES.items():
        s += v * (len(board.pieces(p, chess.WHITE)) - len(board.pieces(p, chess.BLACK)))
    return s

def score_to_pawns(score: chess.engine.PovScore, pov: chess.Color) -> float:
    sc = score.pov(pov)
    if sc.is_mate():
        m = sc.mate()
        return 1000.0 if (m is not None and m > 0) else -1000.0
    cp = sc.score(mate_score=100000)
    return (cp or 0) / 100.0

def game_key(headers: chess.pgn.Headers) -> str:
    return "|".join([
        headers.get("Date","?"),
        headers.get("White","?"),
        headers.get("Black","?"),
        headers.get("EndTime","?"),
        headers.get("Result","?"),
    ])

@dataclass
class BrilliantMove:
    san: str           # e.g., "11...Nxf3+"
    ply: int           # ply number (0-indexed)
    fen_before: str    # FEN before the move
    fen_after: str     # FEN after the move
    uci: str           # UCI notation of the move
    eval_before: float = 0.0  # Evaluation before the move (from white's POV)
    eval_after: float = 0.0   # Evaluation after the move (from white's POV)


@dataclass
class MoveReview:
    ply: int
    san: str
    uci: str
    fen_before: str
    fen_after: str
    eval_before: float  # White POV
    eval_after: float   # White POV
    best_uci: str
    best_san: str
    cp_loss: float
    quality: str
    is_brilliant: bool = False

@dataclass
class GameRow:
    key: str
    date: str
    white: str
    black: str
    result: str
    time_control: str
    end_time: str
    brilliant_count: int
    brilliant_moves: List[BrilliantMove] = field(default_factory=list)
    ply_count: int = 0
    pgn_text: str = ""  # Full PGN for replay
    site: str = ""      # Chess.com URL if available
    game_id: str = ""   # Game ID extracted from URL
    review_moves: List[MoveReview] = field(default_factory=list)

def uci_to_san_with_move_no(board_before: chess.Board, move: chess.Move) -> str:
    """Return SAN prefixed with move number, like '11...Nxf3+' or '12.Bxc7'."""
    move_no = board_before.fullmove_number
    is_white = board_before.turn == chess.WHITE
    san = board_before.san(move)
    prefix = f"{move_no}." if is_white else f"{move_no}..."
    return prefix + san

def analyse_position(engine, board: chess.Board, depth: int, multipv: int) -> Tuple[float, float]:
    infos = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=max(1, multipv))
    if not isinstance(infos, list):
        infos = [infos]
    mover = board.turn
    scores = [score_to_pawns(i["score"], mover) for i in infos if "score" in i]
    if not scores:
        return 0.0, 0.0
    best = max(scores)
    return best, best


def analyse_best_move(engine, board: chess.Board, depth: int) -> Tuple[float, Optional[chess.Move]]:
    """Return best eval (from side-to-move POV, pawns) and best move."""
    info = engine.analyse(board, chess.engine.Limit(depth=depth))
    mover = board.turn
    best_eval = score_to_pawns(info["score"], mover) if "score" in info else 0.0
    pv = info.get("pv") or []
    best_move = pv[0] if pv else None
    return best_eval, best_move


def classify_quality(cp_loss: float) -> str:
    """Simple review label from centipawn loss converted to pawns."""
    if cp_loss <= 0.15:
        return "best"
    if cp_loss <= 0.60:
        return "good"
    if cp_loss <= 1.20:
        return "inaccuracy"
    if cp_loss <= 2.50:
        return "mistake"
    return "blunder"

def extract_game_id(site_url: str) -> str:
    """Extract game ID from Chess.com or Lichess URL."""
    if not site_url:
        return ""
    # Chess.com: https://www.chess.com/game/live/12345678
    if "chess.com" in site_url:
        parts = site_url.rstrip('/').split('/')
        for i, p in enumerate(parts):
            if p in ("live", "daily") and i + 1 < len(parts):
                candidate = parts[i + 1].split("?")[0]
                if candidate.isdigit():
                    return candidate
        for i, p in enumerate(parts):
            if p == "game" and i + 2 < len(parts):
                mode = parts[i + 1]
                candidate = parts[i + 2].split("?")[0]
                if mode in ("live", "daily") and candidate.isdigit():
                    return candidate
    # Lichess: https://lichess.org/abcd1234
    if "lichess.org" in site_url:
        parts = site_url.rstrip('/').split('/')
        if parts:
            return parts[-1].split('?')[0]
    return ""

def generate_chesscom_analysis_link(game_id: str, ply: int = 0) -> str:
    """Generate Chess.com analysis link with optional ply position."""
    if not game_id:
        return ""
    base = f"https://www.chess.com/analysis/game/live/{game_id}"
    if ply > 0:
        return f"{base}?tab=analysis&move={ply}"
    return base

def generate_lichess_analysis_link(fen: str, pgn: str = "") -> str:
    """Generate Lichess analysis link from FEN or PGN."""
    encoded_fen = quote(fen, safe='')
    return f"https://lichess.org/analysis/{encoded_fen}"

def generate_lichess_import_link(pgn: str) -> str:
    """Generate Lichess import link (user can paste PGN)."""
    return "https://lichess.org/paste"

def generate_html_report(rows: List[GameRow], output_path: str, player: str = ""):
    """Generate a minimal, board-first review UI with move quality and best-move arrows."""

    payload = []
    for r in rows:
        payload.append({
            "key": r.key,
            "date": r.date,
            "white": r.white,
            "black": r.black,
            "result": r.result,
            "time_control": r.time_control,
            "game_id": r.game_id,
            "review_moves": [
                {
                    "ply": m.ply,
                    "san": m.san,
                    "uci": m.uci,
                    "fen_before": m.fen_before,
                    "fen_after": m.fen_after,
                    "eval_before": m.eval_before,
                    "eval_after": m.eval_after,
                    "best_uci": m.best_uci,
                    "best_san": m.best_san,
                    "cp_loss": m.cp_loss,
                    "quality": m.quality,
                    "is_brilliant": m.is_brilliant,
                }
                for m in r.review_moves
            ],
        })

    html_content = '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Game Review</title>
  <link rel="stylesheet" href="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.css">
  <style>
    :root {
      --bg: #101316;
      --panel: #171c21;
      --muted: #9ba5b0;
      --text: #e9eef3;
      --accent: #3ec7ff;
      --good: #40d887;
      --inacc: #f4c542;
      --mistake: #ff8a3d;
      --blunder: #ff5f6d;
      --brilliant: #62f5ff;
    }

    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background: radial-gradient(circle at 20% 10%, #1b2530 0%, #101316 45%, #0d1013 100%);
      color: var(--text);
      font-family: 'Segoe UI', -apple-system, sans-serif;
      display: flex;
      justify-content: center;
      padding: 20px 14px 30px;
    }

    .app {
      width: 100%;
      max-width: 920px;
      display: grid;
      gap: 14px;
    }

    .top {
      display: flex;
      justify-content: center;
      gap: 10px;
      align-items: center;
      color: var(--muted);
      font-size: 14px;
    }

    #game-select {
      background: var(--panel);
      color: var(--text);
      border: 1px solid #2b343d;
      border-radius: 10px;
      padding: 8px 12px;
      font-size: 14px;
    }

    .board-wrap {
      width: min(92vw, 680px);
      margin: 0 auto;
      position: relative;
      border-radius: 14px;
      overflow: hidden;
      border: 1px solid #28313a;
      box-shadow: 0 18px 44px rgba(0, 0, 0, 0.55);
    }

    .board-wrap.modern {
      border-color: #355063;
      box-shadow: 0 18px 44px rgba(0, 0, 0, 0.55), 0 0 36px rgba(62, 199, 255, 0.18);
    }

    .board-wrap.modern #board .white-1e1d7,
    .board-wrap.modern #board [class*=" white-"],
    .board-wrap.modern #board [class^="white-"] {
      background: #e8edf1 !important;
    }

    .board-wrap.modern #board .black-3c85d,
    .board-wrap.modern #board [class*=" black-"],
    .board-wrap.modern #board [class^="black-"] {
      background: #6d8799 !important;
    }

    .board-wrap.classic {
      border-color: #28313a;
      box-shadow: 0 18px 44px rgba(0, 0, 0, 0.55);
    }

    #board {
      width: 100%;
    }

    #arrow-layer {
      position: absolute;
      inset: 0;
      pointer-events: none;
    }

    #marker-layer {
      position: absolute;
      inset: 0;
      pointer-events: none;
      z-index: 3;
    }

    .move-badge {
      position: absolute;
      width: 18px;
      height: 19px;
      transform: translate(3px, -3px);
      z-index: 4;
      filter: drop-shadow(0 2px 3px rgba(0, 0, 0, 0.25));
    }

    .move-badge svg {
      display: block;
      width: 100%;
      height: 100%;
    }

    .status {
      width: min(92vw, 680px);
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      background: rgba(23, 28, 33, 0.92);
      border: 1px solid #28313a;
      border-radius: 12px;
      padding: 10px 12px;
      gap: 10px;
    }

    .move-label {
      font-size: 22px;
      font-weight: 700;
      letter-spacing: 0.2px;
    }

    .pill {
      padding: 6px 11px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 13px;
      color: #0b0f12;
    }

    .pill.best { background: var(--good); }
    .pill.good { background: #80f7b4; }
    .pill.inaccuracy { background: var(--inacc); }
    .pill.mistake { background: var(--mistake); }
    .pill.blunder { background: var(--blunder); color: #fff; }
    .pill.brilliant { background: var(--brilliant); }
    .pill.start { background: #5a6570; color: #fff; }

    .eval {
      width: min(92vw, 680px);
      margin: 0 auto;
      background: rgba(16, 21, 26, 0.95);
      border: 1px solid #25303a;
      border-radius: 14px;
      padding: 10px 12px;
      box-shadow: 0 0 26px rgba(62, 199, 255, 0.12) inset;
    }

    .eval-track {
      height: 20px;
      background: linear-gradient(90deg, #1b1f24 0%, #1b1f24 50%, #f0f5f8 50%, #f0f5f8 100%);
      border-radius: 999px;
      overflow: hidden;
      position: relative;
      border: 1px solid #33414d;
    }

    .eval-fill {
      height: 100%;
      width: 50%;
      background: linear-gradient(90deg, rgba(62,199,255,0.28), rgba(62,199,255,0.95));
      transition: width 180ms ease;
      box-shadow: 0 0 14px rgba(62,199,255,0.6);
    }

    .eval-text {
      margin-top: 6px;
      text-align: center;
      color: var(--text);
      font-weight: 700;
      font-size: 18px;
    }

    .controls {
      width: min(92vw, 680px);
      margin: 0 auto;
      display: grid;
      gap: 10px;
    }

    .btn-row {
      display: flex;
      justify-content: center;
      gap: 10px;
    }

    button {
      background: #202830;
      color: var(--text);
      border: 1px solid #31404d;
      border-radius: 10px;
      padding: 10px 14px;
      font-weight: 700;
      font-size: 15px;
      cursor: pointer;
      min-width: 52px;
    }

    button:hover { background: #28323c; }

    #btn-theme {
      min-width: 86px;
    }

    #timeline {
      width: 100%;
      accent-color: var(--accent);
    }

    .moves-strip {
      width: min(92vw, 680px);
      margin: 0 auto;
      background: rgba(23, 28, 33, 0.92);
      border: 1px solid #28313a;
      border-radius: 12px;
      padding: 10px;
      overflow-x: auto;
      white-space: nowrap;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 14px;
    }

    .m {
      display: inline-block;
      margin: 0 4px 4px 0;
      padding: 3px 7px;
      border-radius: 8px;
      border: 1px solid #2e3944;
      color: #c8d1da;
      cursor: pointer;
    }

    .m.current { background: #324454; color: #fff; }
    .m.best { border-color: var(--good); }
    .m.great { border-color: #81b64c; }
    .m.good { border-color: #70d3a3; }
    .m.inaccuracy { border-color: var(--inacc); }
    .m.mistake { border-color: var(--mistake); }
    .m.blunder { border-color: var(--blunder); }
    .m.brilliant { box-shadow: 0 0 0 1px var(--brilliant) inset; }
  </style>
</head>
<body>
  <div class="app">
    <div class="top">
      <select id="game-select" aria-label="Select game"></select>
      <span id="game-meta"></span>
    </div>

    <div class="board-wrap" id="board-wrap">
      <div id="board"></div>
      <svg id="arrow-layer"></svg>
      <div id="marker-layer"></div>
    </div>

    <div class="status">
      <div class="move-label" id="move-label">Start</div>
      <div class="pill start" id="quality-pill">START</div>
    </div>

    <div class="eval">
      <div class="eval-track"><div class="eval-fill" id="eval-fill"></div></div>
      <div class="eval-text" id="eval-text">0.0</div>
    </div>

    <div class="controls">
      <div class="btn-row">
        <button id="btn-start" aria-label="First position">⏮</button>
        <button id="btn-prev" aria-label="Previous move">◀</button>
        <button id="btn-next" aria-label="Next move">▶</button>
        <button id="btn-end" aria-label="Last position">⏭</button>
        <button id="btn-flip" aria-label="Flip board">↺</button>
        <button id="btn-theme" aria-label="Change board theme">Theme</button>
      </div>
      <input id="timeline" aria-label="Move position" type="range" min="0" max="0" value="0" />
    </div>

    <div class="moves-strip" id="moves-strip"></div>
  </div>

  <script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
  <script src="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.js"></script>
  <script>
    const GAMES = ''' + json.dumps(payload, ensure_ascii=False) + ''';

    let board;
    let orientation = "white";
    let currentGame = null;
    let currentPly = 0;
    let moveHistory = [{ fen: "start", san: "Start" }];
    let reviewByPly = {};
    let currentTheme = "modern";

    const boardThemes = {
      modern: {
        wrapperClass: "modern",
        pieceBase: "https://chessboardjs.com/img/chesspieces/alpha/",
      },
      classic: {
        wrapperClass: "classic",
        pieceBase: "https://chessboardjs.com/img/chesspieces/wikipedia/",
      },
    };

    const moveBadgeSvgs = {
      great: `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 19" width="100%" height="100%">
          <g id="excellent">
            <g>
              <path opacity="0.3" d="M9,.5a9,9,0,1,0,9,9A9,9,0,0,0,9,.5Z"></path>
              <path fill="#81B64C" d="M9,0a9,9,0,1,0,9,9A9,9,0,0,0,9,0Z"></path>
            </g>
            <g opacity="0.2">
              <path d="M13.79,11.34c0-.2.4-.53.4-.94S14,9.72,14,9.58a2.06,2.06,0,0,0,.18-.83,1,1,0,0,0-.3-.69,1.13,1.13,0,0,0-.55-.2,10.29,10.29,0,0,1-2.07,0c-.37-.23,0-1.18.18-1.7S11.9,4,10.62,3.7c-.69-.17-.66.37-.78.9-.05.21-.09.43-.13.57A5,5,0,0,1,7.05,8.23a1.57,1.57,0,0,1-.42.18v4.94A7.23,7.23,0,0,1,8,13.53c.52.12.91.25,1.44.33A11.11,11.11,0,0,0,11,14a6.65,6.65,0,0,0,1.18,0,1.09,1.09,0,0,0,1-.59.66.66,0,0,0,.06-.2,1.63,1.63,0,0,1,.07-.3c.13-.28.37-.3.5-.68S13.74,11.53,13.79,11.34Z"></path>
              <path d="M5.49,8.09H4.31a.5.5,0,0,0-.5.5v4.56a.5.5,0,0,0,.5.5H5.49a.5.5,0,0,0,.5-.5V8.59A.5.5,0,0,0,5.49,8.09Z"></path>
            </g>
            <g>
              <path fill="#fff" d="M13.79,10.84c0-.2.4-.53.4-.94S14,9.22,14,9.08a2.06,2.06,0,0,0,.18-.83,1,1,0,0,0-.3-.69,1.13,1.13,0,0,0-.55-.2,10.29,10.29,0,0,1-2.07,0c-.37-.23,0-1.18.18-1.7s.51-2.12-.77-2.43c-.69-.17-.66.37-.78.9-.05.21-.09.43-.13.57A5,5,0,0,1,7.05,7.73a1.57,1.57,0,0,1-.42.18v4.94A7.23,7.23,0,0,1,8,13c.52.12.91.25,1.44.33a11.11,11.11,0,0,0,1.62.16,6.65,6.65,0,0,0,1.18,0,1.09,1.09,0,0,0,1-.59.66.66,0,0,0,.06-.2,1.63,1.63,0,0,1,.07-.3c.13-.28.37-.3.5-.68S13.74,11,13.79,10.84Z"></path>
              <path fill="#fff" d="M5.49,7.59H4.31a.5.5,0,0,0-.5.5v4.56a.5.5,0,0,0,.5.5H5.49a.5.5,0,0,0,.5-.5V8.09A.5.5,0,0,0,5.49,7.59Z"></path>
            </g>
          </g>
        </svg>`,
      best: `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 19" width="100%" height="100%">
          <g id="best">
            <path opacity="0.3" d="M9,.5a9,9,0,1,0,9,9A9,9,0,0,0,9,.5Z"></path>
            <path fill="#81B64C" d="M9,0a9,9,0,1,0,9,9A9,9,0,0,0,9,0Z"></path>
            <path opacity="0.2" d="M9,3.43a.5.5,0,0,0-.27.08.46.46,0,0,0-.17.22L7.24,7.17l-3.68.19a.52.52,0,0,0-.26.1.53.53,0,0,0-.16.23.45.45,0,0,0,0,.28.44.44,0,0,0,.15.23l2.86,2.32-1,3.56a.45.45,0,0,0,0,.28.46.46,0,0,0,.17.22.41.41,0,0,0,.26.09.43.43,0,0,0,.27-.08l3.09-2,3.09,2a.46.46,0,0,0,.53,0,.46.46,0,0,0,.17-.22.53.53,0,0,0,0-.28l-1-3.56L14.71,8.2A.44.44,0,0,0,14.86,8a.45.45,0,0,0,0-.28.53.53,0,0,0-.16-.23.52.52,0,0,0-.26-.1l-3.68-.2L9.44,3.73a.46.46,0,0,0-.17-.22A.5.5,0,0,0,9,3.43Z"></path>
            <path fill="#fff" d="M9,2.93A.5.5,0,0,0,8.73,3a.46.46,0,0,0-.17.22L7.24,6.67l-3.68.19A.52.52,0,0,0,3.3,7a.53.53,0,0,0-.16.23.45.45,0,0,0,0,.28.44.44,0,0,0,.15.23L6.15,10l-1,3.56a.45.45,0,0,0,0,.28.46.46,0,0,0,.17.22.41.41,0,0,0,.26.09.43.43,0,0,0,.27-.08l3.09-2,3.09,2a.46.46,0,0,0,.53,0,.46.46,0,0,0,.17-.22.53.53,0,0,0,0-.28l-1-3.56L14.71,7.7a.44.44,0,0,0,.15-.23.45.45,0,0,0,0-.28A.53.53,0,0,0,14.7,7a.52.52,0,0,0-.26-.1l-3.68-.2L9.44,3.23A.46.46,0,0,0,9.27,3,.5.5,0,0,0,9,2.93Z"></path>
          </g>
        </svg>`,
      brilliant: `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 19" width="100%" height="100%">
          <g id="brilliant">
            <path opacity="0.3" d="M9,.5a9,9,0,1,0,9,9A9,9,0,0,0,9,.5Z"></path>
            <path fill="#50E6FF" d="M9,0a9,9,0,1,0,9,9A9,9,0,0,0,9,0Z"></path>
            <path opacity="0.2" d="M9,3.4a.55.55,0,0,0-.4.18.59.59,0,0,0-.12.18L7.6,5.87,5.53,6.28a.6.6,0,0,0-.33.16.56.56,0,0,0-.16.33.57.57,0,0,0,.06.31l1.43,1.53-.34,2.11a.54.54,0,0,0,.06.33.61.61,0,0,0,.2.23.65.65,0,0,0,.35.09.68.68,0,0,0,.26-.05L9,10.26l1.91,1.12a.68.68,0,0,0,.26.05.65.65,0,0,0,.35-.09.61.61,0,0,0,.2-.23.54.54,0,0,0,.06-.33l-.34-2.11L12.87,7.08a.57.57,0,0,0,.06-.31.56.56,0,0,0-.16-.33.6.6,0,0,0-.33-.16L10.37,5.87,9.52,3.66A.59.59,0,0,0,9.4,3.48.55.55,0,0,0,9,3.4Z"></path>
            <path fill="#fff" d="M9,2.9a.55.55,0,0,0-.4.18.59.59,0,0,0-.12.18L7.6,5.37,5.53,5.78a.6.6,0,0,0-.33.16.56.56,0,0,0-.16.33.57.57,0,0,0,.06.31l1.43,1.53-.34,2.11a.54.54,0,0,0,.06.33.61.61,0,0,0,.2.23.65.65,0,0,0,.35.09.68.68,0,0,0,.26-.05L9,9.76l1.91,1.12a.68.68,0,0,0,.26.05.65.65,0,0,0,.35-.09.61.61,0,0,0,.2-.23.54.54,0,0,0,.06-.33l-.34-2.11L12.87,6.58a.57.57,0,0,0,.06-.31.56.56,0,0,0-.16-.33.6.6,0,0,0-.33-.16L10.37,5.37,9.52,3.16A.59.59,0,0,0,9.4,2.98.55.55,0,0,0,9,2.9Z"></path>
          </g>
        </svg>`,
      inaccuracy: `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 19" width="100%" height="100%">
          <g id="inaccuracy">
            <path opacity="0.3" d="M9,.5a9,9,0,1,0,9,9A9,9,0,0,0,9,.5Z"></path>
            <path fill="#F7C631" d="M9,0a9,9,0,1,0,9,9A9,9,0,0,0,9,0Z"></path>
            <g opacity="0.2">
              <path d="M13.66,14.8a.28.28,0,0,1,0,.13.23.23,0,0,1-.08.11.28.28,0,0,1-.11.08l-.12,0h-2l-.13,0a.27.27,0,0,1-.1-.08A.36.36,0,0,1,11,14.8V12.9a.59.59,0,0,1,0-.13.36.36,0,0,1,.07-.1l.1-.08.13,0h2a.33.33,0,0,1,.23.1.39.39,0,0,1,.08.1.28.28,0,0,1,0,.13Zm-.12-3.93a.31.31,0,0,1,0,.13.3.3,0,0,1-.07.1.3.3,0,0,1-.23.08H11.43a.31.31,0,0,1-.34-.31L10.94,4.1A.5.5,0,0,1,11,3.86l.11-.08.13,0h2.11a.35.35,0,0,1,.26.1.41.41,0,0,1,.08.24Z"></path>
              <path d="M7.65,14.82a.27.27,0,0,1,0,.12.26.26,0,0,1-.07.11l-.1.07-.13,0H5.43a.25.25,0,0,1-.12,0,.27.27,0,0,1-.1-.08.31.31,0,0,1-.09-.22V13a.36.36,0,0,1,.09-.23l.1-.07.12,0H7.32a.32.32,0,0,1,.23.09.3.3,0,0,1,.07.1.28.28,0,0,1,0,.13Zm2.2-7.17a3.1,3.1,0,0,1-.36.73A5.58,5.58,0,0,1,9,9a4.85,4.85,0,0,1-.52.49,8,8,0,0,0-.65.63,1,1,0,0,0-.27.7V11a.21.21,0,0,1,0,.12.17.17,0,0,1-.06.1.23.23,0,0,1-.1.07l-.12,0H5.53a.21.21,0,0,1-.12,0,.18.18,0,0,1-.1-.07.2.2,0,0,1-.08-.1.37.37,0,0,1,0-.12v-.35a2.68,2.68,0,0,1,.13-.84,2.91,2.91,0,0,1,.33-.66,3.38,3.38,0,0,1,.45-.55c.16-.15.33-.29.49-.42a7.84,7.84,0,0,0,.65-.64,1,1,0,0,0,.25-.67.77.77,0,0,0-.07-.34.67.67,0,0,0-.23-.27,1.16,1.16,0,0,0-.72-.24A1.61,1.61,0,0,0,6,5.61a3,3,0,0,0-.41.18A1.75,1.75,0,0,0,5.3,6l-.11.09A.5.5,0,0,1,5,6.12.31.31,0,0,1,4.74,6l-1-1.21a.3.3,0,0,1,0-.4A1.36,1.36,0,0,1,4,4.18a3.07,3.07,0,0,1,.56-.38,5.49,5.49,0,0,1,.9-.37,3.69,3.69,0,0,1,1.19-.17A3.92,3.92,0,0,1,8.93,4a2.85,2.85,0,0,1,.77.92A2.82,2.82,0,0,1,10,6.21,3,3,0,0,1,9.85,7.15Z"></path>
            </g>
            <g>
              <path fill="#fff" d="M13.66,14.3a.28.28,0,0,1,0,.13.23.23,0,0,1-.08.11.28.28,0,0,1-.11.08l-.12,0h-2l-.13,0a.27.27,0,0,1-.1-.08A.36.36,0,0,1,11,14.3V12.4a.59.59,0,0,1,0-.13.36.36,0,0,1,.07-.1l.1-.08.13,0h2a.33.33,0,0,1,.23.1.39.39,0,0,1,.08.1.28.28,0,0,1,0,.13Zm-.12-3.93a.31.31,0,0,1,0,.13.3.3,0,0,1-.07.1.3.3,0,0,1-.23.08H11.43a.31.31,0,0,1-.34-.31L10.94,3.6A.5.5,0,0,1,11,3.36l.11-.08.13,0h2.11a.35.35,0,0,1,.26.1.41.41,0,0,1,.08.24Z"></path>
              <path fill="#fff" d="M7.65,14.32a.27.27,0,0,1,0,.12.26.26,0,0,1-.07.11l-.1.07-.13,0H5.43a.25.25,0,0,1-.12,0,.27.27,0,0,1-.1-.08.31.31,0,0,1-.09-.22V12.49a.36.36,0,0,1,.09-.23l.1-.07.12,0H7.32a.32.32,0,0,1,.23.09.3.3,0,0,1,.07.1.28.28,0,0,1,0,.13Zm2.2-7.17a3.1,3.1,0,0,1-.36.73,5.58,5.58,0,0,1-.49.6A4.85,4.85,0,0,1,8.48,9a8,8,0,0,0-.65.63,1,1,0,0,0-.27.7v.22a.21.21,0,0,1,0,.12.17.17,0,0,1-.06.1.23.23,0,0,1-.1.07l-.12,0H5.53a.21.21,0,0,1-.12,0,.18.18,0,0,1-.1-.07.2.2,0,0,1-.08-.1.37.37,0,0,1,0-.12v-.35a2.68,2.68,0,0,1,.13-.84,2.91,2.91,0,0,1,.33-.66,3.38,3.38,0,0,1,.45-.55c.16-.15.33-.29.49-.42a7.84,7.84,0,0,0,.65-.64,1,1,0,0,0,.25-.67.77.77,0,0,0-.07-.34.67.67,0,0,0-.23-.27,1.16,1.16,0,0,0-.72-.24A1.61,1.61,0,0,0,6,5.61a3,3,0,0,0-.41.18A1.75,1.75,0,0,0,5.3,6l-.11.09A.5.5,0,0,1,5,6.12.31.31,0,0,1,4.74,6l-1-1.21a.3.3,0,0,1,0-.4A1.36,1.36,0,0,1,4,4.18a3.07,3.07,0,0,1,.56-.38,5.49,5.49,0,0,1,.9-.37,3.69,3.69,0,0,1,1.19-.17A3.92,3.92,0,0,1,8.93,4a2.85,2.85,0,0,1,.77.92A2.82,2.82,0,0,1,10,6.21,3,3,0,0,1,9.85,7.15Z"></path>
            </g>
          </g>
        </svg>`,
      blunder: `
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 19" width="100%" height="100%">
          <g id="blunder">
            <path opacity="0.3" d="M9,.5a9,9,0,1,0,9,9A9,9,0,0,0,9,.5Z"></path>
            <path fill="#FA412D" d="M9,0a9,9,0,1,0,9,9A9,9,0,0,0,9,0Z"></path>
            <path fill="#fff" d="M9,3.4a.7.7,0,0,0-.7.7V9a.7.7,0,0,0,1.4,0V4.1A.7.7,0,0,0,9,3.4Zm0,8a.9.9,0,1,0,.9.9A.9.9,0,0,0,9,11.4Z"></path>
          </g>
        </svg>`,
    };

    const qualityMap = {
      start: { label: "START", cls: "start" },
      best: { label: "BEST", cls: "best" },
      great: { label: "GREAT", cls: "great" },
      good: { label: "GOOD", cls: "good" },
      inaccuracy: { label: "INACCURACY", cls: "inaccuracy" },
      mistake: { label: "MISTAKE", cls: "mistake" },
      blunder: { label: "BLUNDER", cls: "blunder" },
      brilliant: { label: "BRILLIANT", cls: "brilliant" },
    };

    function applyTheme(themeName) {
      currentTheme = themeName in boardThemes ? themeName : "modern";
      const wrap = document.getElementById("board-wrap");
      wrap.classList.remove("modern", "classic");
      wrap.classList.add(boardThemes[currentTheme].wrapperClass);
      document.getElementById("btn-theme").textContent = currentTheme === "modern" ? "Modern" : "Classic";
    }

    function buildPieceTheme() {
      const base = boardThemes[currentTheme].pieceBase;
      return function(piece) {
        return `${base}${piece}.png`;
      };
    }

    function initBoard() {
      board = Chessboard("board", {
        position: "start",
        pieceTheme: buildPieceTheme(),
        moveSpeed: 140,
        snapbackSpeed: 120,
        snapSpeed: 80,
      });
      $(window).on("resize", () => {
        board.resize();
        drawOverlays();
      });
    }

    function rebuildBoardForTheme() {
      const fen = moveHistory[currentPly] ? moveHistory[currentPly].fen : "start";
      const orient = orientation;
      document.getElementById("board").innerHTML = "";
      board = Chessboard("board", {
        position: fen,
        orientation: orient,
        pieceTheme: buildPieceTheme(),
        moveSpeed: 140,
        snapbackSpeed: 120,
        snapSpeed: 80,
      });
      drawOverlays();
    }

    function moveNo(ply) {
      if (ply <= 0) return "";
      const n = Math.floor((ply + 1) / 2);
      return ply % 2 === 1 ? `${n}.` : `${n}...`;
    }

    function populateGames() {
      const select = document.getElementById("game-select");
      select.innerHTML = "";
      GAMES.forEach((g, i) => {
        const opt = document.createElement("option");
        opt.value = String(i);
        opt.textContent = `${g.white} vs ${g.black} (${g.date || "?"})`;
        select.appendChild(opt);
      });
      select.addEventListener("change", (e) => loadGame(parseInt(e.target.value, 10)));
      if (GAMES.length <= 1) select.style.display = "none";
    }

    function loadGame(idx) {
      currentGame = GAMES[idx];
      reviewByPly = {};
      moveHistory = [{ fen: "start", san: "Start" }];

      const moves = (currentGame.review_moves || []).slice().sort((a, b) => a.ply - b.ply);
      moves.forEach((m) => {
        moveHistory.push({ fen: m.fen_after, san: m.san, uci: m.uci });
        reviewByPly[m.ply] = m;
      });

      currentPly = Math.max(0, moveHistory.length - 1);
      document.getElementById("timeline").max = String(Math.max(0, moveHistory.length - 1));
      document.getElementById("timeline").value = String(currentPly);

      document.getElementById("game-meta").textContent = `${currentGame.result || ""} ${currentGame.time_control ? "| " + currentGame.time_control : ""}`;
      renderMovesStrip();
      updatePosition();
    }

    function squareCenter(square, boardSize) {
      const files = "abcdefgh";
      const file = files.indexOf(square[0]);
      const rank = parseInt(square[1], 10) - 1;
      const sq = boardSize / 8;

      let x;
      let y;
      if (orientation === "white") {
        x = (file + 0.5) * sq;
        y = ((7 - rank) + 0.5) * sq;
      } else {
        x = ((7 - file) + 0.5) * sq;
        y = (rank + 0.5) * sq;
      }
      return { x, y };
    }

    function squareBox(square, boardSize) {
      const files = "abcdefgh";
      const file = files.indexOf(square[0]);
      const rank = parseInt(square[1], 10) - 1;
      const sq = boardSize / 8;

      let x;
      let y;
      if (orientation === "white") {
        x = file * sq;
        y = (7 - rank) * sq;
      } else {
        x = (7 - file) * sq;
        y = rank * sq;
      }
      return { x, y, size: sq };
    }

    function drawArrow(svg, from, to, color, width) {
      if (!from || !to || from.length < 2 || to.length < 2) return;
      const size = document.getElementById("board").offsetWidth;
      const a = squareCenter(from, size);
      const b = squareCenter(to, size);
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const shorten = size / 18;
      const distance = Math.max(1, Math.hypot(dx, dy));
      const startX = a.x + (dx / distance) * shorten * 0.35;
      const startY = a.y + (dy / distance) * shorten * 0.35;
      const endX = b.x - (dx / distance) * shorten;
      const endY = b.y - (dy / distance) * shorten;
      const headLength = Math.max(8, width * 0.62);
      const headWidth = Math.max(7, width * 0.48);
      const hx = (dx / distance) * headLength;
      const hy = (dy / distance) * headLength;
      const px = -(dy / distance) * headWidth;
      const py = (dx / distance) * headWidth;

      const body = document.createElementNS("http://www.w3.org/2000/svg", "path");
      body.setAttribute("d", `M ${startX} ${startY} L ${endX} ${endY}`);
      body.setAttribute("fill", "none");
      body.setAttribute("stroke", color);
      body.setAttribute("stroke-width", String(width));
      body.setAttribute("stroke-linecap", "round");
      body.setAttribute("stroke-linejoin", "round");
      body.setAttribute("opacity", "0.72");
      svg.appendChild(body);

      const head = document.createElementNS("http://www.w3.org/2000/svg", "path");
      head.setAttribute(
        "d",
        `M ${b.x} ${b.y} L ${b.x - hx + px} ${b.y - hy + py} L ${b.x - hx - px} ${b.y - hy - py} Z`
      );
      head.setAttribute("fill", color);
      head.setAttribute("opacity", "0.78");
      svg.appendChild(head);
    }

    function drawBadge(container, square, kind) {
      if (!square || square.length < 2) return;
      const size = document.getElementById("board").offsetWidth;
      const box = squareBox(square, size);
      const el = document.createElement("div");
      el.className = "move-badge";
      el.style.left = `${box.x + box.size - 18}px`;
      el.style.top = `${box.y + 1}px`;
      el.innerHTML = moveBadgeSvgs[kind] || moveBadgeSvgs.best;
      container.appendChild(el);
    }

    function drawOverlays() {
      const svg = document.getElementById("arrow-layer");
      const markerLayer = document.getElementById("marker-layer");
      const size = document.getElementById("board").offsetWidth;
      svg.setAttribute("viewBox", `0 0 ${size} ${size}`);
      svg.innerHTML = "";
      markerLayer.innerHTML = "";

      const m = reviewByPly[currentPly];
      if (!m) return;

      const q = m.is_brilliant ? "brilliant" : (m.quality || "good");
      const playedColor = q === "blunder" ? "#FA412D" : q === "mistake" ? "#ff8a3d" : q === "inaccuracy" ? "#f7c631" : q === "brilliant" ? "#50E6FF" : q === "great" ? "#81B64C" : "#40d887";
      const playedWidth = q === "blunder" ? 12 : q === "mistake" ? 11 : q === "inaccuracy" ? 10 : q === "brilliant" ? 10 : 9;

      if (m.uci && m.uci.length >= 4) {
        drawArrow(svg, m.uci.slice(0, 2), m.uci.slice(2, 4), playedColor, playedWidth);
      }
      if (m.best_uci && m.best_uci.length >= 4) {
        drawArrow(svg, m.best_uci.slice(0, 2), m.best_uci.slice(2, 4), "#7ef0ff", 8);
      }

      const badgeKind = m.is_brilliant ? "brilliant" : (q === "great" ? "great" : q === "best" ? "best" : q === "inaccuracy" ? "inaccuracy" : q === "mistake" ? "inaccuracy" : q === "blunder" ? "blunder" : null);
      if (badgeKind) {
        drawBadge(markerLayer, m.uci.slice(2, 4), badgeKind);
      }
      if (m.best_uci && m.best_uci !== m.uci) {
        drawBadge(markerLayer, m.best_uci.slice(2, 4), "best");
      }
    }

    function updateEval(evalScore) {
      const val = Number.isFinite(evalScore) ? evalScore : 0.0;
      const clamped = Math.max(-8, Math.min(8, val));
      const pct = 50 + clamped * 6.25;
      document.getElementById("eval-fill").style.width = `${pct}%`;
      document.getElementById("eval-text").textContent = `${val >= 0 ? "+" : ""}${val.toFixed(1)}`;
    }

    function updateStatus() {
      const lbl = document.getElementById("move-label");
      const pill = document.getElementById("quality-pill");

      if (currentPly === 0) {
        lbl.textContent = "Start";
        pill.className = "pill start";
        pill.textContent = "START";
        updateEval(0);
        return;
      }

      const mv = moveHistory[currentPly];
      const review = reviewByPly[currentPly];
      lbl.textContent = `${moveNo(currentPly)} ${mv.san}`;

      const qualityKey = review && review.is_brilliant ? "brilliant" : (review?.quality || "good");
      const q = qualityMap[qualityKey] || qualityMap.good;
      pill.className = `pill ${q.cls}`;
      pill.textContent = q.label;
      updateEval(review ? review.eval_after : 0);
    }

    function renderMovesStrip() {
      const strip = document.getElementById("moves-strip");
      let html = "";
      for (let ply = 1; ply < moveHistory.length; ply++) {
        const mv = moveHistory[ply];
        const r = reviewByPly[ply] || {};
        const baseQuality = r.is_brilliant ? "brilliant" : (r.quality || "good");
        const cls = ["m", baseQuality, ply === currentPly ? "current" : ""].join(" ").trim();
        html += `<span class="${cls}" data-ply="${ply}">${moveNo(ply)} ${mv.san}</span>`;
      }
      strip.innerHTML = html || "No moves";
      strip.querySelectorAll(".m").forEach((el) => {
        el.addEventListener("click", () => goTo(parseInt(el.dataset.ply, 10)));
      });
    }

    function updatePosition() {
      const pos = moveHistory[currentPly];
      board.position(pos.fen);
      document.getElementById("timeline").value = String(currentPly);
      updateStatus();
      renderMovesStrip();
      drawOverlays();
    }

    function goTo(ply) {
      currentPly = Math.max(0, Math.min(ply, moveHistory.length - 1));
      updatePosition();
    }

    function wireControls() {
      document.getElementById("btn-start").addEventListener("click", () => goTo(0));
      document.getElementById("btn-prev").addEventListener("click", () => goTo(currentPly - 1));
      document.getElementById("btn-next").addEventListener("click", () => goTo(currentPly + 1));
      document.getElementById("btn-end").addEventListener("click", () => goTo(moveHistory.length - 1));
      document.getElementById("btn-flip").addEventListener("click", () => {
        orientation = orientation === "white" ? "black" : "white";
        board.orientation(orientation);
        drawOverlays();
      });
      document.getElementById("btn-theme").addEventListener("click", () => {
        applyTheme(currentTheme === "modern" ? "classic" : "modern");
        rebuildBoardForTheme();
      });
      document.getElementById("timeline").addEventListener("input", (e) => goTo(parseInt(e.target.value, 10)));
      document.addEventListener("keydown", (e) => {
        if (e.key === "ArrowLeft") goTo(currentPly - 1);
        if (e.key === "ArrowRight") goTo(currentPly + 1);
      });
    }

    applyTheme("modern");
    initBoard();
    populateGames();
    wireControls();
    if (GAMES.length > 0) loadGame(0);
  </script>
</body>
</html>'''
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html_content)
    
    print(f"HTML report generated: {output_path}")
    return output_path


def main():
    ap = argparse.ArgumentParser(description="Heuristic brilliant-move finder for PGN exports (Stockfish).")
    ap.add_argument("pgn", help="Path to PGN file containing many games")
    ap.add_argument("--player", default=None, help="Only count brilliants for this username (optional). Case-insensitive.")
    ap.add_argument("--stockfish", default="stockfish", help="Path to Stockfish binary (default: stockfish)")
    ap.add_argument("--depth", type=int, default=14, help="Engine depth for candidate checks (default: 14)")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--hash", type=int, default=256)
    ap.add_argument("--multipv", type=int, default=1, help="Kept for future; default 1")
    ap.add_argument("--sacrifice", type=int, default=3, help="Material sacrifice threshold in pawns (default: 3)")
    ap.add_argument("--max-winning-before", type=float, default=6.0, help="Ignore if already winning >= this (default: 6.0)")
    ap.add_argument("--min-eval-after", type=float, default=-1.5, help="After move eval must be >= this (default: -1.5)")
    ap.add_argument("--max-drop", type=float, default=0.5, help="Move must be within this of best before (default: 0.5)")
    ap.add_argument("--min-count", type=int, default=1, help="Only show games with >= this many brilliants (default: 1)")
    ap.add_argument("--top", type=int, default=500, help="Show top N games (default: 500)")
    ap.add_argument("--csv", default=None, help="Optional CSV output path")
    ap.add_argument("--html", default=None, help="Generate interactive HTML report at this path")
    ap.add_argument("--open", action="store_true", help="Open HTML report in browser after generation")
    ap.add_argument("--cache", default=".brilliant_cache.json", help="Cache file (default: .brilliant_cache.json)")
    ap.add_argument("--last-games", type=int, default=0,
                    help="Analyze only the newest N games from the PGN (0 = analyze all)")
    args = ap.parse_args()

    # cache
    cache: Dict[str, dict] = {}
    if args.cache and os.path.exists(args.cache):
        with open(args.cache, "r", encoding="utf-8") as f:
            cache = json.load(f)

    engine = chess.engine.SimpleEngine.popen_uci(args.stockfish)
    engine.configure({"Threads": args.threads, "Hash": args.hash})

    rows: List[GameRow] = []

    def process_game(game: chess.pgn.Game):
        nonlocal rows, cache

        h = game.headers
        key = game_key(h)
        site = h.get("Link", h.get("Site", ""))
        game_id = extract_game_id(site)

        exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
        pgn_text = game.accept(exporter)

        if key in cache:
            c = cache[key]
            cached_moves = c.get("brilliant_moves_detailed", [])
            cached_reviews = c.get("review_moves_detailed", [])
            br_moves = []
            review_moves: List[MoveReview] = []

            if cached_moves:
                if isinstance(cached_moves[0], dict):
                    br_moves = [BrilliantMove(**m) for m in cached_moves]

            if cached_reviews:
                if isinstance(cached_reviews[0], dict):
                    review_moves = [MoveReview(**m) for m in cached_reviews]

            if (br_moves or c.get("brilliant_count", 0) == 0) and review_moves:
                rows.append(GameRow(
                    key=key,
                    date=h.get("Date", ""),
                    white=h.get("White", ""),
                    black=h.get("Black", ""),
                    result=h.get("Result", ""),
                    time_control=h.get("TimeControl", ""),
                    end_time=h.get("EndTime", ""),
                    brilliant_count=c.get("brilliant_count", 0),
                    brilliant_moves=br_moves,
                    ply_count=c.get("ply_count", 0),
                    pgn_text=pgn_text,
                    site=site,
                    game_id=game_id,
                    review_moves=review_moves,
                ))
                return

        player = (args.player or "").lower().strip() or None
        white = h.get("White", "")
        black = h.get("Black", "")
        white_l = white.lower()
        black_l = black.lower()

        relevant_color: Optional[chess.Color] = None
        if player:
            if player == white_l or player in white_l:
                relevant_color = chess.WHITE
            elif player == black_l or player in black_l:
                relevant_color = chess.BLACK
            else:
                relevant_color = None

        board = game.board()
        br_moves: List[BrilliantMove] = []
        review_moves: List[MoveReview] = []
        ply = 0

        for move in game.mainline_moves():
            mover = board.turn
            before = board.copy(stack=False)
            fen_before = before.fen()
            board.push(move)
            fen_after = board.fen()
            ply += 1

            if relevant_color is not None and mover != relevant_color:
                best_before, best_move = analyse_best_move(engine, before, args.depth)
                info_after = engine.analyse(board, chess.engine.Limit(depth=args.depth))
                move_score = score_to_pawns(info_after["score"], mover)
                eval_before_white = best_before if mover == chess.WHITE else -best_before
                eval_after_white = move_score if mover == chess.WHITE else -move_score
                cp_loss = max(0.0, best_before - move_score)
                best_san = before.san(best_move) if best_move else ""
                review_moves.append(MoveReview(
                    ply=ply,
                    san=uci_to_san_with_move_no(before, move),
                    uci=move.uci(),
                    fen_before=fen_before,
                    fen_after=fen_after,
                    eval_before=eval_before_white,
                    eval_after=eval_after_white,
                    best_uci=best_move.uci() if best_move else "",
                    best_san=best_san,
                    cp_loss=cp_loss,
                    quality=classify_quality(cp_loss),
                    is_brilliant=False,
                ))
                continue

            best_before, best_move = analyse_best_move(engine, before, args.depth)
            info_after = engine.analyse(board, chess.engine.Limit(depth=args.depth))
            move_score = score_to_pawns(info_after["score"], mover)
            eval_before_white = best_before if mover == chess.WHITE else -best_before
            eval_after_white = move_score if mover == chess.WHITE else -move_score
            cp_loss = max(0.0, best_before - move_score)
            best_san = before.san(best_move) if best_move else ""

            is_brilliant = False
            if sacrifice_if_taken(engine, before, board, mover, args.depth, args.sacrifice):
                if best_before < args.max_winning_before:
                    near_best = (best_before - move_score) <= args.max_drop
                    not_bad_after = move_score >= args.min_eval_after
                    is_brilliant = near_best and not_bad_after

            if is_brilliant:
                br_moves.append(BrilliantMove(
                    san=uci_to_san_with_move_no(before, move),
                    ply=ply,
                    fen_before=fen_before,
                    fen_after=fen_after,
                    uci=move.uci(),
                    eval_before=eval_before_white,
                    eval_after=eval_after_white,
                ))

            quality = "brilliant" if is_brilliant else classify_quality(cp_loss)
            review_moves.append(MoveReview(
                ply=ply,
                san=uci_to_san_with_move_no(before, move),
                uci=move.uci(),
                fen_before=fen_before,
                fen_after=fen_after,
                eval_before=eval_before_white,
                eval_after=eval_after_white,
                best_uci=best_move.uci() if best_move else "",
                best_san=best_san,
                cp_loss=cp_loss,
                quality=quality,
                is_brilliant=is_brilliant,
            ))

        row = GameRow(
            key=key,
            date=h.get("Date", ""),
            white=white,
            black=black,
            result=h.get("Result", ""),
            time_control=h.get("TimeControl", ""),
            end_time=h.get("EndTime", ""),
            brilliant_count=len(br_moves),
            brilliant_moves=br_moves,
            ply_count=ply,
            pgn_text=pgn_text,
            site=site,
            game_id=game_id,
            review_moves=review_moves,
        )
        cache[key] = {
            "brilliant_count": row.brilliant_count,
            "brilliant_moves_detailed": [
                {
                    "san": m.san,
                    "ply": m.ply,
                    "fen_before": m.fen_before,
                    "fen_after": m.fen_after,
                    "uci": m.uci,
                    "eval_before": m.eval_before,
                    "eval_after": m.eval_after,
                }
                for m in br_moves
            ],
            "review_moves_detailed": [
                {
                    "ply": m.ply,
                    "san": m.san,
                    "uci": m.uci,
                    "fen_before": m.fen_before,
                    "fen_after": m.fen_after,
                    "eval_before": m.eval_before,
                    "eval_after": m.eval_after,
                    "best_uci": m.best_uci,
                    "best_san": m.best_san,
                    "cp_loss": m.cp_loss,
                    "quality": m.quality,
                    "is_brilliant": m.is_brilliant,
                }
                for m in review_moves
            ],
            "ply_count": row.ply_count,
        }
        rows.append(row)

    try:
        with open(args.pgn, "r", encoding="utf-8", errors="replace") as f:
            if args.last_games > 0:
                last_games: deque[chess.pgn.Game] = deque(maxlen=args.last_games)
                while True:
                    game = chess.pgn.read_game(f)
                    if game is None:
                        break
                    last_games.append(game)

                for game in last_games:
                    process_game(game)
            else:
                while True:
                    game = chess.pgn.read_game(f)
                    if game is None:
                        break
                    process_game(game)

    finally:
        engine.quit()
        if args.cache:
            with open(args.cache, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False, indent=2)

    # filter + sort
    filtered = [r for r in rows if r.brilliant_count >= args.min_count]
    filtered.sort(key=lambda r: (r.brilliant_count, r.ply_count), reverse=True)

    print(f"Games analyzed: {len(rows)}")
    print(f"Games with >= {args.min_count} brilliant-candidates: {len(filtered)}")
    print()
    
    for r in filtered[: args.top]:
        tc = r.time_control or "-"
        print(f"[{r.brilliant_count}] {r.date}  {r.white} vs {r.black}  {r.result}  TC:{tc}")
        if r.brilliant_moves:
            move_strs = [m.san for m in r.brilliant_moves]
            print("    Brilliant: " + ", ".join(move_strs))
        if r.game_id:
            print(f"    Chess.com: https://www.chess.com/analysis/game/live/{r.game_id}")
        print()

    # CSV output
    if args.csv:
        import csv
        with open(args.csv, "w", newline="", encoding="utf-8") as cf:
            w = csv.writer(cf)
            w.writerow(["brilliant_count","date","white","black","result","time_control","end_time","ply_count","brilliant_moves","chesscom_link"])
            for r in filtered:
                move_strs = " | ".join([m.san for m in r.brilliant_moves])
                chesscom = f"https://www.chess.com/analysis/game/live/{r.game_id}" if r.game_id else ""
                w.writerow([r.brilliant_count, r.date, r.white, r.black, r.result, r.time_control, r.end_time, r.ply_count, move_strs, chesscom])
        print(f"CSV written to: {args.csv}")

    # HTML output
    if args.html:
        html_path = generate_html_report(filtered[:args.top], args.html, args.player or "")
        if args.open:
            webbrowser.open(f"file://{os.path.abspath(html_path)}")

if __name__ == "__main__":
    main()
