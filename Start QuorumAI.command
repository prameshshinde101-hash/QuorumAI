#!/bin/sh
set -eu
cd -- "$(dirname "$0")"
for interpreter in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if "$interpreter" -B -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    exec "$interpreter" -B launch.py "$@"
  fi
done
echo "QuorumAI needs Python 3.10 or later."
exit 1
