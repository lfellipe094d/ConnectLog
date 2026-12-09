import os, sys, re, math, json, hmac, secrets, socket, sqlite3, tempfile, threading, time, urllib.parse, urllib.request, datetime as dt
from pathlib import Path
from functools import wraps
from flask import Flask, request, jsonify, session, g, redirect, send_from_directory, send_file, Response
from werkzeug.security import generate_password_hash, check_password_hash

def _carregar_env():
    """Lê o .env (ao lado do .exe, na pasta atual ou do main.py). Variáveis do sistema têm prioridade."""
    pastas = [Path.cwd(), Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        pastas.insert(0, Path(sys.executable).resolve().parent)
    for p in pastas:
        a = p / ".env"
        if a.is_file():
            for l in a.read_text(encoding="utf-8").splitlines():
                l = l.strip()
                if l and not l.startswith("#") and "=" in l:
                    k, v = l.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            break

_carregar_env()
VERSAO = "1.0"
EMPRESA_NOME = os.getenv("EMPRESA_NOME", "")
CENTRAL_URL = os.getenv("CENTRAL_URL", "").rstrip("/")
CHAVE_ACESSO = os.getenv("CHAVE_ACESSO", "")
URL_PUBLICA = os.getenv("URL_PUBLICA", "").rstrip("/")
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # onde ficam index.html, sw.js, ícones
# Como .exe: dados na pasta "dados" ao lado do programa. Em servidor: DATA_DIR (disco persistente).
DATA_DIR = Path(os.getenv("DATA_DIR") or (Path(sys.executable).resolve().parent / "dados"
                                          if getattr(sys, "frozen", False) else ".")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB = str(DATA_DIR / "connectlog.db")
BACKUP_DIR = DATA_DIR / "backups"

def _chave_secreta():
    """SECRET_KEY do ambiente; senão uma chave gerada uma vez e guardada em DATA_DIR (logins sobrevivem a reinícios)."""
    if os.getenv("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    f = DATA_DIR / ".secret"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(48))
    return f.read_text().strip()

app = Flask(__name__, static_folder=None)
app.secret_key = _chave_secreta()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
DEPOSITO = (float(os.environ.get("DEPOSITO_LAT", -23.5505)), float(os.environ.get("DEPOSITO_LNG", -46.6333)))
LIMITE_VEL = float(os.environ.get("LIMITE_VELOCIDADE", 80))   # km/h
DESVIO_KM = float(os.environ.get("DESVIO_KM", 5))             # distância máx. do corredor da rota
PARADA_MIN = float(os.environ.get("PARADA_MIN", 10))          # minutos parado para contar como parada
DEVICE_KEY = os.environ.get("DEVICE_KEY", "")                 # chave dos rastreadores GPS
PADROES = {'deposito_lat': DEPOSITO[0], 'deposito_lng': DEPOSITO[1], 'limite_vel': LIMITE_VEL, 'desvio_km': DESVIO_KM, 'parada_min': PARADA_MIN}
FMT = "%Y-%m-%d %H:%M:%S"
PERFIS = ("admin", "operador", "financeiro", "motorista")
DESPESAS = ("combustivel", "manutencao", "pedagio", "salario", "seguro", "outros")

# Cadastros genéricos (colunas fixas = seguro contra SQL injection). A 1ª coluna é obrigatória.
ENT = {
    "transportadoras": ["nome", "cnpj", "telefone", "email"],
    "clientes": ["nome", "documento", "telefone", "endereco", "lat", "lng"],
    "veiculos": ["placa", "modelo", "tipo", "capacidade_kg", "km", "venc_documento", "transportadora_id", "status"],
    "motoristas": ["nome", "cnh", "categoria", "validade_cnh", "telefone", "status"],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios(id INTEGER PRIMARY KEY, login TEXT UNIQUE, senha TEXT, perfil TEXT);
CREATE TABLE IF NOT EXISTS transportadoras(id INTEGER PRIMARY KEY, nome TEXT, cnpj TEXT UNIQUE, telefone TEXT, email TEXT);
CREATE TABLE IF NOT EXISTS clientes(id INTEGER PRIMARY KEY, nome TEXT, documento TEXT, telefone TEXT, endereco TEXT, lat REAL, lng REAL);
CREATE TABLE IF NOT EXISTS veiculos(id INTEGER PRIMARY KEY, placa TEXT UNIQUE, modelo TEXT, tipo TEXT, capacidade_kg REAL,
  km REAL, venc_documento TEXT, transportadora_id INT, status TEXT DEFAULT 'disponivel');
CREATE TABLE IF NOT EXISTS motoristas(id INTEGER PRIMARY KEY, nome TEXT, cnh TEXT UNIQUE, categoria TEXT, validade_cnh TEXT,
  telefone TEXT, status TEXT DEFAULT 'ativo');
CREATE TABLE IF NOT EXISTS operacoes(id INTEGER PRIMARY KEY, tipo TEXT, cliente_id INT, endereco TEXT, lat REAL, lng REAL, data TEXT,
  veiculo_id INT, motorista_id INT, carga TEXT, peso_kg REAL, valor_frete REAL, status TEXT DEFAULT 'pendente',
  ordem INT DEFAULT 0, documento TEXT, criado_por TEXT);
CREATE TABLE IF NOT EXISTS operacao_hist(id INTEGER PRIMARY KEY, operacao_id INT, status TEXT, obs TEXT, usuario TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS posicoes(id INTEGER PRIMARY KEY, veiculo_id INT, lat REAL, lng REAL, velocidade REAL, ts TEXT);
CREATE INDEX IF NOT EXISTS ix_pos ON posicoes(veiculo_id, ts);
CREATE TABLE IF NOT EXISTS alertas(id INTEGER PRIMARY KEY, veiculo_id INT, tipo TEXT, mensagem TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS config(chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS despesas(id INTEGER PRIMARY KEY, veiculo_id INT, tipo TEXT, descricao TEXT, valor REAL, data TEXT, criado_por TEXT);
"""

# ---------- Utilidades ----------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB, timeout=15)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()

def init_db():
    c = sqlite3.connect(DB)
    c.execute("PRAGMA journal_mode=WAL")  # leituras e escritas simultâneas
    c.executescript(SCHEMA)
    for t, col, tipo in (("usuarios", "nome", "TEXT"), ("usuarios", "motorista_id", "INT"),
                         ("operacoes", "pago", "INT DEFAULT 0"), ("operacoes", "data_pagamento", "TEXT")):
        if col not in {r[1] for r in c.execute(f"PRAGMA table_info({t})")}:
            c.execute(f"ALTER TABLE {t} ADD COLUMN {col} {tipo}")
    c.commit(); c.close()

def erro(msg, code=400):
    return jsonify(erro=msg), code

def auth(*perfis):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if "uid" not in session:
                return erro("Faça login", 401)
            if suspenso():
                return erro("Assinatura suspensa. Procure o suporte.", 403)
            if perfis and session["perfil"] not in perfis:
                return erro("Sem permissão", 403)
            return f(*a, **k)
        return w
    return deco

def suspenso():
    r = db().execute("SELECT valor FROM config WHERE chave='suspenso'").fetchone()
    return bool(r and r[0] == "1")

def cfg(k):
    """Configuração editável na tela (tabela config); se não houver, vale o padrão do .env."""
    r = db().execute("SELECT valor FROM config WHERE chave=?", (k,)).fetchone()
    try:
        return float(r[0]) if r else PADROES[k]
    except (TypeError, ValueError):
        return PADROES[k]

def deposito():
    return (cfg('deposito_lat'), cfg('deposito_lng'))

def rows(q, p=()):
    return [dict(r) for r in db().execute(q, p).fetchall()]

def vazio(v):
    return None if v in ("", None) else v

def inserir(tabela, dados):
    dados = {k: v for k, v in dados.items() if v is not None}
    cur = db().execute(f"INSERT INTO {tabela}({','.join(dados)}) VALUES({','.join('?' * len(dados))})", list(dados.values()))
    return cur.lastrowid

def agora():
    return dt.datetime.now().strftime(FMT)

def hoje():
    return dt.date.today().isoformat()

def hist(oid, status, obs=""):
    db().execute("INSERT INTO operacao_hist(operacao_id,status,obs,usuario,data) VALUES(?,?,?,?,?)",
                 (oid, status, obs, session["login"], agora()))

def haversine(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))

def dist_segmento(p, a, b):
    """Distância (km) do ponto p ao segmento a-b (projeção plana, ok para trechos urbanos/regionais)."""
    kx, ky = 111.32 * math.cos(math.radians(p[0])), 110.57
    ax, ay = (a[1] - p[1]) * kx, (a[0] - p[0]) * ky
    bx, by = (b[1] - p[1]) * kx, (b[0] - p[0]) * ky
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    t = 0 if l2 == 0 else max(0, min(1, -(ax * dx + ay * dy) / l2))
    return math.hypot(ax + t * dx, ay + t * dy)

# ---------- Autenticação e usuários ----------
def info():
    return dict(login=session["login"], nome=session.get("nome") or session["login"], perfil=session["perfil"],
                motorista_id=session.get("motorista_id"), deposito=deposito(), limite=cfg('limite_vel'))

@app.get("/api/status")
def status_sistema():
    return jsonify(primeiro_acesso=not db().execute("SELECT 1 FROM usuarios").fetchone(),
                   empresa=EMPRESA_NOME, versao=VERSAO, suspenso=suspenso())

@app.post("/api/primeiro-acesso")
def primeiro_acesso():
    """Cria o administrador na primeira vez (não existe usuário/senha padrão)."""
    j = request.json or {}
    login_, senha = (j.get("login") or "").strip().lower(), j.get("senha") or ""
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", login_) or len(senha) < 6:
        return erro("Login com 3 a 30 letras/números (. _ -) e senha com no mínimo 6 caracteres")
    d = db()
    d.execute("BEGIN IMMEDIATE")  # evita dois primeiros acessos simultâneos
    if d.execute("SELECT 1 FROM usuarios").fetchone():
        d.rollback()
        return erro("O sistema já foi configurado", 409)
    nome = (j.get("nome") or "").strip() or login_
    uid = inserir("usuarios", dict(login=login_, senha=generate_password_hash(senha), perfil="admin", nome=nome))
    d.commit()
    session.update(uid=uid, login=login_, perfil="admin", nome=nome)
    return jsonify(info())

@app.post("/api/login")
def login():
    if suspenso():
        return erro("Assinatura suspensa. Procure o suporte.", 403)
    j = request.json or {}
    u = db().execute("SELECT * FROM usuarios WHERE login=?", (j.get("login"),)).fetchone()
    if not u or not check_password_hash(u["senha"], j.get("senha", "")):
        return erro("Login ou senha inválidos", 401)
    session.update(uid=u["id"], login=u["login"], perfil=u["perfil"], nome=u["nome"] or u["login"], motorista_id=u["motorista_id"])
    return jsonify(info())

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)

@app.get("/api/me")
@auth()
def me():
    return jsonify(info())

@app.get("/api/usuarios")
@auth("admin")
def usuarios():
    return jsonify(rows("""SELECT u.id,u.login,u.nome,u.perfil,u.motorista_id,m.nome motorista FROM usuarios u
        LEFT JOIN motoristas m ON m.id=u.motorista_id ORDER BY u.login"""))

@app.post("/api/usuarios")
@auth("admin")
def novo_usuario():
    j = request.json or {}
    login_, mid = (j.get("login") or "").strip().lower(), vazio(j.get("motorista_id"))
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", login_) or len(j.get("senha", "")) < 6 or j.get("perfil") not in PERFIS:
        return erro("Informe login (3 a 30 letras/números), senha (mín. 6 caracteres) e perfil válido")
    if j["perfil"] == "motorista" and not db().execute("SELECT 1 FROM motoristas WHERE id=?", (mid,)).fetchone():
        return erro("Para o perfil motorista, escolha o motorista cadastrado")
    try:
        inserir("usuarios", dict(login=login_, senha=generate_password_hash(j["senha"]), perfil=j["perfil"],
                                 nome=vazio(j.get("nome")), motorista_id=mid if j["perfil"] == "motorista" else None))
        db().commit()
    except sqlite3.IntegrityError:
        return erro("Login já existe", 409)
    return jsonify(ok=True)

@app.post("/api/usuarios/<int:uid>/senha")
@auth("admin")
def redefinir_senha(uid):
    nova = (request.json or {}).get("nova", "")
    if len(nova) < 6:
        return erro("A senha precisa ter no mínimo 6 caracteres")
    cur = db().execute("UPDATE usuarios SET senha=? WHERE id=?", (generate_password_hash(nova), uid))
    db().commit()
    return jsonify(ok=True) if cur.rowcount else erro("Usuário não encontrado", 404)

@app.post("/api/minha-senha")
@auth()
def minha_senha():
    j = request.json or {}
    u = db().execute("SELECT * FROM usuarios WHERE id=?", (session["uid"],)).fetchone()
    if not check_password_hash(u["senha"], j.get("atual", "")):
        return erro("Senha atual incorreta", 403)
    if len(j.get("nova", "")) < 6:
        return erro("A nova senha precisa ter no mínimo 6 caracteres")
    db().execute("UPDATE usuarios SET senha=? WHERE id=?", (generate_password_hash(j["nova"]), u["id"]))
    db().commit()
    return jsonify(ok=True)

# ---------- Cadastros: transportadoras, clientes, veículos, motoristas ----------
@app.get("/api/cad/<ent>")
@auth("admin", "operador", "financeiro")
def listar(ent):
    if ent not in ENT:
        return erro("Cadastro inválido", 404)
    return jsonify(rows(f"SELECT * FROM {ent} ORDER BY id DESC"))

@app.post("/api/cad/<ent>")
@auth("admin", "operador")
def criar(ent):
    cols = ENT.get(ent)
    if not cols:
        return erro("Cadastro inválido", 404)
    j = request.json or {}
    dados = {c: vazio(j.get(c)) for c in cols}
    if dados[cols[0]] is None:
        return erro(f"Campo obrigatório: {cols[0]}")
    try:
        rid = inserir(ent, dados)
        db().commit()
    except sqlite3.IntegrityError:
        return erro("Registro duplicado (placa, CNH ou CNPJ já cadastrado)", 409)
    return jsonify(id=rid)

@app.put("/api/cad/<ent>/<int:rid>")
@auth("admin", "operador")
def editar(ent, rid):
    cols = ENT.get(ent)
    if not cols:
        return erro("Cadastro inválido", 404)
    atual = db().execute(f"SELECT * FROM {ent} WHERE id=?", (rid,)).fetchone()
    if not atual:
        return erro("Registro não encontrado", 404)
    j = request.json or {}
    if ent == "veiculos" and (atual["status"] == "em_viagem" or j.get("status") not in ("disponivel", "manutencao")):
        j.pop("status", None)  # o status em_viagem é controlado pelas operações
    campos = {c: vazio(j[c]) for c in cols if c in j}
    if not campos or campos.get(cols[0], "x") is None:
        return erro(f"Campo obrigatório: {cols[0]}")
    try:
        db().execute(f"UPDATE {ent} SET {','.join(c + '=?' for c in campos)} WHERE id=?", [*campos.values(), rid])
        db().commit()
    except sqlite3.IntegrityError:
        return erro("Registro duplicado (placa, CNH ou CNPJ já cadastrado)", 409)
    return jsonify(ok=True)

@app.get("/api/geocode")
@auth("admin", "operador", "financeiro")
def geocode():
    """Coordenadas pelo endereço (OpenStreetMap/Nominatim). Exige internet no servidor."""
    try:
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"q": request.args.get("q", ""), "format": "json", "limit": 1})
        req = urllib.request.Request(url, headers={"User-Agent": "connectlog/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            d = json.load(r)
    except Exception:
        return erro("Busca indisponível. Informe latitude e longitude manualmente.", 502)
    if not d:
        return erro("Endereço não encontrado. Inclua cidade e estado.", 404)
    return jsonify(lat=float(d[0]["lat"]), lng=float(d[0]["lon"]))

@app.get("/api/vencimentos")
@auth("admin", "operador", "financeiro")
def vencimentos():
    return jsonify(vencimentos_lista())

def vencimentos_lista():
    lim = (dt.date.today() + dt.timedelta(days=30)).isoformat()
    a = rows("SELECT 'CNH' tipo, nome item, validade_cnh venc FROM motoristas WHERE validade_cnh IS NOT NULL AND validade_cnh<=?", (lim,))
    b = rows("SELECT 'Documento do veículo' tipo, placa item, venc_documento venc FROM veiculos WHERE venc_documento IS NOT NULL AND venc_documento<=?", (lim,))
    return sorted(a + b, key=lambda x: x["venc"])

# ---------- Operações: coletas e entregas ----------
OPS_COLS = ["tipo", "cliente_id", "endereco", "lat", "lng", "data", "veiculo_id", "motorista_id", "carga", "peso_kg", "valor_frete"]
TRANS = {"pendente": ("em_rota", "cancelada"), "em_rota": ("concluida", "cancelada")}
OPS_SQL = """SELECT o.*, c.nome cliente, v.placa, m.nome motorista FROM operacoes o
  LEFT JOIN clientes c ON c.id=o.cliente_id LEFT JOIN veiculos v ON v.id=o.veiculo_id
  LEFT JOIN motoristas m ON m.id=o.motorista_id"""

@app.get("/api/operacoes")
@auth()
def operacoes():
    a = request.args
    return jsonify(rows(OPS_SQL + """ WHERE (?1 IS NULL OR o.data=?1) AND (?2 IS NULL OR o.tipo=?2) AND (?3 IS NULL OR o.status=?3)
        AND (?4 IS NULL OR o.data>=?4) AND (?5 IS NULL OR o.data<=?5) AND (?6 IS NULL OR o.motorista_id=?6)
        ORDER BY o.data DESC, o.ordem, o.id DESC""", (a.get("data") or None, a.get("tipo") or None, a.get("status") or None,
        a.get("de") or None, a.get("ate") or None, session.get("motorista_id") if session["perfil"] == "motorista" else None)))

@app.post("/api/operacoes")
@auth("admin", "operador")
def nova_op():
    j = request.json or {}
    v = {c: vazio(j.get(c)) for c in OPS_COLS}
    if v["tipo"] not in ("coleta", "entrega"):
        return erro("Tipo deve ser coleta ou entrega")
    if not v["endereco"] or not v["data"]:
        return erro("Informe endereço e data")
    v["criado_por"] = session["login"]
    oid = inserir("operacoes", v)
    hist(oid, "pendente", "Operação criada")
    db().commit()
    return jsonify(id=oid)

def validar_saida(o):
    d = db()
    if not o["veiculo_id"] or not o["motorista_id"]:
        raise ValueError("Defina veículo e motorista antes de iniciar")
    v = d.execute("SELECT * FROM veiculos WHERE id=?", (o["veiculo_id"],)).fetchone()
    m = d.execute("SELECT * FROM motoristas WHERE id=?", (o["motorista_id"],)).fetchone()
    if not v or not m:
        raise ValueError("Veículo ou motorista não encontrado")
    if v["status"] == "manutencao":
        raise ValueError(f"Veículo {v['placa']} está em manutenção")
    if m["status"] != "ativo":
        raise ValueError(f"Motorista {m['nome']} está inativo")
    if m["validade_cnh"] and m["validade_cnh"] < hoje():
        raise ValueError(f"CNH de {m['nome']} vencida")
    if any(x["motorista_id"] != o["motorista_id"] for x in
           rows("SELECT DISTINCT motorista_id FROM operacoes WHERE veiculo_id=? AND status='em_rota' AND id!=?", (v["id"], o["id"]))):
        raise ValueError("Veículo já está em rota com outro motorista")
    if any(x["veiculo_id"] != v["id"] for x in
           rows("SELECT DISTINCT veiculo_id FROM operacoes WHERE motorista_id=? AND status='em_rota' AND id!=?", (m["id"], o["id"]))):
        raise ValueError("Motorista já está em rota com outro veículo")
    carga = d.execute("SELECT COALESCE(SUM(peso_kg),0) FROM operacoes WHERE veiculo_id=? AND status='em_rota' AND id!=?",
                      (v["id"], o["id"])).fetchone()[0] + (o["peso_kg"] or 0)
    if v["capacidade_kg"] and carga > v["capacidade_kg"]:
        raise ValueError(f"Carga ({carga:g} kg) acima da capacidade do veículo ({v['capacidade_kg']:g} kg)")

def sync_veiculo(vid):
    ativo = db().execute("SELECT 1 FROM operacoes WHERE veiculo_id=? AND status='em_rota'", (vid,)).fetchone()
    db().execute("UPDATE veiculos SET status=? WHERE id=? AND status!='manutencao'", ("em_viagem" if ativo else "disponivel", vid))

@app.post("/api/operacoes/<int:oid>/status")
@auth("admin", "operador", "motorista")
def status_op(oid):
    j = request.json or {}
    novo, d = j.get("status"), db()
    o = d.execute("SELECT * FROM operacoes WHERE id=?", (oid,)).fetchone()
    if not o:
        return erro("Operação não encontrada", 404)
    if session["perfil"] == "motorista" and (o["motorista_id"] != session.get("motorista_id") or novo not in ("em_rota", "concluida")):
        return erro("Você só pode iniciar e concluir as suas próprias entregas", 403)
    if novo not in TRANS.get(o["status"], ()):
        return erro(f"Não é possível passar de {o['status']} para {novo}", 409)
    try:
        if novo == "em_rota":
            validar_saida(o)
        d.execute("UPDATE operacoes SET status=? WHERE id=?", (novo, oid))
        if o["veiculo_id"]:
            sync_veiculo(o["veiculo_id"])
        hist(oid, novo, j.get("obs") or "")
        d.commit()
    except ValueError as e:
        d.rollback()
        return erro(str(e), 409)
    return jsonify(ok=True)

@app.get("/api/config")
@auth("admin")
def ler_config():
    return jsonify({k: cfg(k) for k in PADROES})

@app.post("/api/config")
@auth("admin")
def gravar_config():
    j, faixa = request.json or {}, {"deposito_lat": (-90, 90), "deposito_lng": (-180, 180), "limite_vel": (10, 200),
                                    "desvio_km": (0.5, 100), "parada_min": (1, 240)}
    for k, (lo, hi) in faixa.items():
        if k in j:
            try:
                v = float(j[k])
            except (TypeError, ValueError):
                return erro(f"Valor inválido em {k}")
            if not lo <= v <= hi:
                return erro(f"{k} deve estar entre {lo:g} e {hi:g}")
            db().execute("INSERT INTO config(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (k, str(v)))
    db().commit()
    return jsonify({k: cfg(k) for k in PADROES})

@app.get("/api/receber")
@auth("admin", "financeiro")
def receber():
    return jsonify(rows(OPS_SQL + " WHERE o.status='concluida' AND COALESCE(o.pago,0)=0 AND COALESCE(o.valor_frete,0)>0 ORDER BY o.data"))

@app.post("/api/operacoes/<int:oid>/pagar")
@auth("admin", "financeiro")
def pagar(oid):
    cur = db().execute("UPDATE operacoes SET pago=1, data_pagamento=? WHERE id=? AND status='concluida'", (hoje(), oid))
    if cur.rowcount:
        hist(oid, "concluida", "Frete recebido")
    db().commit()
    return jsonify(ok=True) if cur.rowcount else erro("Só é possível dar baixa em operação concluída", 409)

@app.get("/api/operacoes/<int:oid>/historico")
@auth("admin", "operador", "financeiro")
def historico(oid):
    return jsonify(rows("SELECT * FROM operacao_hist WHERE operacao_id=? ORDER BY id", (oid,)))

@app.post("/api/operacoes/<int:oid>/documento")
@auth("admin", "operador")
def documento(oid):
    """Emite o número do documento de transporte (documento interno, não é CT-e/DACTE)."""
    o = db().execute("""SELECT o.*, c.nome cliente, c.documento cliente_doc, v.placa, v.modelo, m.nome motorista, m.cnh,
        t.nome transportadora, t.cnpj transportadora_cnpj FROM operacoes o
        LEFT JOIN clientes c ON c.id=o.cliente_id LEFT JOIN veiculos v ON v.id=o.veiculo_id
        LEFT JOIN motoristas m ON m.id=o.motorista_id LEFT JOIN transportadoras t ON t.id=v.transportadora_id
        WHERE o.id=?""", (oid,)).fetchone()
    if not o:
        return erro("Operação não encontrada", 404)
    o = dict(o)
    if not o["documento"]:
        o["documento"] = f"CTL-{dt.date.today().year}-{oid:06d}"
        db().execute("UPDATE operacoes SET documento=? WHERE id=?", (o["documento"], oid))
        hist(oid, o["status"], f"Documento {o['documento']} emitido")
        db().commit()
    return jsonify(o)

# ---------- Rotas ----------
@app.post("/api/rotas/otimizar")
@auth("admin", "operador")
def otimizar():
    """Vizinho mais próximo a partir do depósito; paradas sem coordenadas vão ao final."""
    j = request.json or {}
    if not j.get("data") or not j.get("motorista_id"):
        return erro("Informe data e motorista")
    es = rows(OPS_SQL + " WHERE o.data=? AND o.motorista_id=? AND o.status IN('pendente','em_rota')", (j["data"], j["motorista_id"]))
    com = [e for e in es if e["lat"] is not None and e["lng"] is not None]
    sem = [e for e in es if e["lat"] is None or e["lng"] is None]
    atual, ordem, km = deposito(), [], 0.0
    while com:
        prox = min(com, key=lambda e: haversine(atual, (e["lat"], e["lng"])))
        com.remove(prox)
        km += haversine(atual, (prox["lat"], prox["lng"]))
        ordem.append(prox)
        atual = (prox["lat"], prox["lng"])
    if ordem:
        km += haversine(atual, deposito())
    ordem += sem
    for n, e in enumerate(ordem, 1):
        e["ordem"] = n
        db().execute("UPDATE operacoes SET ordem=? WHERE id=?", (n, e["id"]))
    db().commit()
    ponto = lambda e: f'{e["lat"]},{e["lng"]}' if e["lat"] is not None else e["endereco"]
    link = None
    if ordem:
        q = {"api": 1, "origin": f"{deposito()[0]},{deposito()[1]}", "destination": ponto(ordem[-1]), "travelmode": "driving"}
        if len(ordem) > 1:
            q["waypoints"] = "|".join(ponto(e) for e in ordem[:-1])
        link = "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(q)
    return jsonify(rota=ordem, mapa=link, distancia_km=round(km, 1))

# ---------- Rastreamento ----------
def dispositivo_ok():
    k = request.headers.get("X-Device-Key", "")
    return bool(DEVICE_KEY) and hmac.compare_digest(k, DEVICE_KEY)

def alerta(vid, tipo, msg, ts):
    lim = (dt.datetime.strptime(ts, FMT) - dt.timedelta(minutes=5)).strftime(FMT)
    if db().execute("SELECT 1 FROM alertas WHERE veiculo_id=? AND tipo=? AND data>=?", (vid, tipo, lim)).fetchone():
        return  # evita alertas repetidos em sequência
    db().execute("INSERT INTO alertas(veiculo_id,tipo,mensagem,data) VALUES(?,?,?,?)", (vid, tipo, msg, ts))

@app.post("/api/rastreio/posicao")
def posicao():
    """Recebe posição de rastreador (header X-Device-Key) ou de usuário logado."""
    if "uid" not in session and not dispositivo_ok():
        return erro("Não autorizado", 401)
    j = request.json or {}
    try:
        vid, lat, lng = int(j["veiculo_id"]), float(j["lat"]), float(j["lng"])
        vel = float(j.get("velocidade") or 0)
    except (KeyError, TypeError, ValueError):
        return erro("Informe veiculo_id, lat, lng e velocidade (números)")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or vel < 0:
        return erro("Coordenadas ou velocidade inválidas")
    v = db().execute("SELECT placa FROM veiculos WHERE id=?", (vid,)).fetchone()
    if not v:
        return erro("Veículo não encontrado", 404)
    if session.get("perfil") == "motorista" and not db().execute(
            "SELECT 1 FROM operacoes WHERE motorista_id=? AND veiculo_id=? AND status IN('pendente','em_rota')",
            (session.get("motorista_id"), vid)).fetchone():
        return erro("Você só pode enviar a posição do veículo das suas entregas", 403)
    ts = agora()
    if j.get("ts"):
        try:
            d = dt.datetime.fromisoformat(str(j["ts"]).replace("Z", "+00:00"))
            ts = (d.astimezone().replace(tzinfo=None) if d.tzinfo else d).strftime(FMT)
        except ValueError:
            return erro("ts inválido (use formato ISO 8601)")
    db().execute("INSERT INTO posicoes(veiculo_id,lat,lng,velocidade,ts) VALUES(?,?,?,?,?)", (vid, lat, lng, vel, ts))
    if vel > cfg('limite_vel'):
        alerta(vid, "excesso_velocidade", f"{v['placa']} a {vel:g} km/h (limite {cfg('limite_vel'):g})", ts)
    ativas = rows("SELECT lat,lng FROM operacoes WHERE veiculo_id=? AND status='em_rota' AND lat IS NOT NULL AND lng IS NOT NULL", (vid,))
    if ativas:
        dmin = min(dist_segmento((lat, lng), deposito(), (o["lat"], o["lng"])) for o in ativas)
        if dmin > cfg('desvio_km'):
            alerta(vid, "desvio_rota", f"{v['placa']} a {dmin:.1f} km da rota prevista (limite {cfg('desvio_km'):g} km)", ts)
    db().commit()
    return jsonify(ok=True)

@app.get("/api/rastreio/frota")
@auth("admin", "operador", "financeiro")
def frota():
    return jsonify(rows("""SELECT v.id, v.placa, v.modelo, v.status, p.lat, p.lng, p.velocidade, p.ts FROM veiculos v
        LEFT JOIN posicoes p ON p.id=(SELECT MAX(id) FROM posicoes WHERE veiculo_id=v.id) ORDER BY v.placa"""))

@app.get("/api/rastreio/<int:vid>/trajeto")
@auth("admin", "operador", "financeiro")
def trajeto(vid):
    data = request.args.get("data") or hoje()
    pts = rows("SELECT lat,lng,velocidade,ts FROM posicoes WHERE veiculo_id=? AND substr(ts,1,10)=? ORDER BY ts, id", (vid, data))
    paradas, km, ini = [], 0.0, None

    def fecha(a, b):
        mins = (dt.datetime.strptime(pts[b]["ts"], FMT) - dt.datetime.strptime(pts[a]["ts"], FMT)).total_seconds() / 60
        if mins >= cfg('parada_min'):
            paradas.append(dict(lat=pts[a]["lat"], lng=pts[a]["lng"], inicio=pts[a]["ts"], fim=pts[b]["ts"], minutos=round(mins)))

    for i, p in enumerate(pts):
        if i:
            km += haversine((pts[i - 1]["lat"], pts[i - 1]["lng"]), (p["lat"], p["lng"]))
        if p["velocidade"] <= 3:
            ini = i if ini is None else ini
            if i == len(pts) - 1:
                fecha(ini, i)
        elif ini is not None:
            fecha(ini, i - 1)
            ini = None
    return jsonify(pontos=pts, paradas=paradas, distancia_km=round(km, 1),
                   vel_max=max((p["velocidade"] for p in pts), default=0))

@app.get("/api/alertas")
@auth("admin", "operador", "financeiro")
def alertas():
    return jsonify(rows("SELECT a.*, v.placa FROM alertas a LEFT JOIN veiculos v ON v.id=a.veiculo_id ORDER BY a.id DESC LIMIT 30"))

# ---------- Financeiro ----------
@app.get("/api/despesas")
@auth("admin", "financeiro")
def despesas():
    mes = request.args.get("mes") or hoje()[:7]
    return jsonify(rows("""SELECT d.*, v.placa FROM despesas d LEFT JOIN veiculos v ON v.id=d.veiculo_id
        WHERE substr(d.data,1,7)=? ORDER BY d.data DESC, d.id DESC""", (mes,)))

@app.post("/api/despesas")
@auth("admin", "financeiro")
def nova_despesa():
    j = request.json or {}
    try:
        valor = float(j["valor"])
    except (KeyError, TypeError, ValueError):
        return erro("Informe um valor numérico")
    if valor <= 0 or j.get("tipo") not in DESPESAS:
        return erro("Informe valor maior que zero e um tipo válido")
    inserir("despesas", dict(veiculo_id=vazio(j.get("veiculo_id")), tipo=j["tipo"], descricao=vazio(j.get("descricao")),
                             valor=valor, data=j.get("data") or hoje(), criado_por=session["login"]))
    db().commit()
    return jsonify(ok=True)

@app.get("/api/financeiro/resumo")
@auth("admin", "financeiro")
def resumo():
    mes = request.args.get("mes") or hoje()[:7]
    receita = db().execute("SELECT COALESCE(SUM(valor_frete),0) FROM operacoes WHERE status='concluida' AND substr(data,1,7)=?", (mes,)).fetchone()[0]
    por_tipo = rows("SELECT tipo, COALESCE(SUM(valor),0) total FROM despesas WHERE substr(data,1,7)=? GROUP BY tipo ORDER BY total DESC", (mes,))
    despesa = sum(t["total"] for t in por_tipo)
    por_veiculo = rows("""SELECT v.placa,
        COALESCE((SELECT SUM(valor_frete) FROM operacoes WHERE veiculo_id=v.id AND status='concluida' AND substr(data,1,7)=?1),0) receita,
        COALESCE((SELECT SUM(valor) FROM despesas WHERE veiculo_id=v.id AND substr(data,1,7)=?1),0) despesa
        FROM veiculos v ORDER BY v.placa""", (mes,))
    for x in por_veiculo:
        x["lucro"] = x["receita"] - x["despesa"]
    a_receber = db().execute("SELECT COALESCE(SUM(valor_frete),0) FROM operacoes WHERE status='concluida' AND COALESCE(pago,0)=0").fetchone()[0]
    return jsonify(a_receber=a_receber, mes=mes, receita=receita, despesa=despesa, lucro=receita - despesa, por_tipo=por_tipo, por_veiculo=por_veiculo)

# ---------- Painel ----------
@app.get("/api/painel")
@auth("admin", "operador", "financeiro")
def painel():
    lim = (dt.datetime.now() - dt.timedelta(hours=24)).strftime(FMT)
    return jsonify(
        ops=rows("SELECT status, COUNT(*) n FROM operacoes WHERE data=? GROUP BY status", (hoje(),)),
        frota=rows("SELECT status, COUNT(*) n FROM veiculos GROUP BY status"),
        alertas=db().execute("SELECT COUNT(*) FROM alertas WHERE data>=?", (lim,)).fetchone()[0],
        vencimentos=vencimentos_lista(),
        por_dia=rows("SELECT data, COUNT(*) n, COALESCE(SUM(valor_frete),0) total FROM operacoes WHERE data>=? AND status!='cancelada' GROUP BY data",
                     ((dt.date.today() - dt.timedelta(days=6)).isoformat(),)),
        pendentes_total=db().execute("SELECT COUNT(*) FROM operacoes WHERE status='pendente'").fetchone()[0],
        a_receber=db().execute("SELECT COUNT(*) FROM operacoes WHERE status='concluida' AND COALESCE(pago,0)=0 AND COALESCE(valor_frete,0)>0").fetchone()[0])

# ---------- Saúde e suporte (usados pelo ConnectLog Central) ----------
@app.get("/ir")
@app.get("/ir/<ident>")
def ir_servidor(ident=""):
    """O link /ir/<empresa> encaminha ao Central, que direciona à empresa. Sem CENTRAL_URL, abre o sistema."""
    if CENTRAL_URL and ident:
        return redirect(f"{CENTRAL_URL}/ir/{urllib.parse.quote(ident, safe='')}", 307)
    return redirect("/", 307)

@app.get("/saude")
def saude():
    try:
        db().execute("SELECT 1")
    except Exception:
        return erro("Banco de dados indisponível.", 503)
    return jsonify(status="ok", versao=VERSAO, empresa=EMPRESA_NOME, suspenso=suspenso())

def exige_suporte():
    esperado = os.getenv("SUPORTE_TOKEN")
    if not esperado:
        return erro("Não encontrado", 404)
    if not hmac.compare_digest(request.headers.get("X-Suporte-Token", "").encode(), esperado.encode()):
        return erro("Token de suporte inválido.", 403)

@app.get("/api/v1/suporte/resumo")
def suporte_resumo():
    if (r := exige_suporte()):
        return r
    n = lambda t: db().execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    ult = db().execute("SELECT MAX(ts) FROM posicoes").fetchone()[0]
    return jsonify(versao=VERSAO, empresa=EMPRESA_NOME, suspenso=suspenso(), usuarios=n("usuarios"), veiculos=n("veiculos"),
                   motoristas=n("motoristas"), clientes=n("clientes"), operacoes=n("operacoes"), ultima_posicao=ult,
                   banco_mb=round(Path(DB).stat().st_size / 1_048_576, 2))

@app.post("/api/v1/suporte/suspender")
def suporte_suspender():
    if (r := exige_suporte()):
        return r
    flag = bool((request.json or {}).get("suspenso"))
    db().execute("INSERT INTO config(chave,valor) VALUES('suspenso',?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                 ("1" if flag else "0",))
    db().commit()
    return jsonify(suspenso=flag)

@app.post("/api/v1/suporte/resetar-admin")
def suporte_resetar_admin():
    if (r := exige_suporte()):
        return r
    j = request.json or {}
    usuario, senha = (j.get("usuario") or "").lower() or None, j.get("nova_senha") or ""
    if len(senha) < 6 or (usuario and not re.fullmatch(r"[a-z0-9._-]{3,30}", usuario)):
        return erro("Informe nova_senha (mín. 6) e, se houver, usuario válido")
    d = db()
    adm = (d.execute("SELECT * FROM usuarios WHERE login=?", (usuario,)) if usuario else
           d.execute("SELECT * FROM usuarios WHERE perfil='admin' ORDER BY id LIMIT 1")).fetchone()
    if adm and adm["perfil"] != "admin":
        return erro("O usuário informado não é administrador.")
    if not adm:
        if not usuario:
            return erro("Não há administrador; informe o usuário a criar.")
        inserir("usuarios", dict(login=usuario, senha=generate_password_hash(senha), perfil="admin"))
    else:
        d.execute("UPDATE usuarios SET senha=? WHERE id=?", (generate_password_hash(senha), adm["id"]))
    d.commit()
    return jsonify(usuario=usuario or adm["login"])

def copia_banco(destino):
    """Cópia consistente do banco, segura mesmo com o sistema em uso."""
    o, c = sqlite3.connect(DB), sqlite3.connect(destino)
    try:
        o.backup(c)
    finally:
        c.close(); o.close()

@app.get("/api/v1/suporte/backup")
def suporte_backup():
    if (r := exige_suporte()):
        return r
    tmp = Path(tempfile.gettempdir()) / f"cl-backup-{secrets.token_hex(8)}.db"
    try:
        copia_banco(tmp)
        dados = tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)
    return Response(dados, mimetype="application/octet-stream", headers={"Content-Disposition": "attachment; filename=backup.db"})

def fazer_backup_local():
    BACKUP_DIR.mkdir(exist_ok=True)
    dest = BACKUP_DIR / f"backup-{dt.datetime.now():%Y%m%d-%H%M%S}.db"
    copia_banco(dest)
    for velho in sorted(BACKUP_DIR.glob("backup-*.db"))[:-30]:  # guarda os 30 mais recentes
        velho.unlink(missing_ok=True)
    return dest

def _loop_backup():
    time.sleep(60)
    while True:
        try:
            if not any(BACKUP_DIR.glob(f"backup-{dt.datetime.now():%Y%m%d}-*.db")):
                fazer_backup_local()
        except Exception as ex:  # nunca derruba o servidor
            print(f"[AVISO] Backup automático falhou: {ex}")
        time.sleep(1800)

@app.get("/api/sistema/backups")
@auth("admin")
def listar_backups():
    return jsonify([{"nome": a.name, "mb": round(a.stat().st_size / 1_048_576, 2)}
                    for a in sorted(BACKUP_DIR.glob("backup-*.db"), reverse=True)] if BACKUP_DIR.exists() else [])

@app.post("/api/sistema/backups")
@auth("admin")
def criar_backup():
    return jsonify(nome=fazer_backup_local().name)

@app.get("/api/sistema/backups/<nome>")
@auth("admin")
def baixar_backup(nome):
    if not re.fullmatch(r"backup-\d{8}-\d{6}\.db", nome) or not (BACKUP_DIR / nome).exists():
        return erro("Backup não encontrado", 404)
    return send_file(BACKUP_DIR / nome, as_attachment=True, download_name=nome)

def _agente_central():
    """A empresa se apresenta ao Central (status, ping e link) a cada minuto."""
    ping = None
    while True:
        try:
            t0 = time.perf_counter()
            corpo = json.dumps({"versao": VERSAO, "empresa": EMPRESA_NOME, "url": URL_PUBLICA or None, "ping_ms": ping}).encode()
            req = urllib.request.Request(CENTRAL_URL + "/api/agente/ping", data=corpo, method="POST",
                                         headers={"Content-Type": "application/json", "X-Chave-Acesso": CHAVE_ACESSO})
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
            ping = int((time.perf_counter() - t0) * 1000)
        except Exception:
            ping = None
        time.sleep(60)

# ---------- Interface (PWA) ----------
ESTATICOS = {"sw.js": "application/javascript", "manifest.webmanifest": "application/manifest+json",
             "icon.svg": "image/svg+xml", "icon-192.png": "image/png", "icon-512.png": "image/png"}

@app.get("/")
def index():
    return send_from_directory(BASE, "index.html", max_age=0)

@app.get("/<nome>")
def estatico(nome):
    if nome not in ESTATICOS:
        return erro("Não encontrado", 404)
    return send_from_directory(BASE, nome, mimetype=ESTATICOS[nome], max_age=0)

def _ips_locais():
    ips = set()
    try:
        for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(i[4][0])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))

init_db()
if CENTRAL_URL and CHAVE_ACESSO:
    threading.Thread(target=_agente_central, daemon=True).start()
if os.getenv("BACKUP_AUTOMATICO", "1") != "0":
    threading.Thread(target=_loop_backup, daemon=True).start()

if __name__ == "__main__":
    from waitress import serve  # servidor multithread para vários usuários simultâneos
    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8000"))
    print(f"ConnectLog {VERSAO} | dados em: {DATA_DIR}")
    print(f"Neste computador: http://127.0.0.1:{port}")
    if host in ("0.0.0.0", "::"):
        for ip in _ips_locais():
            print(f"Na rede interna:  http://{ip}:{port}")
    serve(app, host=host, port=port, threads=16)
