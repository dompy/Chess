#!/usr/bin/env python3
"""
Brilliant Moves Analyzer - GUI Application
A user-friendly interface for analyzing chess games to find brilliant moves.
"""

import json
import os
import sys
import threading
import webbrowser
from pathlib import Path
from tkinter import (
    Tk, Frame, Label, Entry, Button, Text, Scrollbar, Spinbox,
    filedialog, messagebox, StringVar, IntVar, DoubleVar, BooleanVar,
    Checkbutton, ttk, END, WORD, BOTH, LEFT, RIGHT, TOP, BOTTOM, X, Y, W, E, N, S
)
from typing import Optional, List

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
    IMPORTS_OK = True
except ImportError as e:
    IMPORTS_OK = False
    IMPORT_ERROR = str(e)


class ModernStyle:
    """Modern color scheme and styling constants."""
    # Colors
    BG_DARK = "#1a1a2e"
    BG_CARD = "#16213e"
    BG_HOVER = "#1f4068"
    BG_ACCENT = "#2a5298"
    TEXT_PRIMARY = "#ffffff"
    TEXT_SECONDARY = "#aaaaaa"
    GOLD = "#ffd700"
    SUCCESS = "#4ade80"
    ERROR = "#f87171"
    
    # Fonts
    FONT_TITLE = ("Segoe UI", 18, "bold")
    FONT_HEADER = ("Segoe UI", 12, "bold")
    FONT_BODY = ("Segoe UI", 10)
    FONT_SMALL = ("Segoe UI", 9)
    FONT_MONO = ("Consolas", 10)


