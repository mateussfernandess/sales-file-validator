"""Geração de relatórios: console (rich), JSON, HTML e XLSX com linhas marcadas."""

from __future__ import annotations

import html
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .engine import HEADER_OFFSET, ValidationResult

SEV_LABEL = {"error": "ERRO", "warning": "AVISO"}
SEV_STYLE = {"error": "bold red", "warning": "yellow"}


# --------------------------------------------------------------------------- console

def print_console(result: ValidationResult, console: Console | None = None, max_issues: int = 20) -> None:
    console = console or Console()
    s = result.summary()
    status = "[bold green]APROVADO[/]" if s["passed"] else "[bold red]REPROVADO[/]"
    console.print(Panel.fit(
        f"{status}\n"
        f"Arquivo: [cyan]{s['source']}[/]  |  Regras: [cyan]{s['rules']}[/]\n"
        f"Linhas: {s['rows']}  |  [red]Erros: {s['errors']}[/] "
        f"({s['rows_with_errors']} linhas)  |  [yellow]Avisos: {s['warnings']}[/]",
        title="sales-file-validator",
    ))
    if not result.issues:
        return

    by_rule = Table(title="Problemas por regra", show_lines=False)
    by_rule.add_column("Regra")
    by_rule.add_column("Severidade")
    by_rule.add_column("Qtde", justify="right")
    for r in s["by_rule"]:
        by_rule.add_row(r["rule"], f"[{SEV_STYLE[r['severity']]}]{SEV_LABEL[r['severity']]}[/]",
                        str(r["count"]))
    console.print(by_rule)
    if max_issues <= 0:
        return

    detail = Table(title=f"Primeiros {min(max_issues, len(result.issues))} de {len(result.issues)} problemas")
    for col, kw in (("Linha", {"justify": "right"}), ("Sev.", {}), ("Coluna", {}),
                    ("Regra", {}), ("Mensagem", {"overflow": "fold"})):
        detail.add_column(col, **kw)
    for i in result.issues[:max_issues]:
        detail.add_row(str(i.line or "-"), f"[{SEV_STYLE[i.severity]}]{SEV_LABEL[i.severity]}[/]",
                       i.column or "-", i.rule, i.message)
    console.print(detail)


# --------------------------------------------------------------------------- JSON

def write_json(result: ValidationResult, path: str | Path) -> Path:
    path = Path(path)
    payload = {"generated_at": datetime.now().isoformat(timespec="seconds"), **result.to_dict()}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- HTML

_CSS = """
body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:2rem;color:#1f2933;background:#f7f9fb}
h1{margin:0 0 .2rem} .muted{color:#61707d}
.cards{display:flex;gap:1rem;margin:1.2rem 0;flex-wrap:wrap}
.card{background:#fff;border-radius:10px;padding:1rem 1.4rem;box-shadow:0 1px 3px #0002;min-width:140px}
.card b{display:block;font-size:1.8rem}
.ok{color:#1e8e3e}.err{color:#c62828}.warn{color:#b26a00}
table{border-collapse:collapse;width:100%;background:#fff;margin:.6rem 0 1.6rem;font-size:.9rem}
th,td{border-bottom:1px solid #e3e8ee;padding:.45rem .6rem;text-align:left;vertical-align:top}
th{background:#eef2f6;position:sticky;top:0}
tr.error td:first-child{border-left:4px solid #c62828} tr.warning td:first-child{border-left:4px solid #f0a500}
td.bad-error{background:#fde2e2} td.bad-warning{background:#fff4d6}
.filters button{margin-right:.4rem;padding:.3rem .8rem;border:1px solid #c5ced8;border-radius:6px;background:#fff;cursor:pointer}
.scroll{max-height:520px;overflow:auto}
"""

_JS = """
function f(sev){document.querySelectorAll('#issues tbody tr').forEach(function(r){
 r.style.display=(sev==='all'||r.classList.contains(sev))?'':'none';});}
"""


def write_html(result: ValidationResult, path: str | Path, max_rows: int = 500) -> Path:
    e = html.escape
    s = result.summary()
    status = ('<span class="ok">APROVADO</span>' if s["passed"]
              else '<span class="err">REPROVADO</span>')

    rules_rows = "".join(
        f"<tr class='{r['severity']}'><td>{e(r['rule'])}</td>"
        f"<td>{SEV_LABEL[r['severity']]}</td><td>{r['count']}</td></tr>"
        for r in s["by_rule"]
    ) or "<tr><td colspan=3>Nenhum problema encontrado 🎉</td></tr>"

    issue_rows = "".join(
        f"<tr class='{i.severity}'><td>{i.line or '-'}</td><td>{SEV_LABEL[i.severity]}</td>"
        f"<td>{e(i.column or '-')}</td><td>{e(i.rule)}</td><td>{e(i.message)}</td></tr>"
        for i in result.issues
    )

    # linhas problemáticas com as células destacadas
    data_html = ""
    if result.data is not None and result.issues:
        cell_sev: dict[tuple[int, str], str] = {}
        row_sev: dict[int, str] = {}
        for i in result.issues:
            if i.line is None:
                continue
            if row_sev.get(i.line) != "error":
                row_sev[i.line] = i.severity
            for col in (i.column or "").split(","):
                if cell_sev.get((i.line, col)) != "error":
                    cell_sev[(i.line, col)] = i.severity
        cols = list(result.data.columns)
        head = "".join(f"<th>{e(c)}</th>" for c in cols)
        body = []
        for line in sorted(row_sev)[:max_rows]:
            row = result.data.iloc[line - HEADER_OFFSET]
            tds = "".join(
                f"<td class='bad-{cell_sev[(line, c)]}'>{e(str(row[c]))}</td>"
                if (line, c) in cell_sev else f"<td>{e(str(row[c]))}</td>"
                for c in cols
            )
            body.append(f"<tr class='{row_sev[line]}'><td>{line}</td>{tds}</tr>")
        data_html = (f"<h2>Linhas problemáticas ({len(row_sev)})</h2><div class='scroll'>"
                     f"<table><thead><tr><th>Linha</th>{head}</tr></thead>"
                     f"<tbody>{''.join(body)}</tbody></table></div>")

    doc = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Relatório de validação - {e(Path(s['source']).name)}</title>
