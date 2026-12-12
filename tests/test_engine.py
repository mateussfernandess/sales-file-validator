from datetime import date

import pandas as pd
import pytest

from sales_validator import Validator, load_rules_dict


def run(columns, rows, rules=None, read=None, today=date(2026, 6, 1), **extra):
    rs = load_rules_dict({"columns": columns, "rules": rules or [], "read": read or {}, **extra})
    return Validator(rs, today=today).validate(pd.DataFrame(rows, dtype=object))


def rule_lines(result, rule):
    return sorted(i.line for i in result.issues if i.rule == rule)


def test_missing_required_column():
    r = run({"a": {"required": True}, "b": {}}, [{"b": "x"}])
    assert [i.rule for i in r.issues] == ["a.missing_column"]
    assert r.issues[0].line is None and not r.passed


def test_required_and_types():
    cols = {"q": {"type": "integer", "required": True}, "p": {"type": "number"},
            "d": {"type": "date", "format": "%d/%m/%Y"}, "b": {"type": "boolean"}}
    rows = [
        {"q": "1", "p": "2.5", "d": "01/02/2026", "b": "sim"},   # linha 2 ok
        {"q": "", "p": "x", "d": "31/02/2026", "b": "talvez"},   # linha 3
        {"q": "1.5", "p": "", "d": "", "b": ""},                 # linha 4
    ]
    r = run(cols, rows)
    assert rule_lines(r, "q.required") == [3]
    assert rule_lines(r, "q.type") == [4]
    assert rule_lines(r, "p.type") == [3]
    assert rule_lines(r, "d.type") == [3]
    assert rule_lines(r, "b.type") == [3]


def test_decimal_comma():
    r = run({"v": {"type": "number", "min": 0}}, [{"v": "1.234,56"}, {"v": "-0,01"}],
            read={"decimal": ","})
    assert rule_lines(r, "v.min") == [3]
    assert not rule_lines(r, "v.type")


def test_allowed_range_regex_length_unique():
    cols = {
        "c": {"allowed": ["A", "B"]},
        "n": {"type": "integer", "min": 1, "max": 10},
        "id": {"regex": r"^X\d{2}$", "unique": True, "max_length": 3},
    }
    rows = [{"c": "A", "n": "5", "id": "X01"},
            {"c": "Z", "n": "0", "id": "X01"},
            {"c": "B", "n": "11", "id": "Y123"}]
    r = run(cols, rows)
    assert rule_lines(r, "c.allowed") == [3]
    assert rule_lines(r, "n.min") == [3]
    assert rule_lines(r, "n.max") == [4]
    assert rule_lines(r, "id.unique") == [3]
    assert rule_lines(r, "id.regex") == [4]
    assert rule_lines(r, "id.max_length") == [4]


def test_not_future_and_severity_override():
    cols = {"d": {"type": "date", "not_future": True, "severities": {"not_future": "warning"}}}
    r = run(cols, [{"d": "2026-05-31"}, {"d": "2026-06-02"}])
    assert rule_lines(r, "d.not_future") == [3]
    assert r.passed and r.warnings == 1


def test_formula_with_tolerance():
    cols = {"q": {"type": "integer"}, "p": {"type": "number"}, "t": {"type": "number"}}
    rules = [{"id": "tot", "type": "formula", "target": "t", "expression": "q * p", "tolerance": 0.01}]
    rows = [{"q": "2", "p": "10.005", "t": "20.01"},   # diff 0.0 -> ok
            {"q": "2", "p": "10", "t": "20.01"},       # diff 0.01 -> ok (tolerância)
            {"q": "2", "p": "10", "t": "21"},          # erro
            {"q": "x", "p": "10", "t": "99"}]          # tipo inválido -> fórmula ignorada
    r = run(cols, rows, rules)
    assert rule_lines(r, "tot") == [4]


def test_compare_columns_and_value():
    cols = {"a": {"type": "date"}, "b": {"type": "date"}, "n": {"type": "number"}}
    rules = [{"id": "b_ge_a", "type": "compare", "left": "b", "op": ">=", "right": "a"},
             {"id": "n_lt_100", "type": "compare", "left": "n", "op": "<", "value": 100}]
    rows = [{"a": "2026-01-10", "b": "2026-01-09", "n": "100"},
            {"a": "2026-01-10", "b": "", "n": "5"}]
    r = run(cols, rows, rules)
    assert rule_lines(r, "b_ge_a") == [2]
    assert rule_lines(r, "n_lt_100") == [2]


def test_required_if():
    cols = {"s": {}, "d": {}}
    rules = [{"id": "d_se_ok", "type": "required_if", "when": {"column": "s", "in": ["ok"]}, "then": ["d"]}]
    r = run(cols, [{"s": "ok", "d": ""}, {"s": "ok", "d": "x"}, {"s": "no", "d": ""}], rules)
    assert rule_lines(r, "d_se_ok") == [2]


def test_unique_key_and_duplicate_rows():
    cols = {"k1": {}, "k2": {}, "v": {}}
    rules = [{"id": "chave", "type": "unique", "columns": ["k1", "k2"]},
             {"id": "dup", "type": "duplicate_rows", "severity": "warning"}]
    rows = [{"k1": "a", "k2": "1", "v": "x"},
            {"k1": "a", "k2": "2", "v": "x"},
            {"k1": "a", "k2": "1", "v": "y"},
            {"k1": "a", "k2": "1", "v": "x"}]
    r = run(cols, rows, rules)
    assert rule_lines(r, "chave") == [4, 5]
    assert "linha 2" in next(i.message for i in r.issues if i.rule == "chave")
    assert rule_lines(r, "dup") == [5]


def test_extra_columns_flagged_when_disallowed():
    r = run({"a": {}}, [{"a": "1", "z": "2"}], allow_extra_columns=False)
    assert [i.rule for i in r.issues] == ["extra_column"]
    assert r.passed  # é apenas aviso


@pytest.mark.parametrize("op, expected", [("<", []), (">", [2])])
def test_compare_ops(op, expected):
    rules = [{"id": "r", "type": "compare", "left": "n", "op": op, "value": 5}]
    r = run({"n": {"type": "number"}}, [{"n": "4"}], rules)
    assert rule_lines(r, "r") == expected
