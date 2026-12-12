"""sales-file-validator: validação de arquivos de vendas com regras em YAML."""

from .config import RuleSet, RulesError, load_rules, load_rules_dict
from .engine import Issue, ValidationResult, Validator, read_table, validate_file

__version__ = "0.1.0"

__all__ = [
    "Issue", "RuleSet", "RulesError", "ValidationResult", "Validator",
    "load_rules", "load_rules_dict", "read_table", "validate_file", "__version__",
]
