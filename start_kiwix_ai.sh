#!/bin/bash
# KiwixAI Startup Script
# Place this file in your Home folder (~/)
# Make executable with: chmod +x ~/start_kiwix_ai.sh

killall kiwix-serve 2>/dev/null
lsof -ti:8080 | xargs kill -9 2>/dev/null
lsof -ti:9090 | xargs kill -9 2>/dev/null
lsof -ti:6333 | xargs kill -9 2>/dev/null
sleep 1

# Start Qdrant
/usr/local/bin/qdrant &>/tmp/qdrant.log &
sleep 2

# Start Kiwix-serve with English library
/usr/local/bin/kiwix-serve --library ~/kiwix_english.xml --port 8080 &>/tmp/kiwix.log &
sleep 2

# Start KiwixAI app
/opt/homebrew/bin/python3 ~/Downloads/kiwix_ai.py
