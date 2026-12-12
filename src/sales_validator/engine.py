"""Motor de validação: lê o arquivo, aplica as regras e devolve os problemas."""

from __future__ import annotations

import math
import operator
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .config import ColumnSpec, DatasetRule, ReadOptions, RuleSet

HEADER_OFFSET = 2  # linha 1 = cabeçalho; índice 0 do DataFrame = linha 2 do arquivo
TRUE_VALUES = {"true", "1", "sim", "s", "yes", "y", "verdadeiro"}
FALSE_VALUES = {"false", "0", "nao", "não", "n", "no", "falso"}
OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt,
       ">=": operator.ge, "==": operator.eq, "!=": operator.ne}


@dataclass
class Issue:
    rule: str
    severity: str
    message: str
    line: int | None = None
    column: str | None = None
    value: Any = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["value"] = _jsonable(self.value)
        return d


@dataclass
class ValidationResult:
    source: str
    rules_name: str
    n_rows: int
    columns: list[str]
    issues: list[Issue] = field(default_factory=list)
    data: pd.DataFrame | None = field(default=None, repr=False)

    @property
    def errors(self) -> int:
        return sum(1 for i in self.issues if i.severity == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for i in self.issues if i.severity == "warning")

    @property
    def passed(self) -> bool:
        return self.errors == 0

    def lines_with(self, severity: str | None = None) -> set[int]:
        return {i.line for i in self.issues
                if i.line is not None and (severity is None or i.severity == severity)}

    def summary(self) -> dict[str, Any]:
        by_rule = Counter((i.rule, i.severity) for i in self.issues)
        return {
            "source": self.source,
            "rules": self.rules_name,
            "rows": self.n_rows,
            "errors": self.errors,
            "warnings": self.warnings,
            "rows_with_errors": len(self.lines_with("error")),
            "rows_with_warnings": len(self.lines_with("warning") - self.lines_with("error")),
            "passed": self.passed,
            "by_rule": [
                {"rule": r, "severity": s, "count": c}
                for (r, s), c in sorted(by_rule.items(), key=lambda kv: (-kv[1], kv[0][0]))
            ],
        }

    def to_dict(self) -> dict[str, Any]:
        return {"summary": self.summary(), "issues": [i.to_dict() for i in self.issues]}


def _jsonable(v: Any) -> Any:
    if v is None or isinstance(v, (str, int, bool)):
        return v
    if isinstance(v, float):
        return None if math.isnan(v) else v
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return str(v)


# --------------------------------------------------------------------------- leitura

def read_table(path: str | Path, options: ReadOptions | None = None) -> pd.DataFrame:
    """Lê CSV/XLSX mantendo os valores brutos (sem conversão automática de tipos)."""
    options = options or ReadOptions()
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(path, sheet_name=options.sheet, dtype=object, na_filter=False)
    elif suffix in (".csv", ".txt"):
        df = pd.read_csv(path, sep=options.sep, encoding=options.encoding,
                         dtype=str, keep_default_na=False)
    else:
        raise ValueError(f"formato não suportado: '{suffix}' (use .csv ou .xlsx)")
    df = df.astype(object)
    df = df.where(df.notna(), "")
    df.columns = [str(c).strip() for c in df.columns]
    return df.map(lambda v: v.strip() if isinstance(v, str) else v).reset_index(drop=True)


# --------------------------------------------------------------------------- parsing

