from datetime import date
from pathlib import Path

import pytest

from sales_validator import load_rules

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "rules" / "vendas_exemplo.yaml"
END_DATE = date(2026, 11, 30)
TODAY = date(2026, 12, 1)


@pytest.fixture
def ruleset():
    return load_rules(RULES_PATH)
