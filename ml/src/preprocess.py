from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
RAW_DATA_DIR = ROOT_DIR / "Data" / "raw"
PROCESSED_DATA_DIR = ROOT_DIR / "Data" / "processed"
MODELS_DIR = ROOT_DIR / "ml" / "models"


def main() -> None:
    pass


if __name__ == "__main__":
    main()
