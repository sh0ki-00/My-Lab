"""正例。node_modules/.bin と .venv/bin の道具は動かさない、と説明の文で触れる。"""
import os
import shutil
import subprocess
import sys

SAFE = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(d))
EXE = shutil.which("ruff", path=SAFE) or sys.executable
FILES = ["a.py"]
subprocess.run(["git", "diff", "--no-renames", "--name-only"], check=False, timeout=60)
subprocess.run(["ps", "-o", "pid"], check=False, timeout=60)
subprocess.run([sys.executable, *sys.argv[1:]], check=False, timeout=60)
subprocess.run([EXE, *[f"./{f}" for f in FILES]], check=False, timeout=60)
