#!/usr/bin/env bash
# Run the healthcare data pipeline with one command.
#
#   ./run_pipeline.sh              run the pipeline
#   ./run_pipeline.sh --generate   regenerate the fake source data first
#   ./run_pipeline.sh --test       run the tests first (the pipeline only runs if they pass)
#
# Stop at the first error (-e), treat unset variables as errors (-u),
# and count a failure anywhere in a pipe as a failure (-o pipefail).
set -euo pipefail

# Always work from the project folder, wherever the script is called from
cd "$(dirname "$0")"

# ---- 1. read the options -------------------------------------------------
GENERATE=false
RUN_TESTS=false
for arg in "$@"; do
  case "$arg" in
    --generate) GENERATE=true ;;
    --test)     RUN_TESTS=true ;;
    *) echo "Unknown option: $arg  (use --generate and/or --test)" >&2; exit 1 ;;
  esac
done

# ---- 2. check requirements before doing any work (fail fast) --------------
if [ ! -f .env ]; then
  echo "ERROR: .env not found. Copy .env.example to .env and set PII_SALT." >&2
  exit 1
fi

if ! (echo > /dev/tcp/localhost/27017) 2>/dev/null; then
  echo "ERROR: MongoDB is not running on localhost:27017. Start mongod first." >&2
  exit 1
fi

# ---- 3. activate the virtual environment (Windows or Linux layout) --------
if [ -f .venv/Scripts/activate ]; then
  source .venv/Scripts/activate
else
  source .venv/bin/activate
fi

# ---- 4. optional steps ----------------------------------------------------
if [ "$GENERATE" = true ]; then
  echo "Generating fake source data..."
  python src/generate_data.py
fi

if [ "$RUN_TESTS" = true ]; then
  echo "Running tests..."
  pytest -q
fi

# ---- 5. run the pipeline ---------------------------------------------------
python src/run_pipeline.py
echo "Log file: $(ls -t logs/*.log | head -1)"
