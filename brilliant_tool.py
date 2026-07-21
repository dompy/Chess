#!/usr/bin/env python3
import argparse
import json
import os
import webbrowser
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

def extract_game_id(site_url: str) -> str:
    """Extract game ID from Chess.com or Lichess URL."""
    if not site_url:
        return ""
    # Chess.com: https://www.chess.com/game/live/12345678
    if "chess.com" in site_url:
        parts = site_url.rstrip('/').split('/')
        for i, p in enumerate(parts):
            if p in ('live', 'daily', 'game') and i + 1 < len(parts):
                return parts[i + 1].split('?')[0]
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
    """Generate an interactive HTML report with embedded chessboard."""
    
    html_content = '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Brilliant Moves Analysis</title>
    <link rel="stylesheet" href="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.css">
    <style>
        * { box-sizing: border-box; }
        body { 
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            margin: 0; padding: 20px; 
            background: #1a1a2e; color: #eee;
        }
        h1 { color: #ffd700; text-align: center; }
        .stats { text-align: center; margin-bottom: 20px; color: #aaa; }
        .container { display: flex; gap: 20px; flex-wrap: wrap; }
        .games-list { 
            flex: 1; min-width: 300px; max-width: 400px;
            max-height: 80vh; overflow-y: auto;
            background: #16213e; border-radius: 8px; padding: 10px;
        }
        .game-card {
            background: #1f4068; border-radius: 8px; padding: 12px; margin-bottom: 10px;
            cursor: pointer; transition: all 0.2s;
            border-left: 4px solid transparent;
        }
        .game-card:hover { background: #2a5298; }
        .game-card.selected { border-left-color: #ffd700; background: #2a5298; }
        .game-card .header { display: flex; justify-content: space-between; margin-bottom: 8px; }
        .game-card .players { font-weight: bold; }
        .game-card .brilliant-count { 
            background: #ffd700; color: #000; padding: 2px 8px; 
            border-radius: 12px; font-weight: bold;
        }
        .game-card .meta { font-size: 12px; color: #aaa; }
        .game-card .moves { 
            margin-top: 8px; font-size: 13px; 
            background: rgba(0,0,0,0.2); padding: 6px; border-radius: 4px;
        }
        .game-card .move-link {
            display: inline-block; margin: 2px 4px; padding: 2px 6px;
            background: #ffd700; color: #000; border-radius: 4px;
            text-decoration: none; font-weight: bold; cursor: pointer;
        }
        .game-card .move-link:hover { background: #ffed4a; }
        
        .analysis-panel {
            flex: 2; min-width: 500px;
            background: #16213e; border-radius: 8px; padding: 20px;
        }
        #board-container { width: 100%; max-width: 500px; margin: 0 auto; }
        #board { width: 100%; }
        .controls { 
            display: flex; justify-content: center; gap: 10px; 
            margin: 15px 0; flex-wrap: wrap;
        }
        .controls button {
            padding: 10px 20px; border: none; border-radius: 6px;
            background: #1f4068; color: #fff; cursor: pointer;
            font-size: 16px; transition: background 0.2s;
        }
        .controls button:hover { background: #2a5298; }
        .controls button:disabled { opacity: 0.5; cursor: not-allowed; }
        
        .move-info {
            text-align: center; margin: 15px 0; padding: 15px;
            background: rgba(255,215,0,0.1); border-radius: 8px;
        }
        .move-info .current-move { font-size: 24px; font-weight: bold; color: #fff; }
        .move-info .current-move.brilliant { color: #ffd700; }
        .move-info .current-move.brilliant::before { content: '✨ '; }
        .move-info .current-move.brilliant::after { content: ' ✨'; }
        .move-info .fen { font-size: 11px; color: #666; word-break: break-all; margin-top: 10px; }
        
        /* Evaluation Bar */
        .eval-container {
            display: flex;
            align-items: center;
            gap: 10px;
            margin: 15px 0;
            padding: 10px;
            background: rgba(0,0,0,0.3);
            border-radius: 8px;
        }
        .eval-bar {
            flex: 1;
            height: 24px;
            background: #333;
            border-radius: 4px;
            overflow: hidden;
            position: relative;
        }
        .eval-bar-fill {
            height: 100%;
            background: linear-gradient(90deg, #fff 0%, #fff 100%);
            width: 50%;
            transition: width 0.3s ease;
            position: relative;
        }
        .eval-bar-fill::after {
            content: '';
            position: absolute;
            right: 0;
            top: 0;
            bottom: 0;
            width: 3px;
            background: #ffd700;
        }
        .eval-bar-black {
            position: absolute;
            right: 0;
            top: 0;
            bottom: 0;
            background: #333;
            transition: width 0.3s ease;
        }
        .eval-value {
            min-width: 60px;
            text-align: center;
            font-weight: bold;
            font-size: 16px;
            padding: 4px 8px;
            border-radius: 4px;
        }
        .eval-value.white-winning { background: #fff; color: #000; }
        .eval-value.black-winning { background: #333; color: #fff; }
        .eval-value.equal { background: #666; color: #fff; }
        .eval-value.mate { background: #ffd700; color: #000; }
        
        /* NEW: Brilliant moves panel */
        .brilliant-panel {
            background: rgba(255,215,0,0.15); border: 2px solid #ffd700;
            border-radius: 8px; padding: 15px; margin: 15px 0;
        }
        .brilliant-panel h3 { 
            margin: 0 0 10px 0; color: #ffd700; font-size: 16px;
        }
        .brilliant-panel .brilliant-list {
            display: flex; flex-wrap: wrap; gap: 8px;
        }
        .brilliant-panel .brilliant-move-btn {
            background: #ffd700; color: #000; border: none;
            padding: 8px 14px; border-radius: 6px; cursor: pointer;
            font-weight: bold; font-size: 14px; transition: all 0.2s;
        }
        .brilliant-panel .brilliant-move-btn:hover { 
            background: #ffed4a; transform: scale(1.05); 
        }
        .brilliant-panel .brilliant-move-btn.active {
            outline: 3px solid #fff; transform: scale(1.1);
        }
        .brilliant-panel .no-brilliant {
            color: #888; font-style: italic;
        }
        
        /* NEW: Move list with highlights */
        .move-list {
            background: rgba(0,0,0,0.3); border-radius: 8px;
            padding: 10px; margin: 15px 0; max-height: 150px;
            overflow-y: auto; font-family: monospace; font-size: 13px;
            line-height: 1.8;
        }
        .move-list .move {
            display: inline-block; padding: 2px 6px; margin: 1px;
            border-radius: 4px; cursor: pointer; transition: background 0.2s;
        }
        .move-list .move:hover { background: rgba(255,255,255,0.2); }
        .move-list .move.current { background: #2a5298; }
        .move-list .move.brilliant { 
            background: #ffd700; color: #000; font-weight: bold;
        }
        .move-list .move.brilliant.current {
            outline: 2px solid #fff;
        }
        .move-list .move-number { color: #888; margin-right: 2px; }
        
        .external-links { 
            display: flex; gap: 10px; justify-content: center; 
            margin-top: 15px; flex-wrap: wrap;
        }
        .external-links a {
            padding: 8px 16px; border-radius: 6px; text-decoration: none;
            font-weight: bold; transition: opacity 0.2s;
        }
        .external-links a:hover { opacity: 0.8; }
        .external-links .chesscom { background: #769656; color: white; }
        .external-links .lichess { background: #b58863; color: white; }
        
        .pgn-display {
            margin-top: 20px; padding: 15px; background: rgba(0,0,0,0.3);
            border-radius: 8px; font-family: monospace; font-size: 12px;
            max-height: 150px; overflow-y: auto; white-space: pre-wrap;
        }
        
        /* Player filter controls */
        .player-filter {
            display: flex; align-items: center; gap: 10px;
            margin: 15px 0; padding: 10px 15px;
            background: rgba(0,0,0,0.3); border-radius: 8px;
            flex-wrap: wrap; justify-content: center;
        }
        .player-filter label {
            font-weight: bold; color: #ffd700;
        }
        .player-filter #player-filter-buttons {
            display: flex; gap: 10px; flex-wrap: wrap;
        }
        .player-filter .filter-btn {
            padding: 8px 16px; border: 2px solid #444;
            background: #1f4068; color: #fff; border-radius: 6px;
            cursor: pointer; font-size: 14px; transition: all 0.2s;
        }
        .player-filter .filter-btn:hover {
            background: #2a5298; border-color: #666;
        }
        .player-filter .filter-btn.active {
            background: #ffd700; color: #000; border-color: #ffd700;
            font-weight: bold;
        }
        
        @media (max-width: 900px) {
            .container { flex-direction: column; }
            .games-list { max-width: 100%; max-height: 300px; }
            .analysis-panel { min-width: auto; }
        }
    </style>
</head>
<body>
    <h1>♟️ Brilliant Moves Analysis</h1>
    <div class="stats">
        <span id="total-games">0</span> games analyzed | 
        <span id="brilliant-games">0</span> games with brilliant moves |
        <span id="total-brilliant">0</span> total brilliant candidates
    </div>
    
    <div class="container">
        <div class="games-list" id="games-list"></div>
        
        <div class="analysis-panel">
            <div id="board-container">
                <div id="board"></div>
            </div>
            
            <div class="controls">
                <button id="btn-start" title="Start">⏮</button>
                <button id="btn-prev" title="Previous">◀</button>
                <button id="btn-next" title="Next">▶</button>
                <button id="btn-end" title="End">⏭</button>
                <button id="btn-flip" title="Flip Board">🔄</button>
                <button id="btn-prev-brilliant" title="Previous Brilliant">⏮✨</button>
                <button id="btn-next-brilliant" title="Next Brilliant">✨⏭</button>
            </div>
            
            <!-- Evaluation Bar -->
            <div class="eval-container">
                <span style="color:#fff;font-weight:bold;">⬜</span>
                <div class="eval-bar">
                    <div class="eval-bar-fill" id="eval-bar-fill"></div>
                </div>
                <span style="color:#333;font-weight:bold;">⬛</span>
                <div class="eval-value equal" id="eval-value">0.0</div>
            </div>
            
            <div class="move-info">
                <div class="current-move" id="current-move">Select a game</div>
                <div id="move-number"></div>
                <div class="fen" id="current-fen"></div>
            </div>
            
            <!-- Player filter for brilliant moves -->
            <div class="player-filter">
                <label>Show brilliant moves for:</label>
                <button class="filter-btn active" data-filter="all">All Players</button>
                <div id="player-filter-buttons"></div>
            </div>
            
            <!-- NEW: Brilliant moves quick-jump panel -->
            <div class="brilliant-panel">
                <h3>✨ Brilliant Moves in This Game</h3>
                <div class="brilliant-list" id="brilliant-list">
                    <span class="no-brilliant">Select a game to see brilliant moves</span>
                </div>
            </div>
            
            <!-- NEW: Full move list with brilliant highlights -->
            <div class="move-list" id="move-list"></div>
            
            <div class="external-links" id="external-links"></div>
            
            <div class="pgn-display" id="pgn-display">
                Select a game from the list to view its PGN and analyze moves.
            </div>
        </div>
    </div>

    <script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
    <script src="https://unpkg.com/@chrisoakman/chessboardjs@1.0.0/dist/chessboard-1.0.0.min.js"></script>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/chess.js/0.10.3/chess.min.js"></script>
    <script>
        const GAMES_DATA = ''' + json.dumps([{
            'key': r.key,
            'date': r.date,
            'white': r.white,
            'black': r.black,
            'result': r.result,
            'time_control': r.time_control,
            'brilliant_count': r.brilliant_count,
            'brilliant_moves': [{'san': m.san, 'ply': m.ply, 'fen_before': m.fen_before, 'fen_after': m.fen_after, 'uci': m.uci, 'eval_before': getattr(m, 'eval_before', 0), 'eval_after': getattr(m, 'eval_after', 0)} for m in r.brilliant_moves],
            'pgn': r.pgn_text,
            'site': r.site,
            'game_id': r.game_id,
        } for r in rows], indent=2) + ''';
        
        const PLAYER_FILTER = ''' + json.dumps(player.lower() if player else "") + ''';
        
        let board = null;
        let game = new Chess();
        let currentGame = null;
        let moveHistory = [];
        let currentMoveIndex = -1;
        let orientation = 'white';
        let brilliantPlies = new Set();
        let brilliantEvals = {};  // Map of ply -> {before, after}
        let playerFilter = 'all';  // 'all', or a specific username
        
        function initBoard() {
            board = Chessboard('board', {
                position: 'start',
                pieceTheme: 'https://chessboardjs.com/img/chesspieces/wikipedia/{piece}.png',
                moveSpeed: 300,
                snapbackSpeed: 300,
                snapSpeed: 100
            });
            $(window).resize(() => board.resize());
        }
        
        function renderGamesList() {
            const container = document.getElementById('games-list');
            container.innerHTML = '';
            
            // Debug info
            console.log('GAMES_DATA loaded:', GAMES_DATA.length, 'games');
            if (GAMES_DATA.length > 0) {
                console.log('First game:', GAMES_DATA[0]);
            }
            
            if (GAMES_DATA.length === 0) {
                container.innerHTML = '<div style="padding: 20px; color: #aaa; text-align: center;">No games found. Make sure the analysis completed successfully and found games with brilliant moves.</div>';
                return;
            }
            
            let totalBrilliant = 0;
            GAMES_DATA.forEach((g, idx) => {
                totalBrilliant += g.brilliant_count;
                
                const card = document.createElement('div');
                card.className = 'game-card';
                card.dataset.index = idx;
                
                const movesHtml = g.brilliant_moves.map((m, mi) => 
                    `<span class="move-link" data-game="${idx}" data-move="${mi}">${m.san}</span>`
                ).join(' ');
                
                card.innerHTML = `
                    <div class="header">
                        <span class="players">${g.white} vs ${g.black}</span>
                        <span class="brilliant-count">✨ ${g.brilliant_count}</span>
                    </div>
                    <div class="meta">${g.date} | ${g.result} | ${g.time_control || '-'}</div>
                    ${movesHtml ? `<div class="moves">Brilliant: ${movesHtml}</div>` : ''}
                `;
                
                card.addEventListener('click', (e) => {
                    if (!e.target.classList.contains('move-link')) {
                        selectGame(idx);
                    }
                });
                
                container.appendChild(card);
            });
            
            document.getElementById('total-games').textContent = GAMES_DATA.length;
            document.getElementById('brilliant-games').textContent = GAMES_DATA.filter(g => g.brilliant_count > 0).length;
            document.getElementById('total-brilliant').textContent = totalBrilliant;
            
            document.querySelectorAll('.move-link').forEach(el => {
                el.addEventListener('click', (e) => {
                    e.stopPropagation();
                    const gameIdx = parseInt(e.target.dataset.game);
                    const moveIdx = parseInt(e.target.dataset.move);
                    selectGame(gameIdx);
                    const bm = GAMES_DATA[gameIdx].brilliant_moves[moveIdx];
                    // Use animation to show the brilliant move
                    setTimeout(() => {
                        showBrilliantMoveWithAnimation(bm.ply, bm.uci);
                    }, 100);
                });
            });
        }
        
        function selectGame(idx) {
            currentGame = GAMES_DATA[idx];
            
            document.querySelectorAll('.game-card').forEach((c, i) => {
                c.classList.toggle('selected', i === idx);
            });
            
            // Update player filter buttons for this game
            updatePlayerFilterButtons();
            
            // Apply filter and build brilliant plies set
            updateFilteredBrilliantMoves();
            
            // Parse PGN and build move history
            game = new Chess();
            moveHistory = [{fen: game.fen(), san: 'Start'}];
            
            if (currentGame.pgn) {
                game.load_pgn(currentGame.pgn);
                const moves = game.history({verbose: true});
                game.reset();
                
                moves.forEach(m => {
                    game.move(m);
                    moveHistory.push({fen: game.fen(), san: m.san, from: m.from, to: m.to});
                });
            }
            
            currentMoveIndex = moveHistory.length - 1;
            updateBoard();
            updateEvalBar();
            updateBrilliantPanel();
            updateMoveList();
            updatePgnDisplay();
            updateExternalLinks();
        }
        
        function getFilteredBrilliantMoves() {
            if (!currentGame) return [];
            
            return currentGame.brilliant_moves.filter(m => {
                if (playerFilter === 'all') return true;
                
                // Odd ply = White's move (1, 3, 5...), Even ply = Black's move (2, 4, 6...)
                const isWhiteMove = m.ply % 2 === 1;
                const movingPlayer = isWhiteMove ? currentGame.white : currentGame.black;
                
                // Filter by username (case-insensitive)
                return movingPlayer.toLowerCase().includes(playerFilter.toLowerCase());
            });
        }
        
        function updateFilteredBrilliantMoves() {
            const filteredMoves = getFilteredBrilliantMoves();
            
            brilliantPlies = new Set(filteredMoves.map(m => m.ply));
            brilliantEvals = {};
            filteredMoves.forEach(m => {
                brilliantEvals[m.ply] = { before: m.eval_before || 0, after: m.eval_after || 0 };
            });
        }
        
        function updatePlayerFilterButtons() {
            const container = document.getElementById('player-filter-buttons');
            if (!currentGame) {
                container.innerHTML = '';
                return;
            }
            
            // Get unique player names
            const players = [currentGame.white, currentGame.black];
            
            container.innerHTML = players.map(p => 
                `<button class="filter-btn${playerFilter === p.toLowerCase() ? ' active' : ''}" data-filter="${p.toLowerCase()}">${p}</button>`
            ).join('');
            
            // Update "All" button active state
            const allBtn = document.querySelector('.filter-btn[data-filter="all"]');
            if (allBtn) {
                allBtn.classList.toggle('active', playerFilter === 'all');
            }
            
            // Add click handlers for new buttons
            container.querySelectorAll('.filter-btn').forEach(btn => {
                btn.addEventListener('click', handlePlayerFilterClick);
            });
        }
        
        function handlePlayerFilterClick(e) {
            const btn = e.target.closest('.filter-btn');
            if (!btn) return;
            
            // Update active state
            document.querySelectorAll('.player-filter .filter-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            
            // Update filter and refresh displays
            playerFilter = btn.dataset.filter;
            updateFilteredBrilliantMoves();
            updateBrilliantPanel();
            updateMoveList();
        }
        
        function goToMove(ply) {
            if (ply >= 0 && ply < moveHistory.length) {
                currentMoveIndex = ply;
                updateBoard();
                updateEvalBar();
                updateMoveList();
                updateExternalLinks();
            }
        }
        
        function goToNextBrilliant() {
            const sortedPlies = [...brilliantPlies].sort((a,b) => a - b);
            const next = sortedPlies.find(p => p > currentMoveIndex);
            if (next !== undefined) goToMove(next);
        }
        
        function goToPrevBrilliant() {
            const sortedPlies = [...brilliantPlies].sort((a,b) => b - a);
            const prev = sortedPlies.find(p => p < currentMoveIndex);
            if (prev !== undefined) goToMove(prev);
        }
        
        function updateEvalBar() {
            const evalBarFill = document.getElementById('eval-bar-fill');
            const evalValue = document.getElementById('eval-value');
            
            // Get eval for current position
            let evalScore = 0;
            
            // Check if current move is a brilliant move with eval data
            if (brilliantEvals[currentMoveIndex]) {
                evalScore = brilliantEvals[currentMoveIndex].after;
            } else if (brilliantEvals[currentMoveIndex - 1]) {
                // Use previous brilliant move's "after" as baseline
                evalScore = brilliantEvals[currentMoveIndex - 1].after;
            } else {
                // Find nearest brilliant move for reference
                const sortedPlies = Object.keys(brilliantEvals).map(Number).sort((a,b) => a - b);
                const nearestPly = sortedPlies.find(p => p <= currentMoveIndex);
                if (nearestPly !== undefined) {
                    evalScore = brilliantEvals[nearestPly].after;
                }
            }
            
            // Convert eval to bar percentage (clamped between -10 and +10)
            const clampedEval = Math.max(-10, Math.min(10, evalScore));
            const percentage = 50 + (clampedEval * 5); // -10 = 0%, 0 = 50%, +10 = 100%
            
            evalBarFill.style.width = percentage + '%';
            
            // Format eval display
            let evalText;
            if (Math.abs(evalScore) >= 100) {
                evalText = evalScore > 0 ? 'M+' : 'M-';
                evalValue.className = 'eval-value mate';
            } else {
                evalText = (evalScore >= 0 ? '+' : '') + evalScore.toFixed(1);
                if (evalScore > 0.5) {
                    evalValue.className = 'eval-value white-winning';
                } else if (evalScore < -0.5) {
                    evalValue.className = 'eval-value black-winning';
                } else {
                    evalValue.className = 'eval-value equal';
                }
            }
            evalValue.textContent = evalText;
        }
        
        function updateBoard() {
            if (currentMoveIndex >= 0 && currentMoveIndex < moveHistory.length) {
                const pos = moveHistory[currentMoveIndex];
                board.position(pos.fen);
                
                const moveNum = Math.floor((currentMoveIndex + 1) / 2);
                const isWhite = currentMoveIndex % 2 === 1;
                const moveText = currentMoveIndex === 0 ? 'Starting position' : 
                    `${moveNum}${isWhite ? '.' : '...'} ${pos.san}`;
                
                const moveEl = document.getElementById('current-move');
                moveEl.textContent = moveText;
                document.getElementById('move-number').textContent = `Move ${currentMoveIndex} of ${moveHistory.length - 1}`;
                document.getElementById('current-fen').textContent = pos.fen;
                
                // Highlight if brilliant
                const isBrilliant = brilliantPlies.has(currentMoveIndex);
                moveEl.classList.toggle('brilliant', isBrilliant);
            }
        }
        
        function updateBrilliantPanel() {
            const container = document.getElementById('brilliant-list');
            const filteredMoves = getFilteredBrilliantMoves();
            
            if (!currentGame || filteredMoves.length === 0) {
                const msg = currentGame ? 'No brilliant moves for selected player(s)' : 'Select a game to see brilliant moves';
                container.innerHTML = `<span class="no-brilliant">${msg}</span>`;
                return;
            }
            
            container.innerHTML = filteredMoves.map((m, i) => {
                const isWhite = m.ply % 2 === 1;
                const colorIcon = isWhite ? '⬜' : '⬛';
                return `<button class="brilliant-move-btn" data-ply="${m.ply}" data-uci="${m.uci}">${colorIcon} ${m.san}</button>`;
            }).join('');
            
            container.querySelectorAll('.brilliant-move-btn').forEach(btn => {
                btn.addEventListener('click', () => {
                    const ply = parseInt(btn.dataset.ply);
                    const uci = btn.dataset.uci;
                    showBrilliantMoveWithAnimation(ply, uci);
                });
            });
        }
        
        function showBrilliantMoveWithAnimation(ply, uci) {
            // First go to the position BEFORE the brilliant move
            const beforePly = ply - 1;
            if (beforePly >= 0) {
                goToMove(beforePly);
                
                // Highlight the button as active
                document.querySelectorAll('.brilliant-move-btn').forEach(b => b.classList.remove('active'));
                const activeBtn = document.querySelector(`.brilliant-move-btn[data-ply="${ply}"]`);
                if (activeBtn) activeBtn.classList.add('active');
                
                // After a short delay, animate the brilliant move
                setTimeout(() => {
                    if (uci && uci.length >= 4) {
                        const from = uci.substring(0, 2);
                        const to = uci.substring(2, 4);
                        
                        // Animate the piece moving
                        board.move(from + '-' + to);
                        
                        // Update internal state to the position after the move
                        currentMoveIndex = ply;
                        updateEvalBar();
                        updateMoveList();
                        updateExternalLinks();
                        
                        // Update move display
                        const pos = moveHistory[ply];
                        const moveNum = Math.floor((ply + 1) / 2);
                        const isWhite = ply % 2 === 1;
                        const moveText = `${moveNum}${isWhite ? '.' : '...'} ${pos.san}`;
                        
                        const moveEl = document.getElementById('current-move');
                        moveEl.textContent = moveText;
                        moveEl.classList.add('brilliant');
                        document.getElementById('move-number').textContent = `Move ${ply} of ${moveHistory.length - 1}`;
                        document.getElementById('current-fen').textContent = pos.fen;
                    } else {
                        // Fallback: just go to the move
                        goToMove(ply);
                    }
                }, 400);
            } else {
                // If there's no "before" position, just go to the move
                goToMove(ply);
            }
        }
        
        function updateMoveList() {
            const container = document.getElementById('move-list');
            if (!currentGame || moveHistory.length <= 1) {
                container.innerHTML = '<span style="color:#888">No moves</span>';
                return;
            }
            
            let html = '';
            for (let i = 1; i < moveHistory.length; i++) {
                const m = moveHistory[i];
                const isWhite = i % 2 === 1;
                const moveNum = Math.floor((i + 1) / 2);
                
                if (isWhite) {
                    html += `<span class="move-number">${moveNum}.</span>`;
                }
                
                const isBrilliant = brilliantPlies.has(i);
                const isCurrent = i === currentMoveIndex;
                const classes = ['move'];
                if (isBrilliant) classes.push('brilliant');
                if (isCurrent) classes.push('current');
                
                html += `<span class="${classes.join(' ')}" data-ply="${i}">${m.san}${isBrilliant ? '!!' : ''}</span> `;
            }
            
            container.innerHTML = html;
            
            container.querySelectorAll('.move').forEach(el => {
                el.addEventListener('click', () => {
                    goToMove(parseInt(el.dataset.ply));
                });
            });
            
            // Scroll current move into view
            const currentEl = container.querySelector('.move.current');
            if (currentEl) currentEl.scrollIntoView({block: 'nearest'});
        }
        
        function updatePgnDisplay() {
            const container = document.getElementById('pgn-display');
            if (!currentGame) {
                container.textContent = 'Select a game to view PGN';
                return;
            }
            container.textContent = currentGame.pgn || 'No PGN available';
        }
        
        function updateExternalLinks() {
            const container = document.getElementById('external-links');
            if (!currentGame) {
                container.innerHTML = '';
                return;
            }
            
            const currentFen = moveHistory[currentMoveIndex]?.fen || '';
            const encodedFen = encodeURIComponent(currentFen);
            
            let html = '';
            
            if (currentGame.game_id) {
                const ply = currentMoveIndex > 0 ? currentMoveIndex : '';
                const chesscomUrl = `https://www.chess.com/analysis/game/live/${currentGame.game_id}${ply ? '?tab=analysis&move=' + ply : ''}`;
                html += `<a href="${chesscomUrl}" target="_blank" class="chesscom">Open in Chess.com</a>`;
            }
            
            html += `<a href="https://lichess.org/analysis/${encodedFen}" target="_blank" class="lichess">Analyze on Lichess</a>`;
            
            container.innerHTML = html;
        }
        
        // Controls
        document.getElementById('btn-start').addEventListener('click', () => goToMove(0));
        document.getElementById('btn-prev').addEventListener('click', () => goToMove(currentMoveIndex - 1));
        document.getElementById('btn-next').addEventListener('click', () => goToMove(currentMoveIndex + 1));
        document.getElementById('btn-end').addEventListener('click', () => goToMove(moveHistory.length - 1));
        document.getElementById('btn-flip').addEventListener('click', () => {
            orientation = orientation === 'white' ? 'black' : 'white';
            board.orientation(orientation);
        });
        document.getElementById('btn-prev-brilliant').addEventListener('click', goToPrevBrilliant);
        document.getElementById('btn-next-brilliant').addEventListener('click', goToNextBrilliant);
        
        // Player filter - attach handler to the "All" button
        document.querySelector('.filter-btn[data-filter="all"]').addEventListener('click', handlePlayerFilterClick);
        
        // Initialize with PLAYER_FILTER if provided
        if (PLAYER_FILTER) {
            playerFilter = PLAYER_FILTER;
            // Update the "All" button state
            document.querySelector('.filter-btn[data-filter="all"]').classList.remove('active');
        }
        
        // Keyboard navigation
        document.addEventListener('keydown', (e) => {
            if (e.key === 'ArrowLeft') goToMove(currentMoveIndex - 1);
            if (e.key === 'ArrowRight') goToMove(currentMoveIndex + 1);
            if (e.key === 'Home') goToMove(0);
            if (e.key === 'End') goToMove(moveHistory.length - 1);
            if (e.key === 'b' || e.key === 'B') goToNextBrilliant();
            if (e.key === 'v' || e.key === 'V') goToPrevBrilliant();
        });
        
        // Init
        initBoard();
        renderGamesList();
        if (GAMES_DATA.length > 0) selectGame(0);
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
    args = ap.parse_args()

    # cache
    cache: Dict[str, dict] = {}
    if args.cache and os.path.exists(args.cache):
        with open(args.cache, "r", encoding="utf-8") as f:
            cache = json.load(f)

    engine = chess.engine.SimpleEngine.popen_uci(args.stockfish)
    engine.configure({"Threads": args.threads, "Hash": args.hash})

    rows: List[GameRow] = []
    try:
        with open(args.pgn, "r", encoding="utf-8", errors="replace") as f:
            while True:
                game = chess.pgn.read_game(f)
                if game is None:
                    break

                h = game.headers
                key = game_key(h)
                site = h.get("Link", h.get("Site", ""))
                game_id = extract_game_id(site)
                
                # Get full PGN text
                exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
                pgn_text = game.accept(exporter)
                
                if key in cache:
                    c = cache[key]
                    # Reconstruct BrilliantMove objects from cache
                    cached_moves = c.get("brilliant_moves_detailed", [])
                    br_moves = []
                    
                    if cached_moves:
                        if isinstance(cached_moves[0], dict):
                            br_moves = [BrilliantMove(**m) for m in cached_moves]
                        else:
                            # Old cache format - just strings, need to re-analyze
                            # Skip cache for this game
                            pass
                    
                    # Only use cache if we have proper brilliant move data OR count is 0
                    if br_moves or c.get("brilliant_count", 0) == 0:
                        rows.append(GameRow(
                            key=key,
                            date=h.get("Date",""),
                            white=h.get("White",""),
                            black=h.get("Black",""),
                            result=h.get("Result",""),
                            time_control=h.get("TimeControl",""),
                            end_time=h.get("EndTime",""),
                            brilliant_count=c.get("brilliant_count", 0),
                            brilliant_moves=br_moves,
                            ply_count=c.get("ply_count", 0),
                            pgn_text=pgn_text,
                            site=site,
                            game_id=game_id,
                        ))
                        continue
                    # Otherwise fall through to re-analyze the game

                player = (args.player or "").lower().strip() or None
                white = h.get("White","")
                black = h.get("Black","")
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
                ply = 0

                for move in game.mainline_moves():
                    mover = board.turn
                    before = board.copy(stack=False)
                    fen_before = before.fen()
                    board.push(move)
                    fen_after = board.fen()
                    ply += 1

                    if relevant_color is not None and mover != relevant_color:
                        continue

                    if not sacrifice_if_taken(engine, before, board, mover, args.depth, args.sacrifice):
                        continue

                    best_before, _ = analyse_position(engine, before, args.depth, args.multipv)

                    if best_before >= args.max_winning_before:
                        continue

                    info_after = engine.analyse(board, chess.engine.Limit(depth=args.depth))
                    move_score = score_to_pawns(info_after["score"], mover)

                    near_best = (best_before - move_score) <= args.max_drop
                    not_bad_after = move_score >= args.min_eval_after

                    if near_best and not_bad_after:
                        # Convert evaluations to white's POV for consistency
                        eval_before_white = best_before if mover == chess.WHITE else -best_before
                        eval_after_white = move_score if mover == chess.WHITE else -move_score
                        
                        br_moves.append(BrilliantMove(
                            san=uci_to_san_with_move_no(before, move),
                            ply=ply,
                            fen_before=fen_before,
                            fen_after=fen_after,
                            uci=move.uci(),
                            eval_before=eval_before_white,
                            eval_after=eval_after_white,
                        ))

                row = GameRow(
                    key=key,
                    date=h.get("Date",""),
                    white=white,
                    black=black,
                    result=h.get("Result",""),
                    time_control=h.get("TimeControl",""),
                    end_time=h.get("EndTime",""),
                    brilliant_count=len(br_moves),
                    brilliant_moves=br_moves,
                    ply_count=ply,
                    pgn_text=pgn_text,
                    site=site,
                    game_id=game_id,
                )
                cache[key] = {
                    "brilliant_count": row.brilliant_count,
                    "brilliant_moves_detailed": [
                        {"san": m.san, "ply": m.ply, "fen_before": m.fen_before, "fen_after": m.fen_after, 
                         "uci": m.uci, "eval_before": m.eval_before, "eval_after": m.eval_after}
                        for m in br_moves
                    ],
                    "ply_count": row.ply_count,
                }
                rows.append(row)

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