<style>{_CSS}</style><script>{_JS}</script></head><body>
<h1>Relatório de validação {status}</h1>
<div class="muted">Arquivo <b>{e(s['source'])}</b> · regras <b>{e(s['rules'])}</b> ·
gerado em {datetime.now():%d/%m/%Y %H:%M}</div>
<div class="cards">
 <div class="card">Linhas<b>{s['rows']}</b></div>
 <div class="card err">Erros<b>{s['errors']}</b>{s['rows_with_errors']} linhas</div>
 <div class="card warn">Avisos<b>{s['warnings']}</b></div>
</div>
<h2>Problemas por regra</h2>
<table><thead><tr><th>Regra</th><th>Severidade</th><th>Qtde</th></tr></thead>
<tbody>{rules_rows}</tbody></table>
{data_html}
<h2>Todos os problemas ({len(result.issues)})</h2>
<div class="filters"><button onclick="f('all')">Todos</button>
<button onclick="f('error')">Erros</button><button onclick="f('warning')">Avisos</button></div>
<div class="scroll"><table id="issues"><thead><tr><th>Linha</th><th>Severidade</th><th>Coluna</th>
<th>Regra</th><th>Mensagem</th></tr></thead><tbody>{issue_rows}</tbody></table></div>
</body></html>"""
    path = Path(path)
    path.write_text(doc, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- XLSX

FILL = {
    "error": PatternFill("solid", fgColor="FDE2E2"),
    "warning": PatternFill("solid", fgColor="FFF4D6"),
}
CELL_FILL = {
    "error": PatternFill("solid", fgColor="F28B82"),
    "warning": PatternFill("solid", fgColor="FDD663"),
}
BOLD = Font(bold=True)


def write_xlsx(result: ValidationResult, path: str | Path) -> Path:
    """Copia os dados com as linhas/células problemáticas pintadas e comentadas."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Dados"
    df = result.data
    cols = list(df.columns) if df is not None else []

    msgs: dict[tuple[int, str | None], list[str]] = defaultdict(list)
    row_sev: dict[int, str] = {}
    for i in result.issues:
        if i.line is None:
            continue
        if row_sev.get(i.line) != "error":
            row_sev[i.line] = i.severity
        for col in (i.column or "").split(",") or [None]:
            msgs[(i.line, col or None)].append(f"[{SEV_LABEL[i.severity]}] {i.message}")

    ws.append(["_status", *cols])
    for c in ws[1]:
        c.font = BOLD
    if df is not None:
        for idx, row in enumerate(df.itertuples(index=False)):
            line = idx + HEADER_OFFSET
            sev = row_sev.get(line)
            ws.append([SEV_LABEL.get(sev, "OK"), *row])
            if sev:
                for cell in ws[line]:
                    cell.fill = FILL[sev]
                row_msgs = msgs.get((line, None))
                if row_msgs:
                    ws.cell(line, 1).comment = Comment("\n".join(row_msgs), "validator")
                for j, col in enumerate(cols, start=2):
                    cell_msgs = msgs.get((line, col))
                    if cell_msgs:
                        cell = ws.cell(line, j)
                        cell.fill = CELL_FILL["error" if any(m.startswith("[ERRO]") for m in cell_msgs)
                                              else "warning"]
                        cell.comment = Comment("\n".join(cell_msgs), "validator")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    for j in range(1, len(cols) + 2):
        ws.column_dimensions[get_column_letter(j)].width = 14

    wp = wb.create_sheet("Problemas")
    wp.append(["Linha", "Severidade", "Coluna", "Regra", "Mensagem", "Valor"])
    for c in wp[1]:
        c.font = BOLD
    for i in result.issues:
        wp.append([i.line, SEV_LABEL[i.severity], i.column, i.rule, i.message,
                   None if i.value is None else str(i.value)])
        wp.cell(wp.max_row, 2).fill = CELL_FILL[i.severity]
    for col, width in zip("ABCDEF", (8, 11, 18, 28, 70, 18)):
        wp.column_dimensions[col].width = width
    wp.auto_filter.ref = wp.dimensions

    wr = wb.create_sheet("Resumo")
    s = result.summary()
    for k, label in (("source", "Arquivo"), ("rules", "Regras"), ("rows", "Linhas"),
                     ("errors", "Erros"), ("warnings", "Avisos"),
                     ("rows_with_errors", "Linhas com erro"), ("passed", "Aprovado")):
        wr.append([label, s[k]])
    wr.append([])
    wr.append(["Regra", "Severidade", "Qtde"])
    for r in s["by_rule"]:
        wr.append([r["rule"], SEV_LABEL[r["severity"]], r["count"]])
    wr.column_dimensions["A"].width = 30

    path = Path(path)
    wb.save(path)
    return path
