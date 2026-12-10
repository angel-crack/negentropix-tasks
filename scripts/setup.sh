#!/bin/sh
# Checks that Python 3.8+ is available for nx.py and installs it when it isn't (macOS / Linux).
# Usage: sh scripts/setup.sh            check, install if missing
#        sh scripts/setup.sh --check    only check (exit 1 when missing)
# Prints at the end the command to run nx with.

set -u
MIN_MINOR=8

ok_python() {
  # $1 = interpreter; true when it runs and is >= 3.8
  command -v "$1" >/dev/null 2>&1 || return 1
  "$1" -c "import sys; sys.exit(0 if sys.version_info >= (3, $MIN_MINOR) else 1)" >/dev/null 2>&1
}

find_python() {
  for p in python3 python; do
    if ok_python "$p"; then echo "$p"; return 0; fi
  done
  return 1
}

if PY=$(find_python); then
  echo "Python OK: $($PY --version 2>&1) ($PY)"
  echo "Run nx with: $PY $(dirname "$0")/nx.py"
  exit 0
fi

echo "Python 3.$MIN_MINOR+ was not found."
[ "${1:-}" = "--check" ] && exit 1

SUDO=""
[ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"

case "$(uname -s)" in
  Darwin)
    if command -v brew >/dev/null 2>&1; then
      echo "Installing with Homebrew: brew install python"
      brew install python
    else
      echo "Installing Apple's Command Line Tools (they include python3)."
      echo "A window will open: click Install, wait for it to finish, then run this script again."
      xcode-select --install 2>/dev/null || true
      exit 2
    fi
    ;;
  Linux)
    if command -v apt-get >/dev/null 2>&1; then
      $SUDO apt-get update && $SUDO apt-get install -y python3
    elif command -v dnf >/dev/null 2>&1; then
      $SUDO dnf install -y python3
    elif command -v yum >/dev/null 2>&1; then
      $SUDO yum install -y python3
    elif command -v pacman >/dev/null 2>&1; then
      $SUDO pacman -Sy --noconfirm python
    elif command -v zypper >/dev/null 2>&1; then
      $SUDO zypper install -y python3
    elif command -v apk >/dev/null 2>&1; then
      $SUDO apk add python3
    else
      echo "No known package manager. Install Python 3 from https://www.python.org/downloads/ and run this again."
      exit 1
    fi
    ;;
  *)
    echo "Unknown system. On Windows use: powershell -ExecutionPolicy Bypass -File scripts/setup.ps1"
    exit 1
    ;;
esac

if PY=$(find_python); then
  echo "Python installed: $($PY --version 2>&1)"
  echo "Run nx with: $PY $(dirname "$0")/nx.py"
  exit 0
fi
echo "The install didn't leave a usable python3 on the PATH. Open a new terminal and run this again."
exit 1