class BrilliantAnalyzerGUI:
    def __init__(self, root: Tk):
        self.root = root
        self.root.title("♟️ Brilliant Moves Analyzer")
        self.root.geometry("900x700")
        self.root.minsize(800, 600)
        
        # Configure dark theme
        self.root.configure(bg=ModernStyle.BG_DARK)
        
        # Variables for settings
        self.pgn_path = StringVar()
        self.stockfish_path = StringVar(value="stockfish")
        self.player_filter = StringVar()
        self.depth = IntVar(value=14)
        self.threads = IntVar(value=4)
        self.hash_size = IntVar(value=256)
        self.sacrifice_threshold = IntVar(value=3)
        self.max_winning_before = DoubleVar(value=6.0)
        self.min_eval_after = DoubleVar(value=-1.5)
        self.max_drop = DoubleVar(value=0.5)
        self.min_brilliant_count = IntVar(value=0)  # Changed to 0 to show all analyzed games
        self.top_games = IntVar(value=500)
        self.csv_output = StringVar()
        self.html_output = StringVar()
        self.open_html = BooleanVar(value=True)
        self.cache_file = StringVar(value=".brilliant_cache.json")
        
        # Analysis state
        self.is_analyzing = False
        self.analysis_thread: Optional[threading.Thread] = None
        self.engine: Optional[chess.engine.SimpleEngine] = None
        
        # Build the GUI
        self._create_widgets()
        
    def _create_widgets(self):
        """Create all GUI widgets."""
        # Main container
        main_frame = Frame(self.root, bg=ModernStyle.BG_DARK)
        main_frame.pack(fill=BOTH, expand=True, padx=20, pady=20)
        
        # Title
        title_frame = Frame(main_frame, bg=ModernStyle.BG_DARK)
        title_frame.pack(fill=X, pady=(0, 20))
        
        Label(
            title_frame,
            text="♟️ Brilliant Moves Analyzer",
            font=ModernStyle.FONT_TITLE,
            fg=ModernStyle.GOLD,
            bg=ModernStyle.BG_DARK
        ).pack()
        
        Label(
            title_frame,
            text="Find brilliant chess moves in your games using Stockfish analysis",
            font=ModernStyle.FONT_SMALL,
            fg=ModernStyle.TEXT_SECONDARY,
            bg=ModernStyle.BG_DARK
        ).pack()
        
        # Create notebook for tabs
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TNotebook', background=ModernStyle.BG_DARK, borderwidth=0)
        style.configure('TNotebook.Tab', 
                       background=ModernStyle.BG_CARD,
                       foreground=ModernStyle.TEXT_PRIMARY,
                       padding=[15, 8],
                       font=ModernStyle.FONT_BODY)
        style.map('TNotebook.Tab',
                 background=[('selected', ModernStyle.BG_ACCENT)],
                 foreground=[('selected', ModernStyle.TEXT_PRIMARY)])
        
        notebook = ttk.Notebook(main_frame)
        notebook.pack(fill=BOTH, expand=True)
        
        # Tab 1: Main Analysis
        analysis_tab = Frame(notebook, bg=ModernStyle.BG_DARK)
        notebook.add(analysis_tab, text="📊 Analysis")
        self._create_analysis_tab(analysis_tab)
        
        # Tab 2: Settings
        settings_tab = Frame(notebook, bg=ModernStyle.BG_DARK)
        notebook.add(settings_tab, text="⚙️ Settings")
        self._create_settings_tab(settings_tab)
        
        # Tab 3: Output
        output_tab = Frame(notebook, bg=ModernStyle.BG_DARK)
        notebook.add(output_tab, text="📄 Output")
        self._create_output_tab(output_tab)
        
        # Tab 4: Help
        help_tab = Frame(notebook, bg=ModernStyle.BG_DARK)
        notebook.add(help_tab, text="❓ Help")
        self._create_help_tab(help_tab)
        
    def _create_card(self, parent, title: str) -> Frame:
        """Create a styled card container."""
        card = Frame(parent, bg=ModernStyle.BG_CARD, padx=15, pady=15)
        card.pack(fill=X, pady=5)
        
        if title:
            Label(
                card,
                text=title,
                font=ModernStyle.FONT_HEADER,
                fg=ModernStyle.GOLD,
                bg=ModernStyle.BG_CARD
            ).pack(anchor=W, pady=(0, 10))
        
        return card
    
    def _create_labeled_entry(self, parent, label: str, variable, width: int = 40) -> Entry:
        """Create a labeled entry field."""
        frame = Frame(parent, bg=ModernStyle.BG_CARD)
        frame.pack(fill=X, pady=3)
        
        Label(
            frame,
            text=label,
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD,
            width=20,
            anchor=W
        ).pack(side=LEFT)
        
        entry = Entry(
            frame,
            textvariable=variable,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            insertbackground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            width=width
        )
        entry.pack(side=LEFT, fill=X, expand=True, padx=(10, 0))
        
        return entry
    
    def _create_labeled_spinbox(self, parent, label: str, variable, from_: float, to: float, 
                                 increment: float = 1, width: int = 10) -> Spinbox:
        """Create a labeled spinbox."""
        frame = Frame(parent, bg=ModernStyle.BG_CARD)
        frame.pack(fill=X, pady=3)
        
        Label(
            frame,
            text=label,
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD,
            width=25,
            anchor=W
        ).pack(side=LEFT)
        
        spinbox = Spinbox(
            frame,
            textvariable=variable,
            from_=from_,
            to=to,
            increment=increment,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            buttonbackground=ModernStyle.BG_ACCENT,
            relief="flat",
            width=width
        )
        spinbox.pack(side=LEFT, padx=(10, 0))
        
        return spinbox
    
    def _create_button(self, parent, text: str, command, style: str = "primary", width: int = None) -> Button:
        """Create a styled button."""
        colors = {
            "primary": (ModernStyle.BG_ACCENT, ModernStyle.TEXT_PRIMARY),
            "success": (ModernStyle.SUCCESS, "#000000"),
            "gold": (ModernStyle.GOLD, "#000000"),
            "danger": (ModernStyle.ERROR, "#000000"),
        }
        bg, fg = colors.get(style, colors["primary"])
        
        btn = Button(
            parent,
            text=text,
            command=command,
            font=ModernStyle.FONT_BODY,
            bg=bg,
            fg=fg,
            activebackground=ModernStyle.BG_HOVER,
            activeforeground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            cursor="hand2",
            padx=15,
            pady=8
        )
        if width:
            btn.configure(width=width)
        
        return btn
    
    def _create_analysis_tab(self, parent):
        """Create the main analysis tab."""
        # Scrollable frame
        canvas = ttk.Scrollbar(parent, orient="vertical")
        
        # File Selection Card
        file_card = self._create_card(parent, "📁 File Selection")
        
        # PGN File
        pgn_frame = Frame(file_card, bg=ModernStyle.BG_CARD)
        pgn_frame.pack(fill=X, pady=5)
        
        Label(
            pgn_frame,
            text="PGN File:",
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD
        ).pack(side=LEFT)
        
        Entry(
            pgn_frame,
            textvariable=self.pgn_path,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            insertbackground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            width=50
        ).pack(side=LEFT, fill=X, expand=True, padx=10)
        
        self._create_button(pgn_frame, "Browse...", self._browse_pgn).pack(side=LEFT)
        
        # Stockfish Path
        sf_frame = Frame(file_card, bg=ModernStyle.BG_CARD)
        sf_frame.pack(fill=X, pady=5)
        
        Label(
            sf_frame,
            text="Stockfish:",
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD
        ).pack(side=LEFT)
        
        Entry(
            sf_frame,
            textvariable=self.stockfish_path,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            insertbackground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            width=50
        ).pack(side=LEFT, fill=X, expand=True, padx=10)
        
        self._create_button(sf_frame, "Browse...", self._browse_stockfish).pack(side=LEFT)
        
        # Player Filter Card
        filter_card = self._create_card(parent, "🎯 Player Filter (Optional)")
        
        self._create_labeled_entry(filter_card, "Player Name:", self.player_filter)
        
        Label(
            filter_card,
            text="Only analyze brilliant moves for this player (case-insensitive)",
            font=ModernStyle.FONT_SMALL,
            fg=ModernStyle.TEXT_SECONDARY,
            bg=ModernStyle.BG_CARD
        ).pack(anchor=W)
        
        # Quick Actions Card
        actions_card = self._create_card(parent, "🚀 Quick Actions")
        
        btn_frame = Frame(actions_card, bg=ModernStyle.BG_CARD)
        btn_frame.pack(fill=X, pady=10)
        
        self.analyze_btn = self._create_button(
            btn_frame, "▶️ Start Analysis", self._start_analysis, "gold"
        )
        self.analyze_btn.pack(side=LEFT, padx=5)
        
        self.stop_btn = self._create_button(
            btn_frame, "⏹️ Stop", self._stop_analysis, "danger"
        )
        self.stop_btn.pack(side=LEFT, padx=5)
        self.stop_btn.configure(state="disabled")
        
        self._create_button(
            btn_frame, "🧹 Clear Cache", self._clear_cache
        ).pack(side=LEFT, padx=5)
        
        self._create_button(
            btn_frame, "📊 Generate HTML Report", self._generate_html_only, "success"
        ).pack(side=LEFT, padx=5)
        
        # Progress Card
        progress_card = self._create_card(parent, "📈 Progress")
        
        self.status_label = Label(
            progress_card,
            text="Ready to analyze",
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.SUCCESS,
            bg=ModernStyle.BG_CARD
        )
        self.status_label.pack(anchor=W)
        
        self.progress_var = StringVar(value="0 games analyzed")
        Label(
            progress_card,
            textvariable=self.progress_var,
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_SECONDARY,
            bg=ModernStyle.BG_CARD
        ).pack(anchor=W)
        
        # Progress bar
        style = ttk.Style()
        style.configure("gold.Horizontal.TProgressbar", 
                       background=ModernStyle.GOLD,
                       troughcolor=ModernStyle.BG_HOVER)
        
        self.progress_bar = ttk.Progressbar(
            progress_card, 
            style="gold.Horizontal.TProgressbar",
            mode='determinate',
            length=400
        )
        self.progress_bar.pack(fill=X, pady=10)
        
    def _create_settings_tab(self, parent):
        """Create the settings tab."""
        # Engine Settings
        engine_card = self._create_card(parent, "🔧 Engine Settings")
        
        self._create_labeled_spinbox(engine_card, "Analysis Depth:", self.depth, 1, 30)
        self._create_labeled_spinbox(engine_card, "CPU Threads:", self.threads, 1, 32)
        self._create_labeled_spinbox(engine_card, "Hash Size (MB):", self.hash_size, 16, 8192)
        
        # Brilliant Move Criteria
        criteria_card = self._create_card(parent, "✨ Brilliant Move Criteria")
        
        self._create_labeled_spinbox(
            criteria_card, "Sacrifice Threshold (pawns):", 
            self.sacrifice_threshold, 1, 10
        )
        self._create_labeled_spinbox(
            criteria_card, "Max Winning Before:", 
            self.max_winning_before, 0.0, 20.0, 0.5
        )
        self._create_labeled_spinbox(
            criteria_card, "Min Eval After:", 
            self.min_eval_after, -10.0, 10.0, 0.5
        )
        self._create_labeled_spinbox(
            criteria_card, "Max Drop from Best:", 
            self.max_drop, 0.0, 5.0, 0.1
        )
        
        # Filter Settings
        filter_card = self._create_card(parent, "🔍 Output Filters")
        
        self._create_labeled_spinbox(
            filter_card, "Min Brilliant Count:", 
            self.min_brilliant_count, 0, 50
        )
        self._create_labeled_spinbox(
            filter_card, "Show Top N Games:", 
            self.top_games, 1, 10000
        )
        
        # Cache Settings
        cache_card = self._create_card(parent, "💾 Cache Settings")
        
        cache_frame = Frame(cache_card, bg=ModernStyle.BG_CARD)
        cache_frame.pack(fill=X, pady=5)
        
        Label(
            cache_frame,
            text="Cache File:",
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD
        ).pack(side=LEFT)
        
        Entry(
            cache_frame,
            textvariable=self.cache_file,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            insertbackground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            width=40
        ).pack(side=LEFT, fill=X, expand=True, padx=10)
        
    def _create_output_tab(self, parent):
        """Create the output configuration tab."""
        # CSV Output
        csv_card = self._create_card(parent, "📄 CSV Output")
        
        csv_frame = Frame(csv_card, bg=ModernStyle.BG_CARD)
        csv_frame.pack(fill=X, pady=5)
        
        Label(
            csv_frame,
            text="CSV File:",
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD
        ).pack(side=LEFT)
        
        Entry(
            csv_frame,
            textvariable=self.csv_output,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            insertbackground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            width=40
        ).pack(side=LEFT, fill=X, expand=True, padx=10)
        
        self._create_button(csv_frame, "Browse...", self._browse_csv).pack(side=LEFT)
        
        # HTML Output
        html_card = self._create_card(parent, "🌐 HTML Report")
        
        html_frame = Frame(html_card, bg=ModernStyle.BG_CARD)
        html_frame.pack(fill=X, pady=5)
        
        Label(
            html_frame,
            text="HTML File:",
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD
        ).pack(side=LEFT)
        
        Entry(
            html_frame,
            textvariable=self.html_output,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            insertbackground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            width=40
        ).pack(side=LEFT, fill=X, expand=True, padx=10)
        
        self._create_button(html_frame, "Browse...", self._browse_html).pack(side=LEFT)
        
        # Open in browser checkbox
        cb_frame = Frame(html_card, bg=ModernStyle.BG_CARD)
        cb_frame.pack(fill=X, pady=5)
        
        Checkbutton(
            cb_frame,
            text="Open HTML report in browser after generation",
            variable=self.open_html,
            font=ModernStyle.FONT_BODY,
            fg=ModernStyle.TEXT_PRIMARY,
            bg=ModernStyle.BG_CARD,
            selectcolor=ModernStyle.BG_HOVER,
            activebackground=ModernStyle.BG_CARD,
            activeforeground=ModernStyle.TEXT_PRIMARY
        ).pack(anchor=W)
        
        # Log Output
        log_card = self._create_card(parent, "📝 Analysis Log")
        
        log_frame = Frame(log_card, bg=ModernStyle.BG_CARD)
        log_frame.pack(fill=BOTH, expand=True)
        
        scrollbar = Scrollbar(log_frame)
        scrollbar.pack(side=RIGHT, fill=Y)
        
        self.log_text = Text(
            log_frame,
            font=ModernStyle.FONT_MONO,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            insertbackground=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            height=15,
            wrap=WORD,
            yscrollcommand=scrollbar.set
        )
        self.log_text.pack(fill=BOTH, expand=True)
        scrollbar.config(command=self.log_text.yview)
        
        # Clear log button
        self._create_button(log_card, "Clear Log", self._clear_log).pack(anchor=E, pady=(10, 0))
        
    def _create_help_tab(self, parent):
        """Create the help tab."""
        help_card = self._create_card(parent, "📖 How to Use")
        
        help_text = """
🎯 QUICK START:
1. Select your PGN file (exported from Chess.com or Lichess)
2. Ensure Stockfish is installed and path is correct
3. (Optional) Enter player name to filter analysis
4. Click "Start Analysis"
5. View results in HTML report or CSV

⚙️ SETTINGS EXPLAINED:

Analysis Depth (default: 14)
  Higher = more accurate but slower

Sacrifice Threshold (default: 3 pawns)
  Minimum material sacrifice to consider as potential brilliant

Max Winning Before (default: 6.0)
  Ignore moves when already winning by this much

Min Eval After (default: -1.5)
  Position must not be worse than this after the move

Max Drop from Best (default: 0.5)
  Move must be within this of the engine's top choice

🔑 KEYBOARD SHORTCUTS (in HTML Report):
  ← / → : Navigate moves
  Home / End : Go to start/end
  B : Next brilliant move
  V : Previous brilliant move

💡 TIPS:
• First run may be slow; results are cached for future runs
• Clear cache if you change analysis settings
• Use player filter to focus on your own games
• HTML report includes interactive chessboard

📚 ABOUT:
This tool uses Stockfish to identify moves that involve 
significant material sacrifice but maintain a strong position.
These "brilliant" candidates often represent creative, 
sacrificial play that engines approve of.
        """
        
        text_widget = Text(
            help_card,
            font=ModernStyle.FONT_BODY,
            bg=ModernStyle.BG_HOVER,
            fg=ModernStyle.TEXT_PRIMARY,
            relief="flat",
            height=25,
            wrap=WORD,
            padx=10,
            pady=10
        )
        text_widget.pack(fill=BOTH, expand=True)
        text_widget.insert("1.0", help_text)
        text_widget.configure(state="disabled")
        
    # ========== Action Methods ==========
    
    def _browse_pgn(self):
        """Open file dialog for PGN file."""
        path = filedialog.askopenfilename(
            title="Select PGN File",
            filetypes=[("PGN Files", "*.pgn"), ("All Files", "*.*")]
        )
        if path:
            self.pgn_path.set(path)
            # Auto-set output paths
            base = os.path.splitext(path)[0]
            if not self.html_output.get():
                self.html_output.set(f"{base}_brilliant.html")
            if not self.csv_output.get():
                self.csv_output.set(f"{base}_brilliant.csv")
    
    def _browse_stockfish(self):
        """Open file dialog for Stockfish binary."""
        path = filedialog.askopenfilename(
            title="Select Stockfish Executable",
            filetypes=[("Executable", "*"), ("All Files", "*.*")]
        )
        if path:
            self.stockfish_path.set(path)
    
    def _browse_csv(self):
        """Open save dialog for CSV output."""
        path = filedialog.asksaveasfilename(
            title="Save CSV As",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")]
        )
        if path:
            self.csv_output.set(path)
    
    def _browse_html(self):
        """Open save dialog for HTML output."""
        path = filedialog.asksaveasfilename(
            title="Save HTML As",
            defaultextension=".html",
            filetypes=[("HTML Files", "*.html"), ("All Files", "*.*")]
        )
        if path:
            self.html_output.set(path)
    
    def _log(self, message: str):
        """Add message to log."""
        self.log_text.configure(state="normal")
        self.log_text.insert(END, message + "\n")
        self.log_text.see(END)
        self.log_text.configure(state="disabled")
    
    def _clear_log(self):
        """Clear the log."""
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", END)
        self.log_text.configure(state="disabled")
    
    def _clear_cache(self):
        """Clear the analysis cache."""
        cache_path = self.cache_file.get()
        if cache_path and os.path.exists(cache_path):
            try:
                os.remove(cache_path)
                messagebox.showinfo("Cache Cleared", f"Deleted {cache_path}")
                self._log(f"Cache cleared: {cache_path}")
            except Exception as e:
                messagebox.showerror("Error", f"Could not delete cache: {e}")
        else:
            messagebox.showinfo("No Cache", "No cache file found to delete.")
    
    def _update_status(self, message: str, color: str = None):
        """Update status label."""
        self.status_label.configure(text=message)
        if color:
            self.status_label.configure(fg=color)
    
    def _start_analysis(self):
        """Start the analysis in a background thread."""
        if not IMPORTS_OK:
            messagebox.showerror(
                "Import Error",
                f"Required modules not available:\n{IMPORT_ERROR}\n\n"
                "Please install: pip install chess"
            )
            return
        
        pgn_path = self.pgn_path.get()
        if not pgn_path:
            messagebox.showerror("Error", "Please select a PGN file.")
            return
        
        if not os.path.exists(pgn_path):
            messagebox.showerror("Error", f"PGN file not found: {pgn_path}")
            return
        
        self.is_analyzing = True
        self.analyze_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._update_status("Starting analysis...", ModernStyle.GOLD)
        self._log("=" * 50)
        self._log(f"Starting analysis of: {pgn_path}")
        
        # Start analysis in background thread
        self.analysis_thread = threading.Thread(target=self._run_analysis, daemon=True)
        self.analysis_thread.start()
    
    def _stop_analysis(self):
        """Stop the analysis."""
        self.is_analyzing = False
        self._update_status("Stopping...", ModernStyle.ERROR)
        self._log("Analysis stopped by user.")
        
        if self.engine:
            try:
                self.engine.quit()
            except:
                pass
            self.engine = None
        
        self.analyze_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._update_status("Stopped", ModernStyle.ERROR)
    
    def _run_analysis(self):
        """Run the analysis (called in background thread)."""
        try:
            # Load cache
            cache_path = self.cache_file.get()
            cache = {}
            if cache_path and os.path.exists(cache_path):
                with open(cache_path, "r", encoding="utf-8") as f:
                    cache = json.load(f)
                self._log(f"Loaded cache with {len(cache)} entries")
            
            # Start engine
            sf_path = self.stockfish_path.get()
            self._log(f"Starting Stockfish: {sf_path}")
            
            try:
                self.engine = chess.engine.SimpleEngine.popen_uci(sf_path)
                self.engine.configure({
                    "Threads": self.threads.get(),
                    "Hash": self.hash_size.get()
                })
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror(
                    "Engine Error",
                    f"Could not start Stockfish:\n{e}\n\n"
                    "Make sure Stockfish is installed and the path is correct."
                ))
                self._finish_analysis()
                return
            
            # Process games
            pgn_path = self.pgn_path.get()
            rows: List[GameRow] = []
            game_count = 0
            
            depth = self.depth.get()
            sacrifice = self.sacrifice_threshold.get()
            max_win = self.max_winning_before.get()
            min_eval = self.min_eval_after.get()
            max_drop_val = self.max_drop.get()
            player = self.player_filter.get().lower().strip() or None
            
            self._log(f"Settings: depth={depth}, sacrifice={sacrifice}, max_win={max_win}, min_eval={min_eval}, max_drop={max_drop_val}")
            if player:
                self._log(f"Filtering for player: {player}")
            
            with open(pgn_path, "r", encoding="utf-8", errors="replace") as f:
                while self.is_analyzing:
                    game = chess.pgn.read_game(f)
                    if game is None:
                        break
                    
                    game_count += 1
                    h = game.headers
                    key = game_key(h)
                    site = h.get("Link", h.get("Site", ""))
                    game_id = extract_game_id(site)
                    
                    # Get PGN text
                    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
                    pgn_text = game.accept(exporter)
                    
                    white = h.get("White", "")
                    black = h.get("Black", "")
                    
                    # Update progress
                    self.root.after(0, lambda c=game_count, w=white, b=black: (
                        self.progress_var.set(f"{c} games analyzed"),
                        self._update_status(f"Analyzing: {w} vs {b}", ModernStyle.GOLD)
                    ))
                    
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
                                game_id=game_id,
                            ))
                            if br_moves:
                                self._log(f"[Cache] {white} vs {black}: {len(br_moves)} brilliant")
                            continue
                    
                    # Analyze game
                    white_l = white.lower()
                    black_l = black.lower()
                    
                    relevant_color = None
                    if player:
                        if player == white_l or player in white_l:
                            relevant_color = chess.WHITE
                        elif player == black_l or player in black_l:
                            relevant_color = chess.BLACK
                    
                    board = game.board()
                    br_moves = []
                    ply = 0
                    
                    for move in game.mainline_moves():
                        if not self.is_analyzing:
                            break
                        
                        mover = board.turn
                        before = board.copy(stack=False)
                        fen_before = before.fen()
                        board.push(move)
                        fen_after = board.fen()
                        ply += 1
                        
                        if relevant_color is not None and mover != relevant_color:
                            continue
                        
                        if not sacrifice_if_taken(self.engine, before, board, mover, depth, sacrifice):
                            continue
                        
                        best_before, _ = analyse_position(self.engine, before, depth, 1)
                        
                        if best_before >= max_win:
                            continue
                        
                        info_after = self.engine.analyse(board, chess.engine.Limit(depth=depth))
                        move_score = score_to_pawns(info_after["score"], mover)
                        
                        near_best = (best_before - move_score) <= max_drop_val
                        not_bad_after = move_score >= min_eval
                        
                        if near_best and not_bad_after:
                            br_moves.append(BrilliantMove(
                                san=uci_to_san_with_move_no(before, move),
                                ply=ply,
                                fen_before=fen_before,
                                fen_after=fen_after,
                                uci=move.uci(),
                            ))
                    
                    if not self.is_analyzing:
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
                        game_id=game_id,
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
                        self._log(f"✨ {white} vs {black}: {move_strs}")
            
            # Save cache
            if cache_path:
                with open(cache_path, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False, indent=2)
                self._log(f"Cache saved: {len(cache)} entries")
            
            # Filter and sort
            min_count = self.min_brilliant_count.get()
            top_n = self.top_games.get()
            
            filtered = [r for r in rows if r.brilliant_count >= min_count]
            filtered.sort(key=lambda r: (r.brilliant_count, r.ply_count), reverse=True)
            filtered = filtered[:top_n]
            
            self._log(f"\nGames analyzed: {len(rows)}")
            self._log(f"Games with >= {min_count} brilliant: {len(filtered)}")
            
            if len(rows) == 0:
                self._log("⚠️ No games were processed! Check if the PGN file is valid.")
            elif len(filtered) == 0:
                self._log("⚠️ No games match the filter criteria. Try lowering 'Min Brilliant Count' to 0.")
            
            # Generate outputs
            csv_path = self.csv_output.get()
            if csv_path:
                import csv
                with open(csv_path, "w", newline="", encoding="utf-8") as cf:
                    w = csv.writer(cf)
                    w.writerow(["brilliant_count", "date", "white", "black", "result", 
                               "time_control", "end_time", "ply_count", "brilliant_moves", "chesscom_link"])
                    for r in filtered:
                        move_strs = " | ".join([m.san for m in r.brilliant_moves])
                        chesscom = f"https://www.chess.com/analysis/game/live/{r.game_id}" if r.game_id else ""
                        w.writerow([r.brilliant_count, r.date, r.white, r.black, r.result,
                                   r.time_control, r.end_time, r.ply_count, move_strs, chesscom])
                self._log(f"CSV saved: {csv_path}")
            
            html_path = self.html_output.get()
            if html_path:
                generate_html_report(filtered, html_path, self.player_filter.get())
                self._log(f"HTML report saved: {html_path}")
                
                if self.open_html.get():
                    webbrowser.open(f"file://{os.path.abspath(html_path)}")
            
            total_brilliant = sum(r.brilliant_count for r in filtered)
            self.root.after(0, lambda: self._update_status(
                f"✅ Complete! Found {total_brilliant} brilliant moves in {len(filtered)} games",
                ModernStyle.SUCCESS
            ))
            
        except Exception as e:
            self._log(f"Error: {e}")
            self.root.after(0, lambda: messagebox.showerror("Analysis Error", str(e)))
        finally:
            self._finish_analysis()
    
    def _finish_analysis(self):
        """Clean up after analysis."""
        if self.engine:
            try:
                self.engine.quit()
            except:
                pass
            self.engine = None
        
        self.is_analyzing = False
        self.root.after(0, lambda: (
            self.analyze_btn.configure(state="normal"),
            self.stop_btn.configure(state="disabled")
        ))
    
    def _generate_html_only(self):
        """Generate HTML report from cached data."""
        if not IMPORTS_OK:
            messagebox.showerror("Import Error", f"Required modules not available:\n{IMPORT_ERROR}")
            return
        
        cache_path = self.cache_file.get()
        if not cache_path or not os.path.exists(cache_path):
            messagebox.showerror("Error", "No cache file found. Please run analysis first.")
            return
        
        html_path = self.html_output.get()
        if not html_path:
            html_path = filedialog.asksaveasfilename(
                title="Save HTML Report As",
                defaultextension=".html",
                filetypes=[("HTML Files", "*.html")]
            )
            if not html_path:
                return
            self.html_output.set(html_path)
        
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cache = json.load(f)
            
            # Reconstruct rows from cache
            rows = []
            for key, data in cache.items():
                parts = key.split("|")
                br_moves = [BrilliantMove(**m) for m in data.get("brilliant_moves_detailed", [])]
                
                rows.append(GameRow(
                    key=key,
                    date=parts[0] if len(parts) > 0 else "",
                    white=parts[1] if len(parts) > 1 else "",
                    black=parts[2] if len(parts) > 2 else "",
                    result=parts[4] if len(parts) > 4 else "",
                    time_control="",
                    end_time=parts[3] if len(parts) > 3 else "",
                    brilliant_count=data.get("brilliant_count", 0),
                    brilliant_moves=br_moves,
                    ply_count=data.get("ply_count", 0),
                    pgn_text="",
                    site="",
                    game_id="",
                ))
            
            min_count = self.min_brilliant_count.get()
            filtered = [r for r in rows if r.brilliant_count >= min_count]
            filtered.sort(key=lambda r: (r.brilliant_count, r.ply_count), reverse=True)
            filtered = filtered[:self.top_games.get()]
            
            generate_html_report(filtered, html_path, self.player_filter.get())
            
            self._log(f"HTML report generated: {html_path}")
            messagebox.showinfo("Success", f"HTML report saved to:\n{html_path}")
            
            if self.open_html.get():
                webbrowser.open(f"file://{os.path.abspath(html_path)}")
                
        except Exception as e:
            messagebox.showerror("Error", f"Could not generate report:\n{e}")


def main():
    root = Tk()
    
    # Set app icon (if available)
    try:
        # Try to set a chess-themed icon
        root.iconbitmap(default="")
    except:
        pass
    
    app = BrilliantAnalyzerGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
