"""Acesso ao banco SQLite (demandas.db) e criação automática do esquema."""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


def _base_dir() -> Path:
    # Empacotado com PyInstaller: dados ficam ao lado do .exe
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = _base_dir()
DB_PATH = BASE_DIR / "demandas.db"
ANEXOS_DIR = BASE_DIR / "anexos"
BACKUP_DIR = BASE_DIR / "backups"

SCHEMA = """
CREATE TABLE IF NOT EXISTS solicitantes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    setor TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    telefone TEXT NOT NULL DEFAULT '',
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS categorias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS demandas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    numero TEXT NOT NULL UNIQUE,
    titulo TEXT NOT NULL,
    solicitante_id INTEGER NOT NULL REFERENCES solicitantes(id),
    categoria_id INTEGER REFERENCES categorias(id),
    prioridade TEXT NOT NULL DEFAULT 'Média',
    descricao TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Aberto',
    aberta_em TEXT NOT NULL,
    analise_em TEXT,
    concluida_em TEXT,
    solucao TEXT,
    causa_raiz TEXT
);
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    demanda_id INTEGER NOT NULL REFERENCES demandas(id) ON DELETE CASCADE,
    tipo TEXT NOT NULL,            -- abertura | status | comentario | edicao | resolucao
    texto TEXT NOT NULL DEFAULT '',
    extra TEXT NOT NULL DEFAULT '',
    status_de TEXT,
    status_para TEXT,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS anexos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    demanda_id INTEGER NOT NULL REFERENCES demandas(id) ON DELETE CASCADE,
    evento_id INTEGER REFERENCES eventos(id) ON DELETE CASCADE,
    caminho TEXT NOT NULL,         -- relativo à pasta do programa
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS importados (
    hash TEXT PRIMARY KEY,         -- identifica uma mensagem do WhatsApp já tratada
    quando TEXT,                   -- data/hora da mensagem
    demanda_id INTEGER,            -- NULL = marcada como "já tratada" sem criar demanda
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS presenca (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    estado TEXT NOT NULL,          -- Em pausa | Visita externa | Offline (Ativo = nenhum registro aberto)
    inicio TEXT NOT NULL,
    fim TEXT                       -- NULL = status atual
);
CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY,
    valor TEXT
);
CREATE INDEX IF NOT EXISTS ix_dem_status ON demandas(status);
CREATE INDEX IF NOT EXISTS ix_dem_aberta ON demandas(aberta_em);
CREATE INDEX IF NOT EXISTS ix_ev_dem ON eventos(demanda_id);
CREATE INDEX IF NOT EXISTS ix_ax_dem ON anexos(demanda_id);
"""

CATEGORIAS_PADRAO = [
    "Erro no sistema", "Dúvida", "Acesso/Senha", "Melhoria", "Configuração",
]

_conn = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        inicializar()
    return _conn


def inicializar() -> None:
    """Abre o banco (criando-o se necessário) e garante o esquema."""
    global _conn
    if _conn is not None:
        return
    ANEXOS_DIR.mkdir(exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.executescript(SCHEMA)
    colunas = {r["name"] for r in c.execute("PRAGMA table_info(demandas)")}
    if "prazo_ate" not in colunas:  # migração: prazo estendido por notas de progresso
        c.execute("ALTER TABLE demandas ADD COLUMN prazo_ate TEXT")
    if "pai_id" not in colunas:  # subdemandas: demanda dependente de uma principal
        c.execute("ALTER TABLE demandas ADD COLUMN pai_id INTEGER")
    c.execute("CREATE INDEX IF NOT EXISTS ix_dem_pai ON demandas(pai_id)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_ax_ev ON anexos(evento_id)")
    if "prazo_marcado" not in colunas:  # quando o prazo foi estendido
        c.execute("ALTER TABLE demandas ADD COLUMN prazo_marcado TEXT")
        c.execute("UPDATE demandas SET prazo_marcado=(SELECT MAX(criado_em) FROM eventos e "
                  "WHERE e.demanda_id=demandas.id AND e.tipo='prazo') WHERE prazo_ate IS NOT NULL")
    if c.execute("SELECT COUNT(*) FROM categorias").fetchone()[0] == 0:
        c.executemany("INSERT INTO categorias(nome) VALUES (?)",
                      [(n,) for n in CATEGORIAS_PADRAO])
    c.commit()
    _conn = c


def fechar() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def proximo_numero(c=None) -> str:
    """Próximo número no formato DEM-AAAA-0001 (sequência reinicia a cada ano)."""
    c = c or conn()
    ano = datetime.now().year
    row = c.execute(
        "SELECT numero FROM demandas WHERE numero LIKE ? ORDER BY numero DESC LIMIT 1",
        (f"DEM-{ano}-%",),
    ).fetchone()
    seq = int(row["numero"].split("-")[-1]) + 1 if row else 1
    return f"DEM-{ano}-{seq:04d}"
