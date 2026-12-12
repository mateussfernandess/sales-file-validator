import pytest

from sales_validator import RulesError, load_rules, load_rules_dict


def test_example_rules_load(ruleset):
    assert ruleset.name == "vendas-exemplo"
    assert ruleset.read.sep == ";" and ruleset.read.decimal == ","
    assert ruleset.columns["quantidade"].severity_for("max") == "warning"
    assert ruleset.columns["quantidade"].severity_for("min") == "error"
    assert {r.type for r in ruleset.rules} == {
        "unique", "duplicate_rows", "formula", "compare", "required_if"}


@pytest.mark.parametrize("data, msg", [
    ({}, "columns"),
    ({"columns": {"a": {"type": "texto"}}}, "tipo"),
    ({"columns": {"a": {"severity": "fatal"}}}, "severidade"),
    ({"columns": {"a": {"regex": "("}}}, "regex"),
    ({"columns": {"a": {"foo": 1}}}, "desconhecidas"),
    ({"columns": {"a": {}}, "rules": [{"id": "x", "type": "magic"}]}, "tipo"),
    ({"columns": {"a": {}}, "rules": [{"id": "x", "type": "unique", "columns": ["b"]}]}, "não declarada"),
    ({"columns": {"a": {}}, "rules": [{"id": "x", "type": "compare", "left": "a", "op": "=~", "value": 1}]}, "operador"),
    ({"columns": {"a": {}}, "rules": [{"id": "x", "type": "formula", "target": "a"}]}, "ausentes"),
    ({"columns": {"a": {}}, "rules": [{"id": "x", "type": "duplicate_rows"},
                                      {"id": "x", "type": "duplicate_rows"}]}, "repetidos"),
])
def test_invalid_rules_raise(data, msg):
    with pytest.raises(RulesError, match=msg):
        load_rules_dict(data)


def test_invalid_yaml_file(tmp_path):
    p = tmp_path / "r.yaml"
    p.write_text("columns: [unclosed", encoding="utf-8")
    with pytest.raises(RulesError, match="YAML"):
        load_rules(p)
