# 🧾 Sales File Validator — o arquivo de vendas passa pela porta antes de virar número

Quem trabalha com operação comercial conhece a cena. O arquivo de vendas do mês chega (do ERP, do e-commerce, de uma planilha preenchida à mão), entra no pipeline e alimenta o painel de meta, o forecast e a comissão. Três dias depois alguém descobre que um total não fechava, que uma data era `2026-13-01` ou que o mesmo pedido entrou duas vezes. A correção sai cara porque o número já foi apresentado.

Este projeto é o porteiro dessa carga: valida **CSV/XLSX** contra **regras escritas em YAML** e responde, para cada problema, **qual linha, qual coluna, qual regra e por quê**. O resultado sai num relatório que dá para devolver a quem gerou o arquivo e num *exit code* que um CI ou orquestrador usa para barrar a carga.

![Relatório HTML de validação de um arquivo de vendas sintético: 200 linhas, 11 erros e 2 avisos, com linha, coluna, regra e mensagem de cada problema](docs/relatorio-html.png)

<sub>Recorte do relatório HTML de exemplo ([`examples/relatorio_exemplo.html`](examples/relatorio_exemplo.html)), gerado a partir de um arquivo **100% sintético** com erros injetados de propósito. O relatório completo também lista as linhas problemáticas com as células destacadas.</sub>

E o mesmo resultado na versão que vai de volta para quem gerou o arquivo: o XLSX marcado ([`examples/relatorio_exemplo.xlsx`](examples/relatorio_exemplo.xlsx)), aberto no Excel, com a coluna `_status`, a linha pintada e a célula culpada destacada e comentada.

![Relatório XLSX aberto no Excel: aba Dados com as linhas de erro pintadas de vermelho e as células com problema destacadas (data vazia, 2026-13-01, data futura, LOJA_FISICA, N/A)](docs/relatorio-xlsx.png)

### 🧭 Decisões de arquitetura

- **Regras em YAML, não em código.** Quem conhece a regra de negócio lê o arquivo de regras e propõe mudança num PR, sem tocar no motor.
- **Ler como texto, tipar depois.** O arquivo entra sem conversão automática de tipos, e cada coluna é convertida segundo a regra. Assim nada é "consertado" em silêncio na leitura, e uma célula ruim gera **um** problema, sem cascata de falsos positivos nas regras seguintes.
- **Erro não é aviso.** Nem todo desvio deve travar a carga: quantidade 9999 pode ser um pedido grande de verdade. A severidade é por regra, e `--fail-on` decide o que reprova.
- **Feito para entrar num pipeline.** CLI com exit code `0/1/2`, relatório JSON para máquinas e HTML/XLSX para pessoas.
- **Testado contra o próprio gerador de erros.** Os testes injetam 13 tipos de erro e exigem **100% de detecção e nenhum falso positivo**, em CSV e em XLSX.

Tudo aqui é **sintético**: os dados vêm de um gerador incluído no projeto, e as regras de exemplo são genéricas e inventadas.

---

## ✨ Funcionalidades

| Categoria | O que valida |
|---|---|
| 🧱 Estrutura | colunas obrigatórias presentes; colunas extras (opcional) |
| 🔤 Tipos | `string`, `integer`, `number` (aceita vírgula decimal), `date` (formato configurável), `boolean` |
| 📏 Valores | obrigatoriedade, lista de valores permitidos, faixa `min`/`max`, `regex`, tamanho do texto, data não futura, unicidade da coluna |
| 🔗 Regras entre colunas | `formula` (ex.: `total = quantidade × preço − desconto` com tolerância), `compare` (ex.: entrega ≥ venda), `required_if` (ex.: entrega obrigatória se status = entregue) |
| 🧬 Duplicidade | chave composta única (`unique`) e linhas inteiras repetidas (`duplicate_rows`) |
| 🚦 Severidade | `error` ou `warning`, por coluna ou por verificação (`severities`) |
| 📊 Relatórios | console colorido (rich), **HTML** com filtros, **XLSX** com linhas/células pintadas e comentadas, **JSON** |
| 🤖 CI | exit code `0` (ok), `1` (falhou), `2` (erro de uso); `--fail-on error\|warning\|never` |
| 🧪 Dados de teste | `sales-generate` cria arquivos sintéticos com 13 tipos de erro injetados e um manifesto |
| 🖥️ UI (opcional) | mini app Streamlit para upload e download dos relatórios |

---

## 🏗️ Arquitetura

