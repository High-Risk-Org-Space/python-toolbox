#!/bin/bash
set -e

# Change to script directory
cd "$(dirname "$0")"

echo "========================================================"
echo "       Python Toolbox - GUI Launcher"
echo "========================================================"
echo ""

# --- Update the current branch ---
# bash reads this file while running it, and the pull may change it. Keeping the
# pull and restart in one block means the block is read before the pull happens.
if [ "$1" != "--no-update" ]; then
    if command -v git &> /dev/null; then
        echo "[UPDATE] Pulling the latest changes for the current branch..."
        GIT_TERMINAL_PROMPT=0 git pull --ff-only || echo "[WARNING] Update failed. Launching the local version."
    else
        echo "[WARNING] Git not found. Skipping update."
    fi
    exec bash "./$(basename "$0")" --no-update
fi

# --- 0. Prefer uv if available ---
if command -v uv &> /dev/null; then
    echo "[INFO] Detected uv. Launching with uv run main.py..."
    exec uv run main.py
fi

# --- 1. Detect Python Executable ---
# Prefer Homebrew Python (compatible with newer macOS versions)
PYTHON_CMD=""

# Try Homebrew Python versions first
if command -v python3.12 &> /dev/null; then
    PYTHON_CMD="python3.12"
elif command -v python3.11 &> /dev/null; then
    PYTHON_CMD="python3.11"
elif command -v python3.10 &> /dev/null; then
    PYTHON_CMD="python3.10"
# Fall back to generic python3/python (may be older system Python)
elif command -v python3 &> /dev/null; then
    PYTHON_CMD="python3"
elif command -v python &> /dev/null; then
    PYTHON_CMD="python"
fi

if [ -z "$PYTHON_CMD" ]; then
    echo "[ERROR] Python not found. Please install Python."
    exit 1
fi

echo "[INFO] Using Python: $PYTHON_CMD"

# --- 2. Check/Create Virtual Environment ---
if [ ! -d "venv" ]; then
    echo "[SETUP] Creating virtual environment..."
    "$PYTHON_CMD" -m venv venv
    if [ $? -ne 0 ]; then
        echo "[ERROR] Failed to create virtual environment."
        exit 1
    fi
else
    echo "[INFO] Using existing virtual environment."
fi

# --- 3. Activate Virtual Environment ---
echo "[SETUP] Activating virtual environment..."
if [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
else
    echo "[ERROR] Virtual environment seems broken (activate script not found)."
    echo "[INFO] Deleting venv and trying again..."
    rm -rf venv
    "$PYTHON_CMD" -m venv venv
    if [ -f "venv/bin/activate" ]; then
        source venv/bin/activate
    else
        echo "[FATAL] Failed to recreate virtual environment."
        exit 1
    fi
fi

# --- 4. Install Dependencies ---
echo "[SETUP] Installing dependencies from requirements.txt..."
pip install -q -r requirements.txt
if [ $? -ne 0 ]; then
    echo "[WARNING] Failed to install some dependencies. Application may not work correctly."
fi

# --- 5. Launch Application ---
echo "[LAUNCH] Starting Python Toolbox GUI..."
python main.py

if [ $? -ne 0 ]; then
    echo "[ERROR] Application crashed."
    read -p "Press Enter to continue..."
fi
