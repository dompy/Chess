#!/usr/bin/env python3
"""
Brilliant Moves Analyzer - Web-based GUI
A user-friendly web interface for analyzing chess games to find brilliant moves.
Uses Flask for a local web server - no tkinter required.
"""

import json
import os
import sys
import threading
import webbrowser
import time
from pathlib import Path
from dataclasses import asdict
from typing import Optional, List, Dict, Any

# Check for Flask
try:
    from flask import Flask, render_template_string, request, jsonify, Response
    FLASK_OK = True
except ImportError:
    FLASK_OK = False

# Try to import the analysis module
try:
    from brilliant_tool import (
        GameRow, BrilliantMove, game_key, material_balance_white,
        sacrifice_if_taken, analyse_position, score_to_pawns,
        uci_to_san_with_move_no, generate_html_report, extract_game_id
    )
    import chess
    import chess.pgn
    import chess.engine
    CHESS_OK = True
except ImportError as e:
    CHESS_OK = False
    CHESS_ERROR = str(e)


# HTML Template for the web GUI
HTML_TEMPLATE = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>♟️ Brilliant Moves Analyzer</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            min-height: 100vh;
            color: #fff;
            padding: 20px;
        }
        
        .container { max-width: 1000px; margin: 0 auto; }
        
        h1 {
            text-align: center;
            color: #ffd700;
            font-size: 2.5em;
            margin-bottom: 10px;
        }
        
        .subtitle {
            text-align: center;
            color: #aaa;
            margin-bottom: 30px;
        }
        
        .card {
            background: rgba(22, 33, 62, 0.9);
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 20px;
            box-shadow: 0 4px 20px rgba(0,0,0,0.3);
        }
        
        .card h2 {
            color: #ffd700;
            font-size: 1.2em;
            margin-bottom: 15px;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        
        .form-group {
            margin-bottom: 15px;
        }
        
        .form-group label {
            display: block;
            margin-bottom: 5px;
            color: #ccc;
            font-size: 0.9em;
        }
        
        .form-group input[type="text"],
        .form-group input[type="number"],
        .form-group select {
            width: 100%;
            padding: 12px 15px;
            border: none;
            border-radius: 8px;
            background: #1f4068;
            color: #fff;
            font-size: 1em;
        }
        
        .form-group input:focus {
            outline: 2px solid #ffd700;
        }
        
        .form-row {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
        }
        
        .btn {
            padding: 12px 24px;
            border: none;
            border-radius: 8px;
            font-size: 1em;
            font-weight: bold;
            cursor: pointer;
            transition: all 0.2s;
            display: inline-flex;
            align-items: center;
            gap: 8px;
        }
        
        .btn:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,0.3); }
        .btn:active { transform: translateY(0); }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
        
        .btn-primary { background: #ffd700; color: #000; }
        .btn-danger { background: #f87171; color: #000; }
        .btn-success { background: #4ade80; color: #000; }
        .btn-secondary { background: #2a5298; color: #fff; }
        
        .btn-group {
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            margin-top: 15px;
        }
        
        .progress-section {
            margin-top: 20px;
        }
        
        .progress-bar {
            height: 8px;
            background: #1f4068;
            border-radius: 4px;
            overflow: hidden;
            margin: 10px 0;
        }
        
        .progress-bar-fill {
            height: 100%;
            background: linear-gradient(90deg, #ffd700, #ffed4a);
            width: 0%;
            transition: width 0.3s;
        }
        
        /* Evaluation Bar */
        .eval-section {
            margin: 15px 0;
            padding: 15px;
            background: rgba(0,0,0,0.3);
            border-radius: 8px;
        }
        
        .eval-section h4 {
            margin: 0 0 10px 0;
            color: #ffd700;
            font-size: 0.95em;
        }
        
        .eval-bar-container {
            display: flex;
            align-items: center;
            gap: 10px;
        }
        
        .eval-bar-outer {
            flex: 1;
            height: 28px;
            background: linear-gradient(90deg, #333 0%, #333 50%, #fff 50%, #fff 100%);
            border-radius: 4px;
            overflow: hidden;
            position: relative;
            border: 2px solid #444;
        }
        
        .eval-bar-indicator {
            position: absolute;
            top: 0;
            bottom: 0;
            width: 4px;
            background: #ffd700;
            left: 50%;
            transform: translateX(-50%);
            transition: left 0.3s ease;
            box-shadow: 0 0 8px rgba(255,215,0,0.8);
        }
        
        .eval-display {
            min-width: 70px;
            text-align: center;
            font-weight: bold;
            font-size: 1.1em;
            padding: 6px 12px;
            border-radius: 6px;
        }
        
        .eval-display.white-adv { background: #fff; color: #000; }
        .eval-display.black-adv { background: #333; color: #fff; }
        .eval-display.equal { background: #666; color: #fff; }
        .eval-display.mate { background: #ffd700; color: #000; }
        
        .eval-labels {
            display: flex;
            justify-content: space-between;
            font-size: 0.8em;
            color: #888;
            margin-top: 5px;
        }
        
        .current-game-eval {
            text-align: center;
            margin-top: 10px;
            font-size: 0.9em;
            color: #aaa;
        }
        
        .status {
            padding: 10px 15px;
            border-radius: 8px;
            background: rgba(0,0,0,0.2);
            font-size: 0.95em;
        }
        
        .status.success { border-left: 4px solid #4ade80; }
        .status.warning { border-left: 4px solid #ffd700; }
        .status.error { border-left: 4px solid #f87171; }
        .status.info { border-left: 4px solid #60a5fa; }
        
        .log-container {
            background: #0d1321;
            border-radius: 8px;
            padding: 15px;
            max-height: 300px;
            overflow-y: auto;
            font-family: 'Monaco', 'Consolas', monospace;
            font-size: 0.85em;
            line-height: 1.6;
        }
        
        .log-entry { margin-bottom: 4px; }
        .log-entry.brilliant { color: #ffd700; }
        .log-entry.error { color: #f87171; }
        .log-entry.success { color: #4ade80; }
        .log-entry.info { color: #60a5fa; }
        
        .tabs {
            display: flex;
            gap: 5px;
            margin-bottom: 20px;
            border-bottom: 2px solid #1f4068;
            padding-bottom: 5px;
        }
        
        .tab {
            padding: 10px 20px;
            background: transparent;
            border: none;
            color: #aaa;
            cursor: pointer;
            font-size: 1em;
            border-radius: 8px 8px 0 0;
            transition: all 0.2s;
        }
        
        .tab:hover { color: #fff; background: rgba(255,255,255,0.1); }
        .tab.active { color: #ffd700; background: #1f4068; }
        
        .tab-content { display: none; }
        .tab-content.active { display: block; }
        
        .settings-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
        }
        
        .help-section {
            background: rgba(0,0,0,0.2);
            padding: 20px;
            border-radius: 8px;
            margin-top: 15px;
        }
        
        .help-section h3 { color: #ffd700; margin-bottom: 10px; }
        .help-section p { color: #ccc; line-height: 1.6; margin-bottom: 10px; }
        .help-section code { background: #1f4068; padding: 2px 6px; border-radius: 4px; }
        
        .file-input-wrapper {
            display: flex;
            gap: 10px;
        }
        
        .file-input-wrapper input { flex: 1; }
        
        /* File Browser Modal */
        .modal-overlay {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.7);
            z-index: 1000;
            justify-content: center;
            align-items: center;
        }
        
        .modal-overlay.active { display: flex; }
        
        .modal {
            background: #16213e;
            border-radius: 12px;
            width: 90%;
            max-width: 600px;
            max-height: 80vh;
            display: flex;
            flex-direction: column;
            box-shadow: 0 10px 40px rgba(0,0,0,0.5);
        }
        
        .modal-header {
            padding: 15px 20px;
            border-bottom: 1px solid #1f4068;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        
        .modal-header h3 { margin: 0; color: #ffd700; }
        
        .modal-close {
            background: none;
            border: none;
            color: #aaa;
            font-size: 24px;
            cursor: pointer;
        }
        
        .modal-close:hover { color: #fff; }
        
        .modal-nav {
            padding: 10px 20px;
            background: #0d1321;
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
        }
        
        .modal-nav button {
            padding: 6px 12px;
            border: none;
            border-radius: 4px;
            background: #1f4068;
            color: #fff;
            cursor: pointer;
            font-size: 0.85em;
        }
        
        .modal-nav button:hover { background: #2a5298; }
        
        .modal-path {
            padding: 10px 20px;
            background: #0d1321;
            font-family: monospace;
            font-size: 0.85em;
            color: #aaa;
            border-bottom: 1px solid #1f4068;
            word-break: break-all;
        }
        
        .modal-body {
            flex: 1;
            overflow-y: auto;
            padding: 10px;
        }
        
        .file-list {
            list-style: none;
            margin: 0;
            padding: 0;
        }
        
        .file-item {
            padding: 10px 15px;
            border-radius: 6px;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 10px;
            transition: background 0.2s;
        }
        
        .file-item:hover { background: #1f4068; }
        .file-item.selected { background: #2a5298; }
        
        .file-item .icon { font-size: 1.2em; }
        .file-item .name { flex: 1; }
        .file-item .size { color: #888; font-size: 0.85em; }
        
        .file-item.dir .icon { color: #ffd700; }
        .file-item.file .icon { color: #60a5fa; }
        
        .modal-footer {
            padding: 15px 20px;
            border-top: 1px solid #1f4068;
            display: flex;
            gap: 10px;
            justify-content: flex-end;
        }
        
        /* Drag and Drop Zone */
        .drop-zone {
            border: 3px dashed #1f4068;
            border-radius: 12px;
            padding: 40px 20px;
            text-align: center;
            margin-bottom: 20px;
            transition: all 0.3s;
            cursor: pointer;
        }
        
        .drop-zone:hover {
            border-color: #ffd700;
            background: rgba(255, 215, 0, 0.05);
        }
        
        .drop-zone.drag-over {
            border-color: #ffd700;
            background: rgba(255, 215, 0, 0.15);
            transform: scale(1.02);
        }
        
        .drop-zone .drop-icon {
            font-size: 3em;
            margin-bottom: 10px;
        }
        
        .drop-zone .drop-text {
            color: #aaa;
            font-size: 1.1em;
        }
        
        .drop-zone .drop-text strong {
            color: #ffd700;
        }
        
        .drop-zone .file-info {
            margin-top: 15px;
            padding: 10px;
            background: rgba(0,0,0,0.3);
            border-radius: 8px;
            color: #4ade80;
            display: none;
        }
        
        .drop-zone .file-info.visible {
            display: block;
        }
        
        /* Save Dialog Mode */
        .modal.save-mode .modal-header h3::after {
            content: ' (Save As)';
            color: #aaa;
            font-size: 0.8em;
        }
        
        .save-filename-input {
            padding: 10px 20px;
            background: #0d1321;
            border-bottom: 1px solid #1f4068;
        }
        
        .save-filename-input input {
            width: 100%;
            padding: 10px;
            border: none;
            border-radius: 6px;
            background: #1f4068;
            color: #fff;
            font-size: 1em;
        }
        
        .save-filename-input input:focus {
            outline: 2px solid #ffd700;
        }
        
        .tooltip {
            position: relative;
            cursor: help;
        }
        
        .tooltip::after {
            content: attr(data-tip);
            position: absolute;
            bottom: 100%;
            left: 50%;
            transform: translateX(-50%);
            background: #000;
            color: #fff;
            padding: 5px 10px;
            border-radius: 4px;
            font-size: 0.8em;
            white-space: nowrap;
            opacity: 0;
            pointer-events: none;
            transition: opacity 0.2s;
        }
        
        .tooltip:hover::after { opacity: 1; }
        
        @media (max-width: 600px) {
            h1 { font-size: 1.8em; }
            .btn { padding: 10px 16px; font-size: 0.9em; }
            .form-row { grid-template-columns: 1fr; }
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>♟️ Brilliant Moves Analyzer</h1>
        <p class="subtitle">Find brilliant chess moves in your games using Stockfish analysis</p>
        
        <div class="tabs">
            <button class="tab active" data-tab="analysis">📊 Analysis</button>
            <button class="tab" data-tab="settings">⚙️ Settings</button>
            <button class="tab" data-tab="output">📄 Output</button>
            <button class="tab" data-tab="help">❓ Help</button>
        </div>
        
        <!-- Analysis Tab -->
        <div id="analysis" class="tab-content active">
            <!-- Drag and Drop Zone -->
            <div class="drop-zone" id="drop-zone">
                <div class="drop-icon">📄♟️</div>
                <div class="drop-text">
                    <strong>Drag & Drop</strong> your PGN file here<br>
                    <small>or click to browse</small>
                </div>
                <div class="file-info" id="drop-file-info"></div>
            </div>
            
            <div class="card">
                <h2>📁 File Selection</h2>
                <div class="form-group">
                    <label>PGN File Path</label>
                    <div class="file-input-wrapper">
                        <input type="text" id="pgn-path" placeholder="/path/to/your/games.pgn">
                        <button class="btn btn-secondary" onclick="openFileBrowser('pgn-path', '.pgn')">📂 Browse</button>
                    </div>
                </div>
                <div class="form-group">
                    <label>Stockfish Path</label>
                    <div class="file-input-wrapper">
                        <input type="text" id="stockfish-path" value="stockfish" placeholder="stockfish or /path/to/stockfish">
                        <button class="btn btn-secondary" onclick="openFileBrowser('stockfish-path', '')">📂 Browse</button>
                    </div>
                </div>
            </div>
            
            <div class="card">
                <h2>🎯 Player Filter (Optional)</h2>
                <div class="form-group">
                    <label>Player Name (only analyze this player's moves)</label>
                    <input type="text" id="player-filter" placeholder="YourUsername">
                </div>
            </div>
            
            <div class="card">
                <h2>🚀 Actions</h2>
                <div class="btn-group">
                    <button class="btn btn-primary" id="btn-start" onclick="startAnalysis()">
                        ▶️ Start Analysis
                    </button>
                    <button class="btn btn-danger" id="btn-stop" onclick="stopAnalysis()" disabled>
                        ⏹️ Stop
                    </button>
                    <button class="btn btn-secondary" onclick="clearCache()">
                        🧹 Clear Cache
                    </button>
                    <button class="btn btn-success" onclick="generateReport()">
                        📊 Generate HTML Report
                    </button>
                </div>
                
                <div class="progress-section">
                    <div id="status" class="status info">Ready to analyze</div>
                    <div class="progress-bar">
                        <div class="progress-bar-fill" id="progress-bar"></div>
                    </div>
                    <div id="progress-text" style="color: #aaa; font-size: 0.9em;">0 games analyzed</div>
                </div>
                
                <!-- Evaluation Bar for Current Position -->
                <div class="eval-section" id="eval-section" style="display:none;">
                    <h4>📊 Current Position Evaluation</h4>
                    <div class="eval-bar-container">
                        <span style="font-size:1.2em;">⬛</span>
                        <div class="eval-bar-outer">
                            <div class="eval-bar-indicator" id="eval-indicator"></div>
                        </div>
                        <span style="font-size:1.2em;">⬜</span>
                        <div class="eval-display equal" id="eval-display">0.0</div>
                    </div>
                    <div class="eval-labels">
                        <span>Black winning</span>
                        <span>Equal</span>
                        <span>White winning</span>
                    </div>
                    <div class="current-game-eval" id="current-game-eval"></div>
                </div>
            </div>
            
            <div class="card">
                <h2>📝 Log</h2>
                <div class="log-container" id="log"></div>
                <div class="btn-group">
                    <button class="btn btn-secondary" onclick="clearLog()">Clear Log</button>
                </div>
            </div>
        </div>
        
        <!-- Settings Tab -->
        <div id="settings" class="tab-content">
            <div class="card">
                <h2>🔧 Engine Settings</h2>
                <div class="settings-grid">
                    <div class="form-group">
                        <label>Analysis Depth</label>
                        <input type="number" id="depth" value="14" min="1" max="30">
                    </div>
                    <div class="form-group">
                        <label>CPU Threads</label>
                        <input type="number" id="threads" value="4" min="1" max="32">
                    </div>
                    <div class="form-group">
                        <label>Hash Size (MB)</label>
                        <input type="number" id="hash" value="256" min="16" max="8192">
                    </div>
                </div>
            </div>
            
            <div class="card">
                <h2>✨ Brilliant Move Criteria</h2>
                <div class="settings-grid">
                    <div class="form-group">
                        <label>Sacrifice Threshold (pawns)</label>
                        <input type="number" id="sacrifice" value="3" min="1" max="10">
                    </div>
                    <div class="form-group">
                        <label>Max Winning Before</label>
                        <input type="number" id="max-winning" value="6.0" step="0.5" min="0" max="20">
                    </div>
                    <div class="form-group">
                        <label>Min Eval After</label>
                        <input type="number" id="min-eval" value="-1.5" step="0.5" min="-10" max="10">
                    </div>
                    <div class="form-group">
                        <label>Max Drop from Best</label>
                        <input type="number" id="max-drop" value="0.5" step="0.1" min="0" max="5">
                    </div>
                </div>
            </div>
            
            <div class="card">
                <h2>🔍 Output Filters</h2>
                <div class="settings-grid">
                    <div class="form-group">
                        <label>Min Brilliant Count</label>
                        <input type="number" id="min-count" value="1" min="0" max="50">
                    </div>
                    <div class="form-group">
                        <label>Show Top N Games</label>
                        <input type="number" id="top-games" value="500" min="1" max="10000">
                    </div>
                </div>
            </div>
            
            <div class="card">
                <h2>💾 Cache</h2>
                <div class="form-group">
                    <label>Cache File</label>
                    <input type="text" id="cache-file" value=".brilliant_cache.json">
                </div>
            </div>
        </div>
        
        <!-- Output Tab -->
        <div id="output" class="tab-content">
            <div class="card">
                <h2>📄 CSV Output</h2>
                <div class="form-group">
                    <label>CSV Output Path (leave empty to skip)</label>
                    <div class="file-input-wrapper">
                        <input type="text" id="csv-path" placeholder="/path/to/output.csv">
                        <button class="btn btn-secondary" onclick="openSaveDialog('csv-path', '.csv')">📂 Browse</button>
                    </div>
                </div>
            </div>
            
            <div class="card">
                <h2>🌐 HTML Report</h2>
                <div class="form-group">
                    <label>HTML Output Path</label>
                    <div class="file-input-wrapper">
                        <input type="text" id="html-path" placeholder="/path/to/report.html">
                        <button class="btn btn-secondary" onclick="openSaveDialog('html-path', '.html')">📂 Browse</button>
                    </div>
                </div>
                <div class="form-group">
                    <label>
                        <input type="checkbox" id="open-html" checked>
                        Open HTML report in browser after generation
                    </label>
                </div>
            </div>
        </div>
        
        <!-- Help Tab -->
        <div id="help" class="tab-content">
            <div class="card">
                <h2>📖 How to Use</h2>
                
                <div class="help-section">
                    <h3>🎯 Quick Start</h3>
                    <p>1. Enter the path to your PGN file (exported from Chess.com or Lichess)</p>
                    <p>2. Ensure Stockfish is installed and the path is correct</p>
                    <p>3. (Optional) Enter your player name to filter analysis</p>
                    <p>4. Click "Start Analysis"</p>
                    <p>5. View results in the HTML report</p>
                </div>
                
                <div class="help-section">
                    <h3>⚙️ Settings Explained</h3>
                    <p><strong>Analysis Depth (14):</strong> Higher = more accurate but slower</p>
                    <p><strong>Sacrifice Threshold (3):</strong> Minimum material sacrifice in pawns</p>
                    <p><strong>Max Winning Before (6.0):</strong> Ignore if already winning by this much</p>
                    <p><strong>Min Eval After (-1.5):</strong> Position must not be worse than this</p>
                    <p><strong>Max Drop (0.5):</strong> Move must be within this of engine's best</p>
                </div>
                
                <div class="help-section">
                    <h3>🔑 HTML Report Keyboard Shortcuts</h3>
                    <p><code>← / →</code> Navigate moves</p>
                    <p><code>Home / End</code> Go to start/end</p>
                    <p><code>B</code> Next brilliant move</p>
                    <p><code>V</code> Previous brilliant move</p>
                </div>
                
                <div class="help-section">
                    <h3>✨ What is a "Brilliant" Move?</h3>
                    <p>A move is considered brilliant if it involves a significant material sacrifice 
                    but the engine still approves of the position. These are creative, tactical moves 
                    that demonstrate deep calculation.</p>
                </div>
            </div>
        </div>
    </div>
    
    <!-- File Browser Modal -->
    <div class="modal-overlay" id="file-browser-modal">
        <div class="modal" id="file-browser-modal-inner">
            <div class="modal-header">
                <h3 id="modal-title">📂 Select File</h3>
                <button class="modal-close" onclick="closeFileBrowser()">&times;</button>
            </div>
            <div class="modal-nav" id="modal-nav"></div>
            <div class="modal-path" id="modal-path">/</div>
            <div class="save-filename-input" id="save-filename-container" style="display:none;">
                <input type="text" id="save-filename" placeholder="filename.html">
            </div>
            <div class="modal-body">
                <ul class="file-list" id="file-list"></ul>
            </div>
            <div class="modal-footer">
                <button class="btn btn-secondary" onclick="closeFileBrowser()">Cancel</button>
                <button class="btn btn-primary" onclick="selectFile()">Select</button>
            </div>
        </div>
    </div>
    
    <script>
        // Tab switching
        document.querySelectorAll('.tab').forEach(tab => {
            tab.addEventListener('click', () => {
                document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
                document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
                tab.classList.add('active');
                document.getElementById(tab.dataset.tab).classList.add('active');
            });
        });
        
        // Logging
        function log(message, type = '') {
            const logEl = document.getElementById('log');
            const entry = document.createElement('div');
            entry.className = 'log-entry ' + type;
            entry.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
            logEl.appendChild(entry);
            logEl.scrollTop = logEl.scrollHeight;
        }
        
        function clearLog() {
            document.getElementById('log').innerHTML = '';
        }
        
        function setStatus(message, type = 'info') {
            const statusEl = document.getElementById('status');
            statusEl.textContent = message;
            statusEl.className = 'status ' + type;
        }
        
        function setProgress(percent, text) {
            document.getElementById('progress-bar').style.width = percent + '%';
            document.getElementById('progress-text').textContent = text;
        }
        
        // Get all settings
        function getSettings() {
            return {
                pgn_path: document.getElementById('pgn-path').value,
                stockfish_path: document.getElementById('stockfish-path').value,
                player_filter: document.getElementById('player-filter').value,
                depth: parseInt(document.getElementById('depth').value),
                threads: parseInt(document.getElementById('threads').value),
                hash: parseInt(document.getElementById('hash').value),
                sacrifice: parseInt(document.getElementById('sacrifice').value),
                max_winning: parseFloat(document.getElementById('max-winning').value),
                min_eval: parseFloat(document.getElementById('min-eval').value),
                max_drop: parseFloat(document.getElementById('max-drop').value),
                min_count: parseInt(document.getElementById('min-count').value),
                top_games: parseInt(document.getElementById('top-games').value),
                cache_file: document.getElementById('cache-file').value,
                csv_path: document.getElementById('csv-path').value,
                html_path: document.getElementById('html-path').value,
                open_html: document.getElementById('open-html').checked
            };
        }
        
        let analysisRunning = false;
        let eventSource = null;
        
        async function startAnalysis() {
            const settings = getSettings();
            
            if (!settings.pgn_path) {
                alert('Please enter a PGN file path');
                return;
            }
            
            analysisRunning = true;
            document.getElementById('btn-start').disabled = true;
            document.getElementById('btn-stop').disabled = false;
            
            setStatus('Starting analysis...', 'warning');
            log('Starting analysis...', 'info');
            setProgress(0, '0 games analyzed');
            
            try {
                // Use Server-Sent Events for progress updates
                eventSource = new EventSource('/api/analyze?' + new URLSearchParams(settings));
                
                eventSource.onmessage = (event) => {
                    const data = JSON.parse(event.data);
                    
                    if (data.type === 'progress') {
                        setProgress(data.percent || 0, data.message);
                        setStatus(data.status, 'warning');
                    } else if (data.type === 'eval') {
                        // Update evaluation bar
                        updateEvalBar(data.eval, data.game_info);
                    } else if (data.type === 'log') {
                        log(data.message, data.level || '');
                    } else if (data.type === 'complete') {
                        setStatus(data.message, 'success');
                        log(data.message, 'success');
                        hideEvalBar();
                        stopEventSource();
                    } else if (data.type === 'error') {
                        setStatus(data.message, 'error');
                        log(data.message, 'error');
                        stopEventSource();
                    }
                };
                
                eventSource.onerror = () => {
                    stopEventSource();
                    setStatus('Connection lost', 'error');
                };
                
            } catch (error) {
                log('Error: ' + error.message, 'error');
                setStatus('Error: ' + error.message, 'error');
                stopEventSource();
            }
        }
        
        function stopEventSource() {
            if (eventSource) {
                eventSource.close();
                eventSource = null;
            }
            analysisRunning = false;
            document.getElementById('btn-start').disabled = false;
            document.getElementById('btn-stop').disabled = true;
        }
        
        async function stopAnalysis() {
            try {
                await fetch('/api/stop', { method: 'POST' });
                log('Analysis stopped by user', 'warning');
                setStatus('Stopped', 'warning');
            } catch (error) {
                log('Error stopping: ' + error.message, 'error');
            }
            stopEventSource();
        }
        
        async function clearCache() {
            const cacheFile = document.getElementById('cache-file').value;
            try {
                const response = await fetch('/api/clear-cache', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ cache_file: cacheFile })
                });
                const result = await response.json();
                log(result.message, result.success ? 'success' : 'error');
                alert(result.message);
            } catch (error) {
                log('Error: ' + error.message, 'error');
            }
        }
        
        async function generateReport() {
            const settings = getSettings();
            setStatus('Generating report...', 'warning');
            log('Generating HTML report from cache...', 'info');
            
            try {
                const response = await fetch('/api/generate-report', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(settings)
                });
                const result = await response.json();
                
                if (result.success) {
                    log(result.message, 'success');
                    setStatus(result.message, 'success');
                    alert(result.message);
                } else {
                    log(result.message, 'error');
                    setStatus(result.message, 'error');
                    alert(result.message);
                }
            } catch (error) {
                log('Error: ' + error.message, 'error');
                setStatus('Error generating report', 'error');
            }
        }
        
        // Auto-fill output paths when PGN path changes
        document.getElementById('pgn-path').addEventListener('change', (e) => {
            const path = e.target.value;
            if (path) {
                const base = path.replace(/\\.pgn$/i, '');
                if (!document.getElementById('html-path').value) {
                    document.getElementById('html-path').value = base + '_brilliant.html';
                }
                if (!document.getElementById('csv-path').value) {
                    document.getElementById('csv-path').value = base + '_brilliant.csv';
                }
            }
        });
        
        log('GUI loaded. Ready to analyze.', 'success');
        
        // Default folder for save dialogs
        const DEFAULT_FOLDER = '/Users/nomantscho/PycharmProjects/Chess';
        
        // File Browser functionality
        let fileBrowserTarget = null;
        let fileBrowserFilter = '';
        let currentBrowsePath = '';
        let selectedFilePath = '';
        let isSaveMode = false;
        
        // Drag and Drop functionality
        const dropZone = document.getElementById('drop-zone');
        const dropFileInfo = document.getElementById('drop-file-info');
        
        dropZone.addEventListener('click', () => {
            openFileBrowser('pgn-path', '.pgn');
        });
        
        dropZone.addEventListener('dragover', (e) => {
            e.preventDefault();
            dropZone.classList.add('drag-over');
        });
        
        dropZone.addEventListener('dragleave', (e) => {
            e.preventDefault();
            dropZone.classList.remove('drag-over');
        });
        
        dropZone.addEventListener('drop', async (e) => {
            e.preventDefault();
            dropZone.classList.remove('drag-over');
            
            const files = e.dataTransfer.files;
            if (files.length > 0) {
                const file = files[0];
                
                // Check if it's a PGN file
                if (file.name.toLowerCase().endsWith('.pgn')) {
                    dropFileInfo.innerHTML = `<span style="color:#ffd700;">⏳ Uploading ${file.name}...</span>`;
                    dropFileInfo.classList.add('visible');
                    
                    // Upload the file to the server
                    const formData = new FormData();
                    formData.append('file', file);
                    
                    try {
                        const response = await fetch('/api/upload-pgn', {
                            method: 'POST',
                            body: formData
                        });
                        const result = await response.json();
                        
                        if (result.success) {
                            document.getElementById('pgn-path').value = result.path;
                            dropFileInfo.innerHTML = `<strong>✅ ${result.filename}</strong><br><small>${result.path}</small>`;
                            dropFileInfo.classList.add('visible');
                            document.getElementById('pgn-path').dispatchEvent(new Event('change'));
                            log(`PGN file loaded: ${result.path}`, 'success');
                        } else {
                            dropFileInfo.innerHTML = `<span style="color:#f87171;">❌ ${result.error}</span>`;
                            dropFileInfo.classList.add('visible');
                            log(`Upload error: ${result.error}`, 'error');
                        }
                    } catch (error) {
                        dropFileInfo.innerHTML = `<span style="color:#f87171;">❌ Upload failed: ${error.message}</span>`;
                        dropFileInfo.classList.add('visible');
                        log(`Upload error: ${error.message}`, 'error');
                    }
                } else {
                    dropFileInfo.innerHTML = `<span style="color:#f87171;">❌ Please drop a .pgn file</span>`;
                    dropFileInfo.classList.add('visible');
                }
            }
        });
        
        async function openFileBrowser(targetInputId, filter) {
            fileBrowserTarget = targetInputId;
            fileBrowserFilter = filter;
            selectedFilePath = '';
            isSaveMode = false;
            
            // Update modal UI for file selection
            document.getElementById('file-browser-modal-inner').classList.remove('save-mode');
            document.getElementById('modal-title').textContent = '📂 Select File';
            document.getElementById('save-filename-container').style.display = 'none';
            
            // Get starting paths
            const homeResp = await fetch('/api/home');
            const homeData = await homeResp.json();
            
            // Add default folder to nav
            let navPaths = [...homeData.paths];
            if (!navPaths.find(p => p.path === DEFAULT_FOLDER)) {
                navPaths.push({ name: 'Chess', path: DEFAULT_FOLDER });
            }
            
            // Build quick nav buttons
            const navEl = document.getElementById('modal-nav');
            navEl.innerHTML = navPaths.map(p => 
                `<button onclick="browseTo('${p.path.replace(/'/g, "\\'")}')">${p.name}</button>`
            ).join('');
            
            // Start in home or current value
            const currentValue = document.getElementById(targetInputId).value;
            let startPath = homeData.home;
            if (currentValue && currentValue !== 'stockfish') {
                const dir = currentValue.substring(0, currentValue.lastIndexOf('/'));
                if (dir) startPath = dir;
            }
            
            await browseTo(startPath);
            document.getElementById('file-browser-modal').classList.add('active');
        }
        
        async function openSaveDialog(targetInputId, extension) {
            fileBrowserTarget = targetInputId;
            fileBrowserFilter = '';  // Show all files in save mode
            selectedFilePath = '';
            isSaveMode = true;
            
            // Update modal UI for save mode
            document.getElementById('file-browser-modal-inner').classList.add('save-mode');
            document.getElementById('modal-title').textContent = '💾 Save As';
            document.getElementById('save-filename-container').style.display = 'block';
            
            // Set default filename based on PGN name or extension
            const pgnPath = document.getElementById('pgn-path').value;
            let defaultName = 'output' + extension;
            if (pgnPath) {
                const baseName = pgnPath.substring(pgnPath.lastIndexOf('/') + 1).replace(/\\.pgn$/i, '');
                defaultName = baseName + '_brilliant' + extension;
            }
            document.getElementById('save-filename').value = defaultName;
            
            // Get starting paths
            const homeResp = await fetch('/api/home');
            const homeData = await homeResp.json();
            
            // Add default folder to nav
            let navPaths = [...homeData.paths];
            if (!navPaths.find(p => p.path === DEFAULT_FOLDER)) {
                navPaths.push({ name: 'Chess', path: DEFAULT_FOLDER });
            }
            
            // Build quick nav buttons
            const navEl = document.getElementById('modal-nav');
            navEl.innerHTML = navPaths.map(p => 
                `<button onclick="browseTo('${p.path.replace(/'/g, "\\'")}')">${p.name}</button>`
            ).join('');
            
            // Start in default folder or current value directory
            const currentValue = document.getElementById(targetInputId).value;
            let startPath = DEFAULT_FOLDER;
            if (currentValue) {
                const dir = currentValue.substring(0, currentValue.lastIndexOf('/'));
                if (dir) startPath = dir;
            }
            
            await browseTo(startPath);
            document.getElementById('file-browser-modal').classList.add('active');
        }
        
        function closeFileBrowser() {
            document.getElementById('file-browser-modal').classList.remove('active');
            fileBrowserTarget = null;
        }
        
        async function browseTo(path) {
            currentBrowsePath = path;
            document.getElementById('modal-path').textContent = path;
            
            const resp = await fetch(`/api/browse?path=${encodeURIComponent(path)}&filter=${encodeURIComponent(fileBrowserFilter)}`);
            const data = await resp.json();
            
            if (!data.success) {
                alert('Error: ' + data.error);
                return;
            }
            
            if (data.is_file) {
                // File was selected directly
                selectedFilePath = data.selected;
                selectFile();
                return;
            }
            
            currentBrowsePath = data.path;
            document.getElementById('modal-path').textContent = data.path;
            
            const listEl = document.getElementById('file-list');
            listEl.innerHTML = data.items.map(item => {
                const icon = item.is_dir ? '📁' : '📄';
                const size = item.is_dir ? '' : formatSize(item.size);
                const cls = item.is_dir ? 'dir' : 'file';
                return `
                    <li class="file-item ${cls}" 
                        data-path="${item.path.replace(/"/g, '&quot;')}"
                        data-isdir="${item.is_dir}"
                        onclick="handleFileClick(this)"
                        ondblclick="handleFileDblClick(this)">
                        <span class="icon">${icon}</span>
                        <span class="name">${item.name}</span>
                        <span class="size">${size}</span>
                    </li>
                `;
            }).join('');
            
            selectedFilePath = '';
        }
        
        function formatSize(bytes) {
            if (bytes === 0) return '';
            const k = 1024;
            const sizes = ['B', 'KB', 'MB', 'GB'];
            const i = Math.floor(Math.log(bytes) / Math.log(k));
            return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
        }
        
        function handleFileClick(el) {
            // Clear previous selection
            document.querySelectorAll('.file-item.selected').forEach(e => e.classList.remove('selected'));
            el.classList.add('selected');
            
            if (el.dataset.isdir === 'false') {
                selectedFilePath = el.dataset.path;
                // In save mode, update filename field
                if (isSaveMode) {
                    const name = el.dataset.path.substring(el.dataset.path.lastIndexOf('/') + 1);
                    document.getElementById('save-filename').value = name;
                }
            } else {
                selectedFilePath = '';
            }
        }
        
        function handleFileDblClick(el) {
            if (el.dataset.isdir === 'true') {
                browseTo(el.dataset.path);
            } else {
                selectedFilePath = el.dataset.path;
                // In save mode, update filename and select
                if (isSaveMode) {
                    const name = el.dataset.path.substring(el.dataset.path.lastIndexOf('/') + 1);
                    document.getElementById('save-filename').value = name;
                }
                selectFile();
            }
        }
        
        function selectFile() {
            if (isSaveMode) {
                // In save mode, combine current path with filename
                const filename = document.getElementById('save-filename').value.trim();
                if (!filename) {
                    alert('Please enter a filename');
                    return;
                }
                selectedFilePath = currentBrowsePath + '/' + filename;
            } else {
                if (!selectedFilePath) {
                    // If no file selected, check if a directory is selected
                    const selected = document.querySelector('.file-item.selected');
                    if (selected && selected.dataset.isdir === 'false') {
                        selectedFilePath = selected.dataset.path;
                    } else {
                        alert('Please select a file');
                        return;
                    }
                }
            }
            
            document.getElementById(fileBrowserTarget).value = selectedFilePath;
            closeFileBrowser();
            
            // Trigger change event for auto-fill
            document.getElementById(fileBrowserTarget).dispatchEvent(new Event('change'));
        }
        
        // Override generateReport to auto-open save dialog if no path
        const originalGenerateReport = generateReport;
        generateReport = async function() {
            const htmlPath = document.getElementById('html-path').value;
            if (!htmlPath) {
                // Open save dialog first
                await openSaveDialog('html-path', '.html');
                return;
            }
            
            // Call original function
            setStatus('Generating report...', 'warning');
            log('Generating HTML report from cache...', 'info');
            
            try {
                const settings = getSettings();
                const response = await fetch('/api/generate-report', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(settings)
                });
                const result = await response.json();
                
                if (result.success) {
                    log(result.message, 'success');
                    setStatus(result.message, 'success');
                    alert(result.message);
                } else {
                    log(result.message, 'error');
                    setStatus(result.message, 'error');
                    alert(result.message);
                }
            } catch (error) {
                log('Error: ' + error.message, 'error');
                setStatus('Error generating report', 'error');
            }
        }
    </script>
</body>
</html>
'''


app = Flask(__name__)

# Global state for analysis
analysis_state = {
    'running': False,
    'stop_requested': False,
    'engine': None,
    'progress': 0,
    'message': '',
    'logs': []
}


@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route('/api/browse')
def browse_directory():
    """List files and directories for the file browser."""
    path = request.args.get('path', os.path.expanduser('~'))
    file_filter = request.args.get('filter', '')  # e.g., '.pgn'
    
    try:
        if not os.path.exists(path):
            path = os.path.expanduser('~')
        
        if os.path.isfile(path):
            # Return the file path if a file was selected
            return jsonify({
                'success': True,
                'selected': path,
                'is_file': True
            })
        
        items = []
        
        # Add parent directory option
        parent = os.path.dirname(path)
        if parent and parent != path:
            items.append({
                'name': '..',
                'path': parent,
                'is_dir': True,
                'size': 0
            })
        
        # List directory contents
        try:
            entries = os.listdir(path)
        except PermissionError:
            return jsonify({'success': False, 'error': 'Permission denied', 'path': path})
        
        dirs = []
        files = []
        
        for entry in entries:
            if entry.startswith('.'):
                continue  # Skip hidden files
            
            full_path = os.path.join(path, entry)
            try:
                is_dir = os.path.isdir(full_path)
                size = os.path.getsize(full_path) if not is_dir else 0
                
                item = {
                    'name': entry,
                    'path': full_path,
                    'is_dir': is_dir,
                    'size': size
                }
                
                if is_dir:
                    dirs.append(item)
                elif not file_filter or entry.lower().endswith(file_filter.lower()):
                    files.append(item)
            except (PermissionError, OSError):
                continue
        
        # Sort: directories first, then files
        dirs.sort(key=lambda x: x['name'].lower())
        files.sort(key=lambda x: x['name'].lower())
        items.extend(dirs)
        items.extend(files)
        
        return jsonify({
            'success': True,
            'path': path,
            'items': items,
            'is_file': False
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e), 'path': path})


@app.route('/api/home')
def get_home():
    """Get common starting paths."""
    home = os.path.expanduser('~')
    paths = [
        {'name': 'Home', 'path': home},
        {'name': 'Desktop', 'path': os.path.join(home, 'Desktop')},
        {'name': 'Downloads', 'path': os.path.join(home, 'Downloads')},
        {'name': 'Documents', 'path': os.path.join(home, 'Documents')},
    ]
    # Filter to existing paths
    paths = [p for p in paths if os.path.exists(p['path'])]
    return jsonify({'paths': paths, 'home': home})


@app.route('/api/check-file')
def check_file():
    """Check if a file exists at the given path."""
    path = request.args.get('path', '')
    exists = os.path.isfile(path) if path else False
    return jsonify({'exists': exists, 'path': path})


@app.route('/api/upload-pgn', methods=['POST'])
def upload_pgn():
    """Handle PGN file upload from drag & drop."""
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'No file provided'})
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'No file selected'})
    
    if not file.filename.lower().endswith('.pgn'):
        return jsonify({'success': False, 'error': 'Please upload a .pgn file'})
    
    # Save to the Chess project folder
    save_dir = '/Users/nomantscho/PycharmProjects/Chess'
    if not os.path.exists(save_dir):
        save_dir = os.path.expanduser('~')
    
    # Use original filename or make it unique
    filename = file.filename
    save_path = os.path.join(save_dir, filename)
    
    # If file already exists with same name, use it (likely the same file)
    # Otherwise save the uploaded file
    if not os.path.exists(save_path):
        try:
            file.save(save_path)
        except Exception as e:
            return jsonify({'success': False, 'error': f'Could not save file: {e}'})
    
    return jsonify({
        'success': True, 
        'path': save_path,
        'filename': filename
    })


@app.route('/api/analyze')
def analyze():
    """Run analysis with Server-Sent Events for progress updates."""
    if not CHESS_OK:
        def error_gen():
            yield f"data: {json.dumps({'type': 'error', 'message': f'Chess module not available: {CHESS_ERROR}'})}\n\n"
        return Response(error_gen(), mimetype='text/event-stream')
    
    # Get parameters
    pgn_path = request.args.get('pgn_path', '')
    stockfish_path = request.args.get('stockfish_path', 'stockfish')
    player_filter = request.args.get('player_filter', '').lower().strip() or None
    depth = int(request.args.get('depth', 14))
    threads = int(request.args.get('threads', 4))
    hash_size = int(request.args.get('hash', 256))
    sacrifice = int(request.args.get('sacrifice', 3))
    max_winning = float(request.args.get('max_winning', 6.0))
    min_eval = float(request.args.get('min_eval', -1.5))
    max_drop = float(request.args.get('max_drop', 0.5))
    min_count = int(request.args.get('min_count', 1))
    top_games = int(request.args.get('top_games', 500))
    cache_file = request.args.get('cache_file', '.brilliant_cache.json')
    csv_path = request.args.get('csv_path', '')
    html_path = request.args.get('html_path', '')
    open_html = request.args.get('open_html', 'true').lower() == 'true'
    
    def generate():
        analysis_state['running'] = True
        analysis_state['stop_requested'] = False
        
        try:
            # Validate PGN path
            if not pgn_path or not os.path.exists(pgn_path):
                yield f"data: {json.dumps({'type': 'error', 'message': f'PGN file not found: {pgn_path}'})}\n\n"
                return
            
            # Load cache
            cache = {}
            if cache_file and os.path.exists(cache_file):
                with open(cache_file, 'r', encoding='utf-8') as f:
                    cache = json.load(f)
                yield f"data: {json.dumps({'type': 'log', 'message': f'Loaded cache with {len(cache)} entries', 'level': 'info'})}\n\n"
            
            # Start engine
            yield f"data: {json.dumps({'type': 'log', 'message': f'Starting Stockfish: {stockfish_path}', 'level': 'info'})}\n\n"
            
            try:
                engine = chess.engine.SimpleEngine.popen_uci(stockfish_path)
                engine.configure({"Threads": threads, "Hash": hash_size})
                analysis_state['engine'] = engine
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': f'Could not start Stockfish: {e}'})}\n\n"
                return
            
            # Process games
            rows = []
            game_count = 0
            
            with open(pgn_path, 'r', encoding='utf-8', errors='replace') as f:
                while not analysis_state['stop_requested']:
                    game = chess.pgn.read_game(f)
                    if game is None:
                        break
                    
                    game_count += 1
                    h = game.headers
                    key = game_key(h)
                    site = h.get("Link", h.get("Site", ""))
                    game_id_val = extract_game_id(site)
                    
                    # Get PGN text
                    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
                    pgn_text = game.accept(exporter)
                    
                    white = h.get("White", "")
                    black = h.get("Black", "")
                    
                    # Update progress
                    yield f"data: {json.dumps({'type': 'progress', 'percent': 0, 'message': f'{game_count} games analyzed', 'status': f'Analyzing: {white} vs {black}'})}\n\n"
                    
                    # Check cache
                    if key in cache:
                        c = cache[key]
                        cached_moves = c.get("brilliant_moves_detailed", [])
                        br_moves = []
                        
                        if cached_moves and isinstance(cached_moves[0], dict):
                            br_moves = [BrilliantMove(**m) for m in cached_moves]
                        
                        if br_moves or c.get("brilliant_count", 0) == 0:
                            rows.append(GameRow(
                                key=key,
                                date=h.get("Date", ""),
                                white=white,
                                black=black,
                                result=h.get("Result", ""),
                                time_control=h.get("TimeControl", ""),
                                end_time=h.get("EndTime", ""),
                                brilliant_count=c.get("brilliant_count", 0),
                                brilliant_moves=br_moves,
                                ply_count=c.get("ply_count", 0),
                                pgn_text=pgn_text,
                                site=site,
                                game_id=game_id_val,
                            ))
                            if br_moves:
                                yield f"data: {json.dumps({'type': 'log', 'message': f'[Cache] {white} vs {black}: {len(br_moves)} brilliant', 'level': ''})}\n\n"
                            continue
                    
                    # Analyze game
                    white_l = white.lower()
                    black_l = black.lower()
                    
                    relevant_color = None
                    if player_filter:
                        if player_filter == white_l or player_filter in white_l:
                            relevant_color = chess.WHITE
                        elif player_filter == black_l or player_filter in black_l:
                            relevant_color = chess.BLACK
                    
                    board = game.board()
                    br_moves = []
                    ply = 0
                    
                    for move in game.mainline_moves():
                        if analysis_state['stop_requested']:
                            break
                        
                        mover = board.turn
                        before = board.copy(stack=False)
                        fen_before = before.fen()
                        board.push(move)
                        fen_after = board.fen()
                        ply += 1
                        
                        if relevant_color is not None and mover != relevant_color:
                            continue
                        
                        if not sacrifice_if_taken(engine, before, board, mover, depth, sacrifice):
                            continue
                        
                        best_before, _ = analyse_position(engine, before, depth, 1)
                        
                        if best_before >= max_winning:
                            continue
                        
                        info_after = engine.analyse(board, chess.engine.Limit(depth=depth))
                        move_score = score_to_pawns(info_after["score"], mover)
                        
                        near_best = (best_before - move_score) <= max_drop
                        not_bad_after = move_score >= min_eval
                        
                        if near_best and not_bad_after:
                            br_moves.append(BrilliantMove(
                                san=uci_to_san_with_move_no(before, move),
                                ply=ply,
                                fen_before=fen_before,
                                fen_after=fen_after,
                                uci=move.uci(),
                            ))
                    
                    if analysis_state['stop_requested']:
                        break
                    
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
                        game_id=game_id_val,
                    )
                    
                    cache[key] = {
                        "brilliant_count": row.brilliant_count,
                        "brilliant_moves_detailed": [
                            {"san": m.san, "ply": m.ply, "fen_before": m.fen_before,
                             "fen_after": m.fen_after, "uci": m.uci}
                            for m in br_moves
                        ],
                        "ply_count": row.ply_count,
                    }
                    rows.append(row)
                    
                    if br_moves:
                        move_strs = ", ".join([m.san for m in br_moves])
                        yield f"data: {json.dumps({'type': 'log', 'message': f'✨ {white} vs {black}: {move_strs}', 'level': 'brilliant'})}\n\n"
            
            # Clean up engine
            if analysis_state['engine']:
                try:
                    analysis_state['engine'].quit()
                except:
                    pass
                analysis_state['engine'] = None
            
            # Save cache
            if cache_file:
                with open(cache_file, 'w', encoding='utf-8') as f:
                    json.dump(cache, f, ensure_ascii=False, indent=2)
                yield f"data: {json.dumps({'type': 'log', 'message': f'Cache saved: {len(cache)} entries', 'level': 'info'})}\n\n"
            
            # Filter and sort
            filtered = [r for r in rows if r.brilliant_count >= min_count]
            filtered.sort(key=lambda r: (r.brilliant_count, r.ply_count), reverse=True)
            filtered = filtered[:top_games]
            
            yield f"data: {json.dumps({'type': 'log', 'message': f'Games analyzed: {len(rows)}', 'level': 'info'})}\n\n"
            yield f"data: {json.dumps({'type': 'log', 'message': f'Games with >= {min_count} brilliant: {len(filtered)}', 'level': 'info'})}\n\n"
            
            # Generate CSV
            if csv_path:
                import csv
                with open(csv_path, 'w', newline='', encoding='utf-8') as cf:
                    w = csv.writer(cf)
                    w.writerow(["brilliant_count", "date", "white", "black", "result",
                               "time_control", "end_time", "ply_count", "brilliant_moves", "chesscom_link"])
                    for r in filtered:
                        move_strs = " | ".join([m.san for m in r.brilliant_moves])
                        chesscom = f"https://www.chess.com/analysis/game/live/{r.game_id}" if r.game_id else ""
                        w.writerow([r.brilliant_count, r.date, r.white, r.black, r.result,
                                   r.time_control, r.end_time, r.ply_count, move_strs, chesscom])
                yield f"data: {json.dumps({'type': 'log', 'message': f'CSV saved: {csv_path}', 'level': 'success'})}\n\n"
            
            # Generate HTML
            if html_path:
                generate_html_report(filtered, html_path, player_filter or '')
                yield f"data: {json.dumps({'type': 'log', 'message': f'HTML report saved: {html_path}', 'level': 'success'})}\n\n"
                
                if open_html:
                    webbrowser.open(f"file://{os.path.abspath(html_path)}")
            
            total_brilliant = sum(r.brilliant_count for r in filtered)
            yield f"data: {json.dumps({'type': 'complete', 'message': f'✅ Complete! Found {total_brilliant} brilliant moves in {len(filtered)} games'})}\n\n"
            
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': f'Error: {str(e)}'})}\n\n"
        finally:
            analysis_state['running'] = False
            if analysis_state['engine']:
                try:
                    analysis_state['engine'].quit()
                except:
                    pass
                analysis_state['engine'] = None
    
    return Response(generate(), mimetype='text/event-stream')


@app.route('/api/stop', methods=['POST'])
def stop_analysis():
    """Stop the running analysis."""
    analysis_state['stop_requested'] = True
    if analysis_state['engine']:
        try:
            analysis_state['engine'].quit()
        except:
            pass
        analysis_state['engine'] = None
    return jsonify({'success': True, 'message': 'Stop requested'})


@app.route('/api/clear-cache', methods=['POST'])
def clear_cache():
    """Clear the analysis cache."""
    data = request.get_json() or {}
    cache_file = data.get('cache_file', '.brilliant_cache.json')
    
    if cache_file and os.path.exists(cache_file):
        try:
            os.remove(cache_file)
            return jsonify({'success': True, 'message': f'Cache deleted: {cache_file}'})
        except Exception as e:
            return jsonify({'success': False, 'message': f'Error deleting cache: {e}'})
    else:
        return jsonify({'success': True, 'message': 'No cache file found'})


@app.route('/api/generate-report', methods=['POST'])
def generate_report_endpoint():
    """Generate HTML report from cached data."""
    if not CHESS_OK:
        return jsonify({'success': False, 'message': f'Chess module not available: {CHESS_ERROR}'})
    
    data = request.get_json() or {}
    cache_file = data.get('cache_file', '.brilliant_cache.json')
    html_path = data.get('html_path', '')
    min_count = int(data.get('min_count', 1))
    top_games = int(data.get('top_games', 500))
    player_filter = data.get('player_filter', '')
    open_html = data.get('open_html', True)
    
    if not html_path:
        return jsonify({'success': False, 'message': 'Please specify an HTML output path'})
    
    if not cache_file or not os.path.exists(cache_file):
        return jsonify({'success': False, 'message': 'No cache file found. Please run analysis first.'})
    
    try:
        with open(cache_file, 'r', encoding='utf-8') as f:
            cache = json.load(f)
        
        # Reconstruct rows from cache
        rows = []
        for key, c_data in cache.items():
            parts = key.split("|")
            br_moves = [BrilliantMove(**m) for m in c_data.get("brilliant_moves_detailed", [])]
            
            rows.append(GameRow(
                key=key,
                date=parts[0] if len(parts) > 0 else "",
                white=parts[1] if len(parts) > 1 else "",
                black=parts[2] if len(parts) > 2 else "",
                result=parts[4] if len(parts) > 4 else "",
                time_control="",
                end_time=parts[3] if len(parts) > 3 else "",
                brilliant_count=c_data.get("brilliant_count", 0),
                brilliant_moves=br_moves,
                ply_count=c_data.get("ply_count", 0),
                pgn_text="",
                site="",
                game_id="",
            ))
        
        filtered = [r for r in rows if r.brilliant_count >= min_count]
        filtered.sort(key=lambda r: (r.brilliant_count, r.ply_count), reverse=True)
        filtered = filtered[:top_games]
        
        generate_html_report(filtered, html_path, player_filter)
        
        if open_html:
            webbrowser.open(f"file://{os.path.abspath(html_path)}")
        
        return jsonify({'success': True, 'message': f'HTML report generated: {html_path}'})
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error generating report: {e}'})


def main():
    if not FLASK_OK:
        print("Flask is not installed. Installing...")
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "flask"])
        print("Flask installed. Please restart the script.")
        return
    
    if not CHESS_OK:
        print(f"Warning: Chess module not available: {CHESS_ERROR}")
        print("Install with: pip install chess")
    
    # Try different ports if 5000 is blocked (macOS Monterey+ uses 5000 for AirPlay)
    ports_to_try = [8080, 8000, 5001, 5050, 3000]
    port = None
    
    import socket
    for p in ports_to_try:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('127.0.0.1', p))
                port = p
                break
        except OSError:
            continue
    
    if port is None:
        port = 8080
        print(f"Warning: Could not find free port, trying {port}")
    
    url = f"http://127.0.0.1:{port}"
    
    print(f"\n{'='*50}")
    print("♟️  Brilliant Moves Analyzer - Web GUI")
    print(f"{'='*50}")
    print(f"\n🌐 Open your browser to: {url}")
    print(f"\nPress Ctrl+C to stop the server\n")
    
    # Open browser after a short delay
    def open_browser():
        time.sleep(1.5)
        webbrowser.open(url)
    
    threading.Thread(target=open_browser, daemon=True).start()
    
    # Run Flask app - use 127.0.0.1 explicitly
    try:
        app.run(host='127.0.0.1', port=port, debug=False, threaded=True, use_reloader=False)
    except OSError as e:
        print(f"\nError starting server: {e}")
        print("Try closing other applications using the port, or run:")
        print(f"  python brilliant_web_gui.py")


if __name__ == "__main__":
    main()
