"""Provision all 10 NEW `hospital_*` tables in ART Datalake (`Shadow / MedicalArts / Production`).

Does NOT modify or delete any existing `clinic_*` tables.
Usage:
    ART_API_KEY=<your_api_key> python3 backend/scripts/provision_art_tables.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.art_client import art_client
from app.database import DOCTORS, TREATMENTS, generate_seed_slots


def main() -> None:
    if not art_client.is_configured():
        print("ERROR: Set ART_API_KEY in .env or environment first (create one in ART -> Platform Settings -> API Keys).")
        sys.exit(1)

    result = art_client.provision_hospital_tables_sync(DOCTORS, TREATMENTS, generate_seed_slots())
    print(result)


if __name__ == "__main__":
    main()
