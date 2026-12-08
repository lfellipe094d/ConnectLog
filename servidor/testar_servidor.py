"""Teste automático do servidor ConnectLog: python testar_servidor.py (usa um banco temporário)."""
import os, sys, tempfile
os.environ.update(DATA_DIR=tempfile.mkdtemp(), BACKUP_AUTOMATICO="0", SUPORTE_TOKEN="seg", DEVICE_KEY="dev")
import main as A

falhas = []
def ok(nome, cond):
    print(("OK     " if cond else "FALHA  ") + nome)
    if not cond: falhas.append(nome)

c, anon = A.app.test_client(), A.app.test_client()
def P(u, j=None, m="post", h=None, cli=None):
    r = getattr(cli or c, m)(u, json=j, headers=h or {})
    return r.status_code, (r.get_json(silent=True) if r.is_json else None)

ok("sem usuário padrão", P("/api/login", {"login": "admin", "senha": "admin123"})[0] == 401)
ok("senha curta recusada", P("/api/primeiro-acesso", {"login": "gestor", "senha": "123"})[0] == 400)
ok("primeiro acesso", P("/api/primeiro-acesso", {"login": "gestor", "senha": "segredo1"})[0] == 200)
ok("segundo primeiro acesso bloqueado", P("/api/primeiro-acesso", {"login": "outro", "senha": "segredo1"})[0] == 409)
P("/api/cad/clientes", {"nome": "A", "endereco": "x", "lat": -23.56, "lng": -46.65})
P("/api/cad/clientes", {"nome": "B", "endereco": "y", "lat": -23.60, "lng": -46.70})
ok("veículo", P("/api/cad/veiculos", {"placa": "ABC1D23", "capacidade_kg": 1000})[0] == 200)
ok("placa duplicada", P("/api/cad/veiculos", {"placa": "ABC1D23"})[0] == 409)
P("/api/cad/motoristas", {"nome": "Zé", "cnh": "1", "validade_cnh": "2030-01-01"})
P("/api/cad/motoristas", {"nome": "Vencido", "cnh": "2", "validade_cnh": "2020-01-01"})
d = A.hoje()
op = lambda cid, la, ln, peso, mot=1: P("/api/operacoes", {"tipo": "entrega", "cliente_id": cid, "endereco": "e", "lat": la, "lng": ln,
        "data": d, "veiculo_id": 1, "motorista_id": mot, "peso_kg": peso, "valor_frete": 500})
op(1, -23.56, -46.65, 600); op(2, -23.60, -46.70, 600); op(1, -23.56, -46.65, 100, 2)
ok("iniciar", P("/api/operacoes/1/status", {"status": "em_rota"})[0] == 200)
ok("capacidade excedida", P("/api/operacoes/2/status", {"status": "em_rota"})[0] == 409)
ok("CNH vencida", P("/api/operacoes/3/status", {"status": "em_rota"})[0] == 409)
ok("veículo em viagem", c.get("/api/rastreio/frota").get_json()[0]["status"] == "em_viagem")
ok("GPS com chave do rastreador", P("/api/rastreio/posicao", {"veiculo_id": 1, "lat": -23.56, "lng": -46.64, "velocidade": 120},
   h={"X-Device-Key": "dev"}, cli=anon)[0] == 200)
ok("GPS sem credencial", P("/api/rastreio/posicao", {"veiculo_id": 1, "lat": 0, "lng": 0}, cli=anon)[0] == 401)
P("/api/rastreio/posicao", {"veiculo_id": 1, "lat": -22.0, "lng": -45.0, "velocidade": 50})
for h, v in (("10:00:00", 0), ("10:20:00", 0)):
    P("/api/rastreio/posicao", {"veiculo_id": 1, "lat": -23.56, "lng": -46.65, "velocidade": v, "ts": f"{d}T{h}"})
t = c.get("/api/rastreio/1/trajeto").get_json()
ok("parada identificada", len(t["paradas"]) == 1 and t["paradas"][0]["minutos"] == 20)
tipos = {a["tipo"] for a in c.get("/api/alertas").get_json()}
ok("alertas de velocidade e desvio", {"excesso_velocidade", "desvio_rota"} <= tipos)
ok("rota otimizada", P("/api/rotas/otimizar", {"data": d, "motorista_id": 1})[1]["distancia_km"] > 0)
ok("concluir libera veículo", P("/api/operacoes/1/status", {"status": "concluida"})[0] == 200
   and c.get("/api/rastreio/frota").get_json()[0]["status"] == "disponivel")
ok("documento", P("/api/operacoes/1/documento", {})[1]["documento"].startswith("CTL-"))
P("/api/despesas", {"tipo": "combustivel", "valor": 120, "veiculo_id": 1})
r = c.get("/api/financeiro/resumo").get_json()
ok("financeiro (500 - 120 = 380)", (r["receita"], r["despesa"], r["lucro"]) == (500, 120, 380))
H = {"X-Suporte-Token": "seg"}
ok("saúde", c.get("/saude").get_json()["status"] == "ok")
ok("suporte sem token", c.get("/api/v1/suporte/resumo").status_code == 403)
ok("suporte resumo", c.get("/api/v1/suporte/resumo", headers=H).get_json()["operacoes"] == 3)
ok("backup do suporte", c.get("/api/v1/suporte/backup", headers=H).data[:6] == b"SQLite")
ok("reset de admin", P("/api/v1/suporte/resetar-admin", {"nova_senha": "novasenha"}, h=H)[0] == 200)
c.post("/api/logout"); ok("login com nova senha", P("/api/login", {"login": "gestor", "senha": "novasenha"})[0] == 200)
P("/api/v1/suporte/suspender", {"suspenso": True}, h=H); ok("suspensão bloqueia", c.get("/api/painel").status_code == 403)
P("/api/v1/suporte/suspender", {"suspenso": False}, h=H); ok("reativação", c.get("/api/painel").status_code == 200)
P("/api/usuarios", {"login": "op", "senha": "operador1", "perfil": "operador"})
op_c = A.app.test_client(); P("/api/login", {"login": "op", "senha": "operador1"}, cli=op_c)
ok("operador não vê financeiro", op_c.get("/api/financeiro/resumo").status_code == 403)
ok("backup local", P("/api/sistema/backups", {})[0] == 200 and len(c.get("/api/sistema/backups").get_json()) == 1)
ok("interface e PWA", all(c.get(f).status_code == 200 for f in ("/", "/sw.js", "/manifest.webmanifest", "/icon-192.png")))
ok("arquivos internos não expostos", c.get("/main.py").status_code == 404)
print("\nTUDO CERTO" if not falhas else f"\n{len(falhas)} FALHA(S)")
sys.exit(1 if falhas else 0)