```mermaid
flowchart LR
    subgraph Entrada
        A[📄 CSV / XLSX]
        R[⚙️ regras.yaml]
        G[🎲 sales-generate<br/>dados sintéticos + erros] --> A
    end

    R --> C[config.py<br/>carrega e valida regras]
    A --> L[engine.read_table<br/>lê valores brutos]
    C --> V
    L --> V[engine.Validator]

    subgraph V2[Validação]
        V --> V1[estrutura<br/>colunas]
        V --> V3[colunas<br/>tipo, domínio, faixa, regex...]
        V --> V4[regras de conjunto<br/>unique, formula, compare, required_if]
    end

    V1 & V3 & V4 --> RES[ValidationResult<br/>lista de Issues]

    RES --> O1[🖥️ Console rich]
    RES --> O2[🌐 HTML]
    RES --> O3[📗 XLSX marcado]
    RES --> O4[🧾 JSON]
    RES --> EX[🚦 exit code 0/1/2]

    CLI[sales-validate CLI] -.-> V
    UI[Streamlit app] -.-> V
```

O motor lê o arquivo **sem conversão automática de tipos** (tudo como texto, ou o valor nativo do Excel), converte coluna a coluna segundo as regras e guarda a versão tipada para as regras entre colunas. Uma célula com tipo inválido gera **um** problema e não dispara falsos positivos nas regras seguintes.

---

## 🚀 Como rodar (passo a passo)

### 1. Clonar e criar o ambiente

```bash
git clone https://github.com/mateussfernandess/sales-file-validator.git
cd sales-file-validator

python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux/macOS
source .venv/bin/activate

pip install -e ".[dev]"          # adicione ,ui para a interface: ".[dev,ui]"
```

### 2. Gerar um arquivo de vendas sintético

```bash
sales-generate --rows 500 --error-rate 0.05 --seed 42 --out vendas.csv --manifest erros.json
# 500 linhas gravadas em vendas.csv (25 com erro injetado)
```

Use `--out vendas.xlsx` para gerar em Excel. O `erros.json` lista a linha e o tipo de cada erro injetado.

### 3. Validar

```bash
sales-validate vendas.csv --rules rules/vendas_exemplo.yaml --out-dir reports
```

Saída no console (resumida; exemplo com 300 linhas e 10% de erros):

```
+--------------- sales-file-validator ----------------+
| REPROVADO                                           |
| Arquivo: vendas.csv  |  Regras: vendas-exemplo      |
| Linhas: 300  |  Erros: 30 (28 linhas)  |  Avisos: 4 |
+-----------------------------------------------------+
| Regra                           | Severidade | Qtde |
| chave_pedido_item_unica         | ERRO       |    4 |
| canal.allowed                   | ERRO       |    3 |
| data_venda.not_future           | ERRO       |    3 |
| total_confere                   | ERRO       |    2 |
| email_contato.regex             | AVISO      |    2 |
| ...                                                 |
| Linha | Sev. | Coluna     | Regra           | Mensagem                        |
|    38 | ERRO | data_venda | data_venda.type | data '2026-13-01' inválida ...  |
|    95 | ERRO | total      | total_confere   | total = 26.41, esperado ... 23.10 |
```

Em `reports/` ficam `vendas_validacao.html`, `vendas_validacao.xlsx` e `vendas_validacao.json`.
Exemplos prontos: [`examples/relatorio_exemplo.html`](examples/relatorio_exemplo.html) e [`examples/relatorio_exemplo.xlsx`](examples/relatorio_exemplo.xlsx).

### 4. Opções úteis da CLI

| Opção | Descrição |
|---|---|
| `--json/--html/--xlsx ARQ` | grava cada relatório individualmente |
| `-o, --out-dir DIR` | grava os três relatórios na pasta |
| `--fail-on error\|warning\|never` | define quando o exit code é `1` (padrão: `error`) |
| `--today AAAA-MM-DD` | data de referência para `not_future` (útil em testes) |
| `--sheet NOME` | aba a ler em arquivos XLSX |
| `--max-console N` | quantos problemas listar no console |
| `-q, --quiet` | sem saída no console (só exit code e arquivos) |

### 5. Rodar os testes

```bash
pytest -q
```

### 6. (Opcional) Interface Streamlit

```bash
pip install -e ".[ui]"
streamlit run app/streamlit_app.py
```

Envie o CSV/XLSX (e, se quiser, um YAML de regras próprio), veja métricas e problemas e baixe os relatórios.

### 7. Usar no CI

```yaml
- run: sales-validate dados/vendas.csv --rules rules/vendas_exemplo.yaml --html relatorio.html
```

