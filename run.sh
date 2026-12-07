#!/bin/sh
# 从源码运行
cd "$(dirname "$0")" && exec python3 main.py "$@"
