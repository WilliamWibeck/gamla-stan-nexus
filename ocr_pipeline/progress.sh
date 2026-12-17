# Step headers and progress helpers for the run_gpu_*.sh scripts (sourced, not run).
#   STEPS=7          total number of steps, set before the first `step`
#   step "text"      prints "== [3/7] text · 14:05 · elapsed 0:12:30", and how long the previous step took
#   finish "text"    prints the last step's time and the total
#   ... | thin 25    passes every 25th line, every error line and the last line (for chatty downloads)
#   wait_vllm PID LOG   waits for vLLM on port 8000, printing what it is doing every 30 s

PIPE_T0=$(date +%s)
STEP_T0=$PIPE_T0
STEP_N=0
STEPS=${STEPS:-0}

hms() { local s=$1; printf '%d:%02d:%02d' $((s / 3600)) $((s % 3600 / 60)) $((s % 60)); }

step_done() {
  [ "$STEP_N" -gt 0 ] && echo "   step $STEP_N done in $(hms $(($(date +%s) - STEP_T0)))"
  return 0
}

step() {
  step_done
  STEP_N=$((STEP_N + 1))
  STEP_T0=$(date +%s)
  echo
  echo "== [$STEP_N/$STEPS] $* · $(date +%H:%M) · elapsed $(hms $((STEP_T0 - PIPE_T0)))"
}

finish() {
  step_done
  echo
  echo "== $* · total $(hms $(($(date +%s) - PIPE_T0)))"
}

thin() {
  awk -v n="$1" '{ last = $0; shown = 0 }
    /[Ee]rror|Failed|Traceback|Found [0-9]+ total/ || NR % n == 1 { print; fflush(); shown = 1 }
    END { if (NR && !shown) print last }'
}

wait_vllm() {
  local pid=$1 log=$2 t=0
  until curl -sf localhost:8000/v1/models >/dev/null; do
    kill -0 "$pid" 2>/dev/null || { echo "vLLM exited:"; tail -40 "$log"; return 1; }
    sleep 5
    t=$((t + 5))
    if [ $((t % 30)) -eq 0 ]; then
      echo "   waiting for vLLM ($(hms $t)): $(tail -c 2000 "$log" | tr '\r' '\n' | grep -v '^\s*$' | tail -1 | cut -c1-120)"
    fi
  done
  echo "   vLLM ready after $(hms $t)"
}
