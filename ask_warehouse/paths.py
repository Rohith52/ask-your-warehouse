from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "warehouse.duckdb"
SEMANTIC_FILE = ROOT / "semantic" / "metrics.yml"
MODELS_DIR = ROOT / "models"
EVAL_FILE = ROOT / "eval" / "questions.json"