O passo falha (exit `1`) se houver qualquer erro. O arquivo [`ci/github-actions-ci.yml`](ci/github-actions-ci.yml) é um workflow pronto do GitHub Actions (testes + validação de um arquivo limpo, que deve passar, e de um com erros, que deve falhar): para ativá-lo, copie-o para `.github/workflows/ci.yml`.

---

## ⚙️ Escrevendo regras (YAML)

```yaml
name: vendas-exemplo
read: { sep: ";", decimal: ",", encoding: utf-8 }

columns:
  pedido_id:  { type: string, required: true, regex: '^PED-\d{6}$' }
  data_venda: { type: date, format: '%d/%m/%Y', required: true, not_future: true }
  canal:      { type: string, allowed: [loja_fisica, ecommerce, marketplace, televendas] }
  quantidade:
    type: integer
    required: true
    min: 1
    max: 500
    severities: { max: warning }     # só a checagem de máximo vira aviso
  email_contato: { type: string, regex: '^[^@\s]+@[^@\s]+\.[^@\s]+$', severity: warning }

rules:
  - { id: chave_pedido_item_unica, type: unique, columns: [pedido_id, item] }
  - { id: linha_duplicada, type: duplicate_rows, severity: warning }
  - id: total_confere
    type: formula
    target: total
    expression: quantidade * preco_unitario - desconto
    tolerance: 0.01
  - { id: entrega_apos_venda, type: compare, left: data_entrega, op: ">=", right: data_venda }
  - id: entrega_obrigatoria_se_entregue
    type: required_if
    when: { column: status, in: [entregue] }
    then: [data_entrega]
```

**Chaves de coluna:** `type`, `required`, `format`, `allowed`, `min`, `max`, `regex`, `min_length`, `max_length`, `not_future`, `unique`, `severity`, `severities`, `description`.

**Tipos de regra:** `unique` (`columns`), `duplicate_rows` (`ignore` opcional), `formula` (`target`, `expression`, `tolerance`), `compare` (`left`, `op`, `right` **ou** `value`), `required_if` (`when.column`, `when.in`, `then`). Todas aceitam `severity` e `message`.

O arquivo de regras é validado ao carregar (tipos, operadores, colunas referenciadas, regex) e erros de configuração retornam exit code `2`.

> ⚠️ A `expression` das fórmulas é avaliada com `DataFrame.eval` do pandas. Trate o YAML de regras como código: use apenas arquivos de regras confiáveis.

---

## 🧪 Gerador de dados sintéticos

`sales-generate` cria itens de pedido com IDs, SKUs, categorias, canais e valores **inventados** e injeta, em linhas sorteadas, um dos 13 tipos de erro:

`missing_required` · `invalid_date` · `future_date` · `invalid_domain` · `non_numeric` · `out_of_range` · `total_mismatch` · `duplicate_key` · `bad_format` · `delivery_before_sale` · `missing_delivery` · `duplicate_row` · `bad_email`

Os testes usam o manifesto para garantir que **100% dos erros injetados são detectados** e que **nenhuma linha limpa é marcada** (sem falsos positivos), tanto em CSV quanto em XLSX.

---

## 📁 Estrutura de pastas

```
sales-file-validator/
├── src/sales_validator/
│   ├── config.py        # schema e carregamento das regras YAML
│   ├── engine.py        # leitura CSV/XLSX + motor de validação
│   ├── reports.py       # console, HTML, XLSX marcado, JSON
│   ├── cli.py           # comando sales-validate
│   └── generator.py     # comando sales-generate (dados sintéticos)
├── rules/
│   └── vendas_exemplo.yaml
├── examples/            # CSV sintético, manifesto de erros e relatórios gerados
├── docs/                # screenshots dos relatórios (HTML e XLSX) usadas no README
├── app/
│   └── streamlit_app.py # UI opcional
├── tests/               # pytest (regras, motor, gerador, CLI, relatórios)
├── ci/github-actions-ci.yml  # workflow pronto para o GitHub Actions
├── pyproject.toml
└── LICENSE
```

---

## 🛣️ Próximos passos

- [ ] Leitura em *chunks* para arquivos muito grandes (hoje o arquivo é carregado inteiro na memória)
- [ ] Regras de agregação (ex.: soma por pedido, contagem mínima por dia)
- [ ] Detecção automática de separador/encoding do CSV
- [ ] Sugestão de regras a partir de um arquivo de referência ("profiling")
- [ ] Saída em formato JUnit/SARIF para anotar PRs no GitHub
- [ ] Imagem Docker e publicação no PyPI

---

## 📜 Licença

[MIT](LICENSE) © 2026 Mateus Fernandes
