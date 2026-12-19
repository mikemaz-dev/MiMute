#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ ! -f native/libadfu_iokit.dylib ]; then
  make
fi
exec .venv/bin/python mimute.py
