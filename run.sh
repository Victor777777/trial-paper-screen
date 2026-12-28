#!/bin/bash
# The whole screen over the PDFs in inbox/. Resumable: rerun after adding PDFs.
# Usage: ./run.sh [targets/melanoma_wall_list.csv]
set -u
cd "$(dirname "$0")"
T="${1:-targets/melanoma_wall_list.csv}"
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
mkdir -p data logs
log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*"; }
log "ingest";           $PY -I screen/ingest.py --inbox inbox --data data --targets "$T" 2>&1 | tee logs/ingest.log | tail -3
log "text and stats";   $PY -I screen/pdf_text_checks.py --data data 2>&1 | tee logs/text.log | tail -1
log "registry";         $PY -I screen/registry_slice_api.py --data data --out data/registry_slice.json 2>&1 | tee logs/registry.log | tail -1
                        $PY -I screen/registry_vs_paper.py --data data --slice data/registry_slice.json 2>&1 | tee -a logs/registry.log | tail -1
log "panels";           $PY -I screen/panels.py --data data 2>&1 | tail -1
log "image pairs";      $PY -I screen/match.py --data data 2>&1 | tail -1
log "copy-move";        $PY -I screen/clone_scan.py --data data 2>&1 | tail -1
log "survival curves";  $PY -I screen/vector_km.py --data data 2>&1 | tee logs/km.log | tail -1
log "curve ink";        $PY -I screen/plot_ink.py --data data 2>&1 | tail -1
log "gels and blots";   $PY -I screen/blot_checks.py --data data 2>&1 | tail -1; $PY -I screen/blot_prompts.py --data data 2>&1 | tail -1
log "review queue";     $PY -I screen/review_queue.py --data data
log "report";           $PY -I screen/report.py --data data 2>&1 | tail -1
log "DONE. Next: read the review queue (data/review/queue.json), then: $PY -I screen/report.py --data data && $PY -I screen/bundle.py --data data --target $T"
