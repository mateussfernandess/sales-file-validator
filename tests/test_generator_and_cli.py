import json

import pytest

from sales_validator import Validator
from sales_validator.cli import main as cli_main
from sales_validator.generator import ERROR_KINDS, generate, write_csv, write_xlsx

from .conftest import END_DATE, RULES_PATH, TODAY


def test_generator_is_deterministic():
    a = generate(100, 0.1, seed=7, end_date=END_DATE)
    b = generate(100, 0.1, seed=7, end_date=END_DATE)
    assert a.rows == b.rows and a.injected == b.injected
    assert len(a.injected) == 10


@pytest.mark.parametrize("writer, ext", [(write_csv, "csv"), (write_xlsx, "xlsx")])
def test_clean_file_passes(tmp_path, ruleset, writer, ext):
    path = writer(generate(400, 0.0, seed=1, end_date=END_DATE), tmp_path / f"v.{ext}")
    result = Validator(ruleset, today=TODAY).validate_file(path)
    assert result.issues == [], result.issues[:5]
    assert result.n_rows == 400


@pytest.mark.parametrize("writer, ext", [(write_csv, "csv"), (write_xlsx, "xlsx")])
def test_every_injected_error_is_detected(tmp_path, ruleset, writer, ext):
    data = generate(1000, 0.08, seed=123, end_date=END_DATE)
    assert {i["kind"] for i in data.injected} == set(ERROR_KINDS)
    path = writer(data, tmp_path / f"v.{ext}")
    result = Validator(ruleset, today=TODAY).validate_file(path)
    flagged = result.lines_with()
    missed = [i for i in data.injected if i["line"] not in flagged]
    assert missed == []
    # nenhum falso positivo: só linhas injetadas aparecem no relatório
    assert flagged <= {i["line"] for i in data.injected}


def test_cli_reports_and_exit_codes(tmp_path):
    data = tmp_path / "v.csv"
    write_csv(generate(200, 0.1, seed=3, end_date=END_DATE), data)
    out = tmp_path / "out"
    code = cli_main([str(data), "-r", str(RULES_PATH), "--today", TODAY.isoformat(),
                     "-o", str(out), "-q"])
    assert code == 1
    for ext in ("json", "html", "xlsx"):
        assert (out / f"v_validacao.{ext}").stat().st_size > 0
    report = json.loads((out / "v_validacao.json").read_text(encoding="utf-8"))
    assert report["summary"]["errors"] > 0 and report["summary"]["passed"] is False
    assert "REPROVADO" in (out / "v_validacao.html").read_text(encoding="utf-8")

    assert cli_main([str(data), "-r", str(RULES_PATH), "--fail-on", "never", "-q"]) == 0


def test_cli_clean_file_and_fail_on_warning(tmp_path):
    data = tmp_path / "ok.csv"
    write_csv(generate(50, 0.0, seed=3, end_date=END_DATE), data)
    args = [str(data), "-r", str(RULES_PATH), "--today", TODAY.isoformat(), "-q"]
    assert cli_main(args) == 0
    assert cli_main(args + ["--fail-on", "warning"]) == 0


def test_cli_usage_errors(tmp_path):
    bad_rules = tmp_path / "r.yaml"
    bad_rules.write_text("rules: []", encoding="utf-8")
    assert cli_main(["x.csv", "-r", str(bad_rules), "-q"]) == 2
    assert cli_main([str(tmp_path / "nao_existe.csv"), "-r", str(RULES_PATH), "-q"]) == 2
    txt = tmp_path / "a.json"
    txt.write_text("{}", encoding="utf-8")
    assert cli_main([str(txt), "-r", str(RULES_PATH), "-q"]) == 2


def test_xlsx_report_marks_rows(tmp_path, ruleset):
    from openpyxl import load_workbook

    from sales_validator.reports import write_xlsx as write_report

    data = generate(100, 0.1, seed=9, end_date=END_DATE)
    path = write_csv(data, tmp_path / "v.csv")
    result = Validator(ruleset, today=TODAY).validate_file(path)
    out = write_report(result, tmp_path / "rep.xlsx")
    wb = load_workbook(out)
    assert wb.sheetnames == ["Dados", "Problemas", "Resumo"]
    ws = wb["Dados"]
    bad_line = min(result.lines_with("error"))
    assert ws.cell(bad_line, 1).value == "ERRO"
    assert ws.cell(bad_line, 1).fill.fgColor.rgb.endswith("FDE2E2")
    assert wb["Problemas"].max_row == len(result.issues) + 1
