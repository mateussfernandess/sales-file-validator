"""Gerador de arquivos de vendas 100% sintéticos, com erros injetados de propósito.

Todos os nomes, códigos e valores são inventados. O manifesto (opcional) lista
em qual linha cada erro foi injetado, o que permite medir se o validador o detecta.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from openpyxl import Workbook

COLUMNS = [
    "pedido_id", "item", "data_venda", "data_entrega", "cliente_id", "vendedor_id",
    "canal", "regiao", "sku", "categoria", "quantidade", "preco_unitario",
    "desconto", "total", "status", "email_contato",
]

CANAIS = ["loja_fisica", "ecommerce", "marketplace", "televendas"]
REGIOES = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]
STATUS = ["pendente", "faturado", "enviado", "entregue", "cancelado"]
CATALOGO = {  # categoria -> (prefixo SKU, faixa de preço)
    "Papelaria": ("PAP", (2.5, 60.0)),
    "Utilidades": ("UTL", (9.9, 180.0)),
    "Eletronicos": ("ELE", (49.0, 3500.0)),
    "Brinquedos": ("BRQ", (15.0, 400.0)),
    "Esporte": ("ESP", (20.0, 900.0)),
}

ERROR_KINDS = [
    "missing_required", "invalid_date", "future_date", "invalid_domain",
    "non_numeric", "out_of_range", "total_mismatch", "duplicate_key",
    "bad_format", "delivery_before_sale", "missing_delivery", "duplicate_row",
    "bad_email",
]

DATE_FMT = "%d/%m/%Y"


@dataclass
class GeneratedData:
    rows: list[dict[str, Any]]
    injected: list[dict[str, Any]] = field(default_factory=list)  # {"line", "kind"}


def _clean_row(rng: random.Random, pedido: int, item: int, sale: date, cliente: str,
               canal: str, regiao: str) -> dict[str, Any]:
    categoria = rng.choice(list(CATALOGO))
    prefix, (lo, hi) = CATALOGO[categoria]
    qtd = rng.choices([1, 2, 3, 4, 5, 10, 20], weights=[40, 20, 12, 8, 8, 7, 5])[0]
    preco = round(rng.uniform(lo, hi), 2)
    bruto = round(qtd * preco, 2)
    desconto = round(bruto * rng.choice([0, 0, 0, 0.05, 0.1]), 2)
    status = rng.choices(STATUS, weights=[10, 15, 20, 50, 5])[0]
    entrega = sale + timedelta(days=rng.randint(1, 12))
    return {
        "pedido_id": f"PED-{pedido:06d}",
        "item": item,
        "data_venda": sale,
        "data_entrega": entrega if status in ("enviado", "entregue") else None,
        "cliente_id": cliente,
        "vendedor_id": f"V{rng.randint(1, 40):03d}",
        "canal": canal,
        "regiao": regiao,
        "sku": f"SKU-{prefix}-{rng.randint(1, 9999):04d}",
        "categoria": categoria,
        "quantidade": qtd,
        "preco_unitario": preco,
        "desconto": desconto,
        "total": round(bruto - desconto, 2),
        "status": status,
        "email_contato": f"{cliente.lower().replace('-', '')}@example.com" if rng.random() < 0.7 else None,
    }


def generate(n_rows: int = 500, error_rate: float = 0.05, seed: int = 42,
             end_date: date | None = None, days: int = 180) -> GeneratedData:
    """Gera `n_rows` itens de pedido; ~`error_rate` das linhas recebem 1 erro cada."""
    rng = random.Random(seed)
    end_date = end_date or date.today()
    rows: list[dict[str, Any]] = []
    pedido = 100000
    while len(rows) < n_rows:
        pedido += rng.randint(1, 3)
        sale = end_date - timedelta(days=rng.randint(0, days))
        cliente = f"CLI-{rng.randint(1, 99999):05d}"
        canal, regiao = rng.choice(CANAIS), rng.choice(REGIOES)
        for item in range(1, rng.choice([1, 1, 1, 2, 3]) + 1):
            if len(rows) == n_rows:
                break
            rows.append(_clean_row(rng, pedido, item, sale, cliente, canal, regiao))

    n_errors = round(n_rows * error_rate)
    targets = sorted(rng.sample(range(n_rows), min(n_errors, n_rows)))
    target_set = set(targets)
    clean_idx = [i for i in range(n_rows) if i not in target_set]
    injected = []
    for n, idx in enumerate(targets):
        kind = ERROR_KINDS[n % len(ERROR_KINDS)]
        earlier = [i for i in clean_idx if i < idx]  # a cópia precisa vir antes
        if kind in ("duplicate_key", "duplicate_row") and not earlier:
            kind = "missing_required"
        _inject(rng, rows, idx, kind, earlier, end_date)
        injected.append({"line": idx + 2, "kind": kind})
    return GeneratedData(rows=rows, injected=injected)


def _inject(rng: random.Random, rows: list[dict[str, Any]], idx: int, kind: str,
            earlier: list[int], end_date: date) -> None:
    r = rows[idx]
    if kind == "missing_required":
        r[rng.choice(["cliente_id", "quantidade", "data_venda"])] = None
    elif kind == "invalid_date":
        r["data_venda"] = rng.choice(["31/02/2026", "2026-13-01", "15/15/2026", "ontem"])
    elif kind == "future_date":
        r["data_venda"] = end_date + timedelta(days=rng.randint(730, 1500))
        r["data_entrega"], r["status"] = None, "pendente"
    elif kind == "invalid_domain":
        r["canal"] = rng.choice(["loja", "site", "whatsapp", "LOJA_FISICA"])
    elif kind == "non_numeric":
        r["quantidade"] = rng.choice(["dez", "2,5", "N/A"])
    elif kind == "out_of_range":
        r["quantidade"] = rng.choice([0, -3, 9999])
        r["total"] = round(r["quantidade"] * r["preco_unitario"] - r["desconto"], 2)
    elif kind == "total_mismatch":
        r["total"] = round(r["total"] * rng.choice([1.1, 0.5, 2]) + 1, 2)
    elif kind == "duplicate_key":
        src = rows[rng.choice(earlier)]
        r["pedido_id"], r["item"] = src["pedido_id"], src["item"]
    elif kind == "bad_format":
        r["pedido_id"] = rng.choice(["PED-12A45", "P-000123", "PED000123", "ped-000123"])
    elif kind == "delivery_before_sale":
        r["data_entrega"] = r["data_venda"] - timedelta(days=rng.randint(1, 10))
        r["status"] = "entregue"
    elif kind == "missing_delivery":
        r["status"], r["data_entrega"] = "entregue", None
    elif kind == "duplicate_row":
        rows[idx] = dict(rows[rng.choice(earlier)])
    elif kind == "bad_email":
        r["email_contato"] = rng.choice(["cliente@", "sem-arroba.example.com", "a b@example.com"])
    else:  # pragma: no cover
        raise ValueError(kind)


# --------------------------------------------------------------------------- escrita

def _fmt_csv(v: Any, decimal: str) -> str:
    if v is None:
        return ""
    if isinstance(v, date):
        return v.strftime(DATE_FMT)
    if isinstance(v, float):
        s = f"{v:.2f}"
        return s.replace(".", decimal)
    return str(v)


def write_csv(data: GeneratedData, path: str | Path, sep: str = ";", decimal: str = ",") -> Path:
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=sep)
        w.writerow(COLUMNS)
        for r in data.rows:
            w.writerow([_fmt_csv(r[c], decimal) for c in COLUMNS])
    return path


def write_xlsx(data: GeneratedData, path: str | Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "vendas"
    ws.append(COLUMNS)
    for r in data.rows:
        ws.append([r[c] for c in COLUMNS])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, date):
                cell.number_format = "DD/MM/YYYY"
    path = Path(path)
    wb.save(path)
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sales-generate",
                                description="Gera arquivo de vendas sintético com erros injetados.")
    p.add_argument("-n", "--rows", type=int, default=500)
    p.add_argument("-e", "--error-rate", type=float, default=0.05,
                   help="fração de linhas com erro injetado (0 a 1, padrão 0.05)")
    p.add_argument("-s", "--seed", type=int, default=42)
    p.add_argument("--end-date", type=date.fromisoformat, help="data final das vendas (padrão: hoje)")
    p.add_argument("-o", "--out", default="vendas.csv", help="arquivo de saída (.csv ou .xlsx)")
    p.add_argument("--manifest", help="grava JSON com as linhas e tipos de erro injetados")
    args = p.parse_args(argv)

    if not 0 <= args.error_rate <= 1:
        p.error("--error-rate deve estar entre 0 e 1")
    data = generate(args.rows, args.error_rate, args.seed, args.end_date)
    out = Path(args.out)
    (write_xlsx if out.suffix.lower() == ".xlsx" else write_csv)(data, out)
    if args.manifest:
        Path(args.manifest).write_text(json.dumps(data.injected, indent=2), encoding="utf-8")
    print(f"{len(data.rows)} linhas gravadas em {out} ({len(data.injected)} com erro injetado)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
