# Gestão de Demandas

Programa desktop para um analista de suporte registrar chamados, acompanhar o fluxo
(Aberto → Em análise → Concluído) e gerar indicadores, já que não há sistema de métricas.
Interface em português do Brasil, tema claro/escuro, dados 100% locais (SQLite).

## Como rodar

Requer Python 3.11 ou superior (testado no 3.14).

```powershell
cd gestao_demandas
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Na primeira execução são criados, ao lado do programa: `demandas.db` (banco),
`anexos/` (imagens, em `anexos/<id_demanda>/`), `backups/` e `erros.log` (só se houver erro).

## Estrutura

| Arquivo | Função |
|---|---|
| `main.py` | Janela principal, atalhos, tema, tratamento global de erros |
| `db.py` | Conexão SQLite e criação automática do esquema |
| `models.py` | Regras de negócio: cadastros, demandas, status, SLA |
| `metricas.py` | Cálculo dos indicadores do painel |
| `relatorios.py` | Excel (lista + métricas), PDF da demanda, backup `.zip` |
| `anexos.py` | Cópia das imagens para `anexos/<id>/` (o banco guarda só o caminho) |
| `telas/` | Interface: lista, kanban, dashboard, detalhe, cadastros, diálogos, widgets |

## Uso rápido

- **Ctrl+N** nova demanda · **Ctrl+F** busca · **F5** atualiza tudo.
- Ao criar/anotar/resolver, anexe imagens pelo botão ou cole um print com **Ctrl+V**
  (miniaturas clicáveis; "Remover" tira antes de salvar).
- Solicitante: digite para filtrar a lista; **+ Novo solicitante** cadastra ali mesmo.
- **Concluir** (no detalhe ou arrastando o cartão para "Concluído") abre a tela de Resolução obrigatória.
  Demandas concluídas podem ser **reabertas**.
- **Kanban**: arraste cartões entre as colunas; clique simples abre o detalhe.
  A coluna Concluído mostra os últimos 30 dias (todas continuam na lista).
- **Métricas**: filtro por período, gráficos e SLA. "Recebidas" considera a data de abertura;
  "Concluídas" considera a data de conclusão.
- **Subdemandas** (detalhe → "+ Subdemanda"): demandas dependentes de uma principal, cada uma com seu
  número, prazo e fluxo. A principal só pode ser concluída quando todas estiverem concluídas.
- **Checklist**: na descrição, use o botão "☐ Item de checklist" (Enter cria o próximo). No detalhe os
  itens viram caixas clicáveis; a lista e o Kanban mostram o progresso.
- **Meu status** (barra superior): *Ativo* e *Em pausa* contam o tempo normalmente; *Visita externa*
  e *Offline* param o tempo e o prazo das demandas. Métricas mostram o tempo em cada status.
  O status é manual e permanece o mesmo ao fechar e reabrir o programa.
- Nas Métricas, a opção "Contar checklist como subdemandas" soma cada item nas quantidades,
  rankings e volume (tempos médios e SLA continuam só com demandas).
- **Dias não trabalhados** (Configurações): sábado e domingo por padrão, mais feriados;
  não contam no tempo decorrido, no prazo nem nas métricas.
- **SLA** (Configurações): prazo em horas de dias trabalhados por prioridade (padrão: Urgente 4h, Alta 24h,
  Média 72h, Baixa 120h), contado da abertura. Alerta "perto de vencer" aos 75% do prazo (configurável).
- **PDF** (detalhe → Gerar PDF): pergunta se inclui notas internas; por padrão elas ficam de fora.
- **Backup**: botão "Backup" cria `backups/backup_demandas_AAAA-MM-DD_HHMMSS.zip` com banco e anexos.
  Para restaurar, descompacte o zip sobre a pasta do programa (com o programa fechado).

## Gerar o executável (PyInstaller)

```powershell
pip install pyinstaller
pyinstaller --noconfirm --onedir --windowed --name GestaoDemandas ^
  --collect-all ttkbootstrap --hidden-import PIL._tkinter_finder main.py
```

O resultado fica em `dist\GestaoDemandas\GestaoDemandas.exe`. Distribua a pasta inteira.
O banco, os anexos e os backups são criados ao lado do `.exe`, então mantenha a pasta em um
local com permissão de escrita (por exemplo `C:\GestaoDemandas`, não `Program Files`).

Para um único arquivo, troque `--onedir` por `--onefile` (a abertura fica um pouco mais lenta;
os dados continuam sendo gravados ao lado do `.exe`).
