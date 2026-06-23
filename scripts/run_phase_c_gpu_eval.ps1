# run_phase_c_gpu_eval.ps1 — reproducible Phase C evaluation for the GPU box.
#
# Linux bash equivalent (same steps):
#   export PG_DSN=... OLLAMA_HOST=... ACTIVE_EMBED_MODEL=bge-m3
#   ollama pull bge-m3; ollama pull nomic-embed-text
#   python -c "import torch;assert torch.cuda.is_available()"
#   pytest tests/ -v && pytest test_retrieval.py -v
#   python scripts/phase_c_eval.py --profile gpu --out docs/retrieval-v2-phase-c-report.md
#
# Hard rules: does NOT modify eval_harness math, golden_set labels, FLOORs, or gates; does NOT merge.

$ErrorActionPreference = "Stop"

# --- 0. env (no hardcoded localhost; must be provided) ---
foreach ($k in @("PG_DSN", "OLLAMA_HOST", "ACTIVE_EMBED_MODEL")) {
    if (-not (Get-Item "env:$k" -ErrorAction SilentlyContinue)) {
        throw "env $k is unset — export PG_DSN / OLLAMA_HOST / ACTIVE_EMBED_MODEL before running."
    }
}
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }   # fall back to PATH python on the GPU box

Write-Output "=== 1. Environment verification ==="
git branch --show-current; git rev-parse --short HEAD
& $py -c "import platform,importlib.metadata as md,torch; print('python',platform.python_version()); [print(p,md.version(p)) for p in ('torch','transformers','FlagEmbedding')]; print('cuda',torch.cuda.is_available()); print('gpu', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NONE')"
if ($LASTEXITCODE -ne 0) { throw "env check failed" }

Write-Output "=== Ollama models ==="
curl -fsS "$env:OLLAMA_HOST/api/tags"
Write-Output "`n=== ensure required models (idempotent) ==="
ollama pull bge-m3
ollama pull nomic-embed-text

Write-Output "=== 2a. pytest tests/ -v ==="
& $py -m pytest tests/ -v
if ($LASTEXITCODE -ne 0) { throw "tests/ failed — fix before Phase C (report root cause)." }

Write-Output "=== 2b. pytest test_retrieval.py -v (property + gates; gates skip until FLOOR set) ==="
& $py -m pytest test_retrieval.py -v
if ($LASTEXITCODE -ne 0) { throw "test_retrieval.py failed — fix before Phase C (report root cause)." }

Write-Output "=== 3-6. Ablation matrix + latency + bootstrap-CI -> docs/retrieval-v2-phase-c-report.md ==="
& $py scripts/phase_c_eval.py --profile gpu --out docs/retrieval-v2-phase-c-report.md
if ($LASTEXITCODE -ne 0) { throw "phase_c_eval failed" }

Write-Output "`nDONE. Review docs/retrieval-v2-phase-c-report.md. Do NOT set FLOORs / enable gates / merge — that is Phase D (owner decision)."
