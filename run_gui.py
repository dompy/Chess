#!/usr/bin/env python3
"""
Launcher script for the Brilliant Moves Analyzer GUI.
Double-click this file or run: python run_gui.py

Uses web-based GUI (Flask) which doesn't require tkinter.
"""

import sys
import subprocess

def check_and_install(package_name: str, import_name: str = None) -> bool:
    """Check if a package is installed, install if not."""
    import_name = import_name or package_name
    try:
        __import__(import_name)
        return True
    except ImportError:
        print(f"Installing {package_name}...")
        subprocess.run([sys.executable, "-m", "pip", "install", package_name], 
                      capture_output=True)
        try:
            __import__(import_name)
            return True
        except ImportError:
            return False

def main():
    print("\n♟️  Brilliant Moves Analyzer")
    print("=" * 40)
    
    # Check and install dependencies
    deps_ok = True
    
    if not check_and_install("chess"):
        print("❌ Failed to install 'chess' package")
        deps_ok = False
    
    if not check_and_install("flask"):
        print("❌ Failed to install 'flask' package")
        deps_ok = False
    
    if not deps_ok:
        print("\nPlease install dependencies manually:")
        print("  pip install chess flask")
        return
    
    print("✅ All dependencies ready")
    print("\nStarting web GUI...")
    
    # Import and run the web GUI
    from brilliant_web_gui import main as run_web_gui
    run_web_gui()

if __name__ == "__main__":
    main()
