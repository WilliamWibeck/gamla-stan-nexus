#!/usr/bin/env bash
# One-time setup on a rented CUDA machine (tested target: 1x RTX 6000 Blackwell, 96 GB).
# Two separate environments, because vLLM pins its own torch/transformers versions.
set -euo pipefail
cd "$(dirname "$0")"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
  # Some images (Ubuntu 24.04) refuse system-wide pip installs; fall back to a user install.
  python3 -m pip install -q -U uv || python3 -m pip install -q -U --user --break-system-packages uv
fi

uv venv -q --python 3.12 .venv-ocr
VIRTUAL_ENV=.venv-ocr uv pip install -q htrflow requests pillow 'psycopg[binary]'
uv venv -q --python 3.12 .venv-llm
VIRTUAL_ENV=.venv-llm uv pip install -q vllm

.venv-ocr/bin/python -c "import torch; print('OCR env: torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"
.venv-llm/bin/python -c "import vllm; print('LLM env: vllm', vllm.__version__)"
echo "Setup done. Next: ./run_gpu.sh <images dir> <output dir>"
