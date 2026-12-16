#!/bin/bash
LOG="$HOME/health.log"
if curl -fs -o /dev/null http://127.0.0.1:8000/; then
  APP="UP"
else
  APP="DOWN"
fi
DISK=$(df -h / | awk 'NR==2 {print $5}')
MEM=$(free -h | awk '/^Mem:/ {print $7}')
echo "$(date '+%F %T') app=$APP disk_used=$DISK mem_free=$MEM" >> "$LOG"
