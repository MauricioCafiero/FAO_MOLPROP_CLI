#!/bin/bash
# HL-gap self-critique, Ollama proposers, THINKING OFF (5 reps, 5 turns / 4 tool-rounds).
#
# Re-runs both Ollama sets under one uniform non-thinking protocol. think=False comes
# from NO_THINK_MODELS = {'kimi-k2.6','deepseek-v4-pro'} in code_hl/molopt.py, which
# molopt.py resolves via `args.think = args.model not in NO_THINK_MODELS`.
#
# Why: kimi-k2.6 stalled repeatedly on real-sized agentic requests on 2026-09-03 --
# rep3 recovered after a ~6 min hang, rep4 burned ~18 min and tripped the stall bound.
# Same unpredictable multi-minute hang already seen on kimi's critique and single-shot
# paths, where think=False is the established fix. deepseek is included so both Ollama
# sets share one protocol, not because it misbehaved.
#
# NEW batch ids (_nothink suffix): the earlier think=True kimi replicates (reps 1-3
# complete) stay untouched under hl_kimi-k2.6_vs_kimi-k2.6_5x4, so the two protocols
# are separable at analysis time rather than interleaved in one rep dir.
#
# Launch detached (never in the foreground -- it will be reaped):
#   ~/miniforge3/bin/python -c "import subprocess; subprocess.Popen(['zsh','./results/batches/scripts/run_hl_ollama_nothink_5x4.sh'], stdout=open('results/batches/hl_batches/hl_ollama_nothink.log','ab'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, cwd='.')"
set -u
caffeinate -w $$ &
cd "/Users/cafierom/Library/CloudStorage/OneDrive-UniversityofReading/Research-Reading/Python/python_bootcamp/FragGrow/FAO_MOLPROP_CLI" || exit 1
source ~/.zshrc 2>/dev/null
source fao-env/bin/activate 2>/dev/null
PY="fao-env/bin/python"

run_set () {  # $1 set label, $2 batch id, remaining: model flags
  local set="$1"; local bid="$2"; shift 2
  echo "=== [$(date '+%F %T %Z')] $bid start ==="
  "$PY" code_hl/run_replicates.py --sets "$set" --replicates 5 \
      --max-turns 5 --max-tool-calls 4 --batch-id "$bid" "$@"
  echo "=== [$(date '+%F %T %Z')] $bid done ==="
}

run_set ollama_vs_ollama "hl_kimi-k2.6_vs_kimi-k2.6_5x4_nothink" \
    --ollama-model kimi-k2.6
run_set ollama_vs_ollama "hl_deepseek-v4-pro_vs_deepseek-v4-pro_5x4_nothink" \
    --ollama-model deepseek-v4-pro

echo "=== [$(date '+%F %T %Z')] HL OLLAMA NO-THINK 5x4 DONE ==="