def is_blank(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    if v is pd.NaT:
        return True
    return isinstance(v, str) and v.strip() == ""


def parse_number(v: Any, decimal: str = ".") -> float:
    if isinstance(v, bool):
        return math.nan
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        t = v.strip().replace(" ", "")
        if decimal == ",":
            t = t.replace(".", "").replace(",", ".")
        try:
            f = float(t)
        except ValueError:
            return math.nan
        return f if math.isfinite(f) else math.nan
    return math.nan


def parse_date(v: Any, fmt: str) -> pd.Timestamp:
    if isinstance(v, datetime):
        return pd.Timestamp(v).normalize()
    if isinstance(v, date):
        return pd.Timestamp(v)
    if isinstance(v, str):
        try:
            return pd.Timestamp(datetime.strptime(v.strip(), fmt))
        except ValueError:
            return pd.NaT
    return pd.NaT


def parse_bool(v: Any) -> Any:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in TRUE_VALUES:
        return True
    if s in FALSE_VALUES:
        return False
    return None


# --------------------------------------------------------------------------- validador

class Validator:
    def __init__(self, ruleset: RuleSet, today: date | None = None):
        self.rs = ruleset
        self.today = pd.Timestamp(today or date.today())

    def validate_file(self, path: str | Path) -> ValidationResult:
        df = read_table(path, self.rs.read)
        return self.validate(df, source=str(path))

    def validate(self, df: pd.DataFrame, source: str = "<dataframe>") -> ValidationResult:
        df = df.reset_index(drop=True)
        self.issues: list[Issue] = []
        self.typed: dict[str, pd.Series] = {}
        self.df = df

        self._check_structure(df)
        for name, spec in self.rs.columns.items():
            if name in df.columns:
                self._check_column(df[name], spec)
        for rule in self.rs.rules:
            getattr(self, f"_rule_{rule.type}")(rule)

        self.issues.sort(key=lambda i: (i.line or 0, i.severity != "error", i.column or "", i.rule))
        return ValidationResult(source=source, rules_name=self.rs.name, n_rows=len(df),
                                columns=list(df.columns), issues=self.issues, data=df)

    # ---- helpers
    def _add(self, rule: str, severity: str, message: str, idx: int | None = None,
             column: str | None = None, value: Any = None) -> None:
        line = None if idx is None else int(idx) + HEADER_OFFSET
        self.issues.append(Issue(rule, severity, message, line, column, value))

    def _add_mask(self, mask: pd.Series, rule: str, severity: str, message: str,
                  column: str | None, values: pd.Series | None = None) -> None:
        for idx in mask[mask].index:
            value = values.iloc[idx] if values is not None else None
            msg = message.replace("{value}", str(value))
            self._add(rule, severity, msg, idx, column, value)

    # ---- estrutura
    def _check_structure(self, df: pd.DataFrame) -> None:
        for name, spec in self.rs.columns.items():
            if name not in df.columns and spec.required:
                self._add(f"{name}.missing_column", spec.severity_for("missing_column"),
                          f"coluna obrigatória '{name}' não encontrada no arquivo", column=name)
        if not self.rs.allow_extra_columns:
            for col in df.columns:
                if col not in self.rs.columns:
                    self._add("extra_column", "warning", f"coluna não prevista: '{col}'", column=col)

    # ---- coluna
    def _check_column(self, s: pd.Series, spec: ColumnSpec) -> None:
        name = spec.name
        rid = lambda check: f"{name}.{check}"  # noqa: E731
        blank = s.map(is_blank).astype(bool)

        if spec.required:
            self._add_mask(blank, rid("required"), spec.severity_for("required"),
                           "valor obrigatório ausente", name, s)

        # conversão de tipo
        if spec.type in ("integer", "number"):
            typed = s.map(lambda v: parse_number(v, self.rs.read.decimal)).astype(float)
            bad = ~blank & typed.isna()
            if spec.type == "integer":
                bad |= ~blank & typed.notna() & (typed % 1 != 0)
                label = "inteiro"
            else:
                label = "numérico"
            self._add_mask(bad, rid("type"), spec.severity_for("type"),
                           f"valor '{{value}}' não é {label}", name, s)
        elif spec.type == "date":
            typed = pd.to_datetime(s.map(lambda v: parse_date(v, spec.format)))
            bad = ~blank & typed.isna()
            self._add_mask(bad, rid("type"), spec.severity_for("type"),
                           f"data '{{value}}' inválida (formato esperado {spec.format})", name, s)
        elif spec.type == "boolean":
            typed = s.map(parse_bool)
            bad = ~blank & typed.isna()
            self._add_mask(bad, rid("type"), spec.severity_for("type"),
                           "valor '{value}' não é booleano", name, s)
        else:
            typed = s.map(lambda v: "" if is_blank(v) else str(v))
            bad = pd.Series(False, index=s.index)

        valid = ~blank & ~bad
        self.typed[name] = typed.where(valid)

        if spec.allowed is not None:
            allowed = {str(a) for a in spec.allowed}
            out = valid & ~s.map(lambda v: str(v) in allowed).astype(bool)
            self._add_mask(out, rid("allowed"), spec.severity_for("allowed"),
                           "valor '{value}' fora da lista permitida", name, s)

        if spec.type in ("integer", "number"):
            if spec.min is not None:
                self._add_mask(valid & (typed < spec.min), rid("min"), spec.severity_for("min"),
                               f"valor {{value}} menor que o mínimo {spec.min}", name, s)
            if spec.max is not None:
                self._add_mask(valid & (typed > spec.max), rid("max"), spec.severity_for("max"),
                               f"valor {{value}} maior que o máximo {spec.max}", name, s)

        if spec.regex is not None:
            pattern = re.compile(spec.regex)
            nomatch = valid & ~s.map(lambda v: bool(pattern.fullmatch(str(v)))).astype(bool)
            self._add_mask(nomatch, rid("regex"), spec.severity_for("regex"),
                           "valor '{value}' fora do formato esperado", name, s)

        if spec.min_length is not None or spec.max_length is not None:
            length = s.map(lambda v: len(str(v)))
            if spec.min_length is not None:
                self._add_mask(valid & (length < spec.min_length), rid("min_length"),
                               spec.severity_for("min_length"),
                               f"texto menor que {spec.min_length} caracteres", name, s)
            if spec.max_length is not None:
                self._add_mask(valid & (length > spec.max_length), rid("max_length"),
                               spec.severity_for("max_length"),
                               f"texto maior que {spec.max_length} caracteres", name, s)

        if spec.not_future and spec.type == "date":
            fut = valid & (typed > self.today)
            self._add_mask(fut, rid("not_future"), spec.severity_for("not_future"),
                           "data '{value}' está no futuro", name, s)

        if spec.unique:
            dup = valid & s.astype(str).duplicated(keep="first")
            self._add_mask(dup, rid("unique"), spec.severity_for("unique"),
                           "valor '{value}' repetido na coluna", name, s)

    # ---- regras de conjunto
    def _present(self, cols: list[str]) -> bool:
        return all(c in self.df.columns for c in cols)

    def _rule_unique(self, rule: DatasetRule) -> None:
        cols = list(rule.params["columns"])
        if not self._present(cols):
            return
        keys = self.df[cols].astype(str).agg("|".join, axis=1)
        all_blank = self.df[cols].map(is_blank).all(axis=1)
        first_seen: dict[str, int] = {}
        for idx, key in keys.items():
            if all_blank.iloc[idx]:
                continue
            if key in first_seen:
                msg = rule.message or (f"chave {cols} = '{key}' duplicada "
                                       f"(primeira ocorrência na linha {first_seen[key]})")
                self._add(rule.id, rule.severity, msg, idx, ",".join(cols), key)
            else:
                first_seen[key] = int(idx) + HEADER_OFFSET

    def _rule_duplicate_rows(self, rule: DatasetRule) -> None:
        ignore = set(rule.params.get("ignore", []))
        cols = [c for c in self.df.columns if c not in ignore]
        dup = self.df[cols].astype(str).duplicated(keep="first")
        self._add_mask(dup, rule.id, rule.severity,
                       rule.message or "linha idêntica a uma linha anterior", None)

    def _rule_formula(self, rule: DatasetRule) -> None:
        target = rule.params["target"]
        numeric = {c: s for c, s in self.typed.items()
                   if self.rs.columns[c].type in ("integer", "number")}
        if target not in numeric:
            return
        frame = pd.DataFrame(numeric).astype(float)
        try:
            expected = frame.eval(rule.params["expression"], engine="python")
        except Exception as exc:  # noqa: BLE001 - expressão definida pelo usuário
            self._add(rule.id, "error", f"expressão inválida: {exc}")
            return
        actual = frame[target]
        tol = float(rule.params.get("tolerance", 0.0))
        diff = (actual - expected).abs()
        mask = actual.notna() & expected.notna() & (diff > tol + 1e-9)
        for idx in mask[mask].index:
            msg = rule.message or (f"{target} = {actual[idx]:.2f}, esperado "
                                   f"{rule.params['expression']} = {expected[idx]:.2f} "
                                   f"(tolerância {tol})")
            self._add(rule.id, rule.severity, msg, idx, target, self.df[target].iloc[idx])

    def _rule_compare(self, rule: DatasetRule) -> None:
        left_col, op = rule.params["left"], rule.params["op"]
        if left_col not in self.typed:
            return
        left = self.typed[left_col]
        if "right" in rule.params:
            if rule.params["right"] not in self.typed:
                return
            right = self.typed[rule.params["right"]]
            right_label = rule.params["right"]
        else:
            raw = rule.params["value"]
            right_label = str(raw)
            if self.rs.columns[left_col].type == "date":
                right = pd.Series(pd.Timestamp(raw), index=left.index)
            else:
                right = pd.Series(raw, index=left.index)
        both = left.notna() & right.notna()
        ok = pd.Series(True, index=left.index)
        ok[both] = OPS[op](left[both], right[both]).astype(bool)
        mask = both & ~ok
        msg = rule.message or f"condição violada: {left_col} {op} {right_label}"
        self._add_mask(mask, rule.id, rule.severity, msg, left_col, self.df[left_col])

    def _rule_required_if(self, rule: DatasetRule) -> None:
        when = rule.params["when"]
        then = list(rule.params["then"])
        if not self._present([when["column"], *then]):
            return
        values = {str(v) for v in when["in"]}
        cond = self.df[when["column"]].map(lambda v: str(v) in values).astype(bool)
        for col in then:
            blank = self.df[col].map(is_blank).astype(bool)
            msg = rule.message or (f"'{col}' é obrigatório quando "
                                   f"{when['column']} em {sorted(values)}")
            self._add_mask(cond & blank, rule.id, rule.severity, msg, col)


def validate_file(path: str | Path, ruleset: RuleSet, today: date | None = None) -> ValidationResult:
    return Validator(ruleset, today=today).validate_file(path)
