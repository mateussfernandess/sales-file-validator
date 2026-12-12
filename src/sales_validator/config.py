"""Carregamento e validação do arquivo de regras (YAML)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SEVERITIES = ("error", "warning")
COLUMN_TYPES = ("string", "integer", "number", "date", "boolean")
RULE_TYPES = ("unique", "duplicate_rows", "formula", "compare", "required_if")
COMPARE_OPS = ("<", "<=", ">", ">=", "==", "!=")

COLUMN_KEYS = {
    "type", "required", "format", "allowed", "min", "max", "regex",
    "min_length", "max_length", "not_future", "unique", "severity",
    "severities", "description",
}


class RulesError(ValueError):
    """Arquivo de regras inválido."""


@dataclass
class ReadOptions:
    sep: str = ","
    encoding: str = "utf-8"
    decimal: str = "."
    sheet: str | int = 0


@dataclass
class ColumnSpec:
    name: str
    type: str = "string"
    required: bool = False
    format: str = "%Y-%m-%d"
    allowed: list[Any] | None = None
    min: float | None = None
    max: float | None = None
    regex: str | None = None
    min_length: int | None = None
    max_length: int | None = None
    not_future: bool = False
    unique: bool = False
    severity: str = "error"
    severities: dict[str, str] = field(default_factory=dict)
    description: str = ""

    def severity_for(self, check: str) -> str:
        return self.severities.get(check, self.severity)


@dataclass
class DatasetRule:
    id: str
    type: str
    severity: str = "error"
    message: str | None = None
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class RuleSet:
    name: str
    columns: dict[str, ColumnSpec]
    rules: list[DatasetRule]
    read: ReadOptions = field(default_factory=ReadOptions)
    allow_extra_columns: bool = True


def _check_severity(value: str, where: str) -> str:
    if value not in SEVERITIES:
        raise RulesError(f"{where}: severidade '{value}' inválida (use {SEVERITIES})")
    return value


def _parse_column(name: str, raw: dict[str, Any] | None) -> ColumnSpec:
    raw = raw or {}
    if not isinstance(raw, dict):
        raise RulesError(f"coluna '{name}': definição deve ser um mapeamento")
    unknown = set(raw) - COLUMN_KEYS
    if unknown:
        raise RulesError(f"coluna '{name}': chaves desconhecidas {sorted(unknown)}")
    spec = ColumnSpec(name=name, **raw)
    if spec.type not in COLUMN_TYPES:
        raise RulesError(f"coluna '{name}': tipo '{spec.type}' inválido (use {COLUMN_TYPES})")
    _check_severity(spec.severity, f"coluna '{name}'")
    for check, sev in spec.severities.items():
        _check_severity(sev, f"coluna '{name}' ({check})")
    if spec.regex is not None:
        import re

        try:
            re.compile(spec.regex)
        except re.error as exc:
            raise RulesError(f"coluna '{name}': regex inválida: {exc}") from exc
    return spec


def _require(params: dict[str, Any], keys: list[str], rule_id: str) -> None:
    missing = [k for k in keys if k not in params]
    if missing:
        raise RulesError(f"regra '{rule_id}': parâmetros obrigatórios ausentes {missing}")


def _parse_rule(raw: dict[str, Any], columns: dict[str, ColumnSpec]) -> DatasetRule:
    if not isinstance(raw, dict) or "id" not in raw or "type" not in raw:
        raise RulesError("cada regra precisa de 'id' e 'type'")
    raw = dict(raw)
    rule_id = str(raw.pop("id"))
    rtype = raw.pop("type")
    if rtype not in RULE_TYPES:
        raise RulesError(f"regra '{rule_id}': tipo '{rtype}' inválido (use {RULE_TYPES})")
    severity = _check_severity(raw.pop("severity", "error"), f"regra '{rule_id}'")
    message = raw.pop("message", None)
    params = raw

    if rtype == "unique":
        _require(params, ["columns"], rule_id)
    elif rtype == "formula":
        _require(params, ["target", "expression"], rule_id)
        params.setdefault("tolerance", 0.0)
    elif rtype == "compare":
        _require(params, ["left", "op"], rule_id)
        if params["op"] not in COMPARE_OPS:
            raise RulesError(f"regra '{rule_id}': operador '{params['op']}' inválido")
        if "right" not in params and "value" not in params:
            raise RulesError(f"regra '{rule_id}': informe 'right' (coluna) ou 'value'")
    elif rtype == "required_if":
        _require(params, ["when", "then"], rule_id)
        when = params["when"]
        if not isinstance(when, dict) or "column" not in when or "in" not in when:
            raise RulesError(f"regra '{rule_id}': 'when' precisa de 'column' e 'in'")

    for col in _referenced_columns(rtype, params):
        if col not in columns:
            raise RulesError(f"regra '{rule_id}': coluna '{col}' não declarada em 'columns'")
    return DatasetRule(id=rule_id, type=rtype, severity=severity, message=message, params=params)


def _referenced_columns(rtype: str, params: dict[str, Any]) -> list[str]:
    if rtype == "unique":
        return list(params["columns"])
    if rtype == "formula":
        return [params["target"]]
    if rtype == "compare":
        return [params["left"]] + ([params["right"]] if "right" in params else [])
    if rtype == "required_if":
        return [params["when"]["column"], *params["then"]]
    return []


def load_rules_dict(data: dict[str, Any]) -> RuleSet:
    if not isinstance(data, dict) or not isinstance(data.get("columns"), dict):
        raise RulesError("o arquivo de regras precisa de uma seção 'columns'")
    columns = {name: _parse_column(name, raw) for name, raw in data["columns"].items()}
    rules = [_parse_rule(r, columns) for r in data.get("rules") or []]
    ids = [r.id for r in rules]
    if len(ids) != len(set(ids)):
        raise RulesError("ids de regras repetidos")
    read = ReadOptions(**(data.get("read") or {}))
    return RuleSet(
        name=str(data.get("name", "regras")),
        columns=columns,
        rules=rules,
        read=read,
        allow_extra_columns=bool(data.get("allow_extra_columns", True)),
    )


def load_rules(path: str | Path) -> RuleSet:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise RulesError(f"não foi possível ler '{path}': {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise RulesError(f"YAML inválido: {exc}") from exc
    try:
        return load_rules_dict(data)
    except TypeError as exc:  # chaves inesperadas em read/columns
        raise RulesError(str(exc)) from exc
