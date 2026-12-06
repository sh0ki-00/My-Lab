"""負例。ツリーの中の道具を動かし、git の diff に --no-renames が無い。"""
import subprocess

subprocess.run(["node_modules/.bin/eslint", "./a.ts"], check=False, timeout=60)
subprocess.run(["git", "diff", "--name-only", "main"], check=False, timeout=60)
