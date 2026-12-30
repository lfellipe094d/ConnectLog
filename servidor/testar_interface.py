"""Teste de navegador do ConnectLog (opcional): pip install playwright && playwright install chromium
Uso: python testar_interface.py   (SHOTS=pasta salva capturas de tela). Usa um banco temporário."""
import os,sys,time,subprocess,tempfile,urllib.request,pathlib
from playwright.sync_api import sync_playwright
env=dict(os.environ,DATA_DIR=tempfile.mkdtemp(),HOST="127.0.0.1",PORT="8765",BACKUP_AUTOMATICO="0")
AQUI=str(pathlib.Path(__file__).resolve().parent)
srv=subprocess.Popen([sys.executable,"-c","import main;main.app.run(host=\"127.0.0.1\",port=8765,threaded=True)"],env=env,cwd=AQUI,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
for _ in range(40):
    try: urllib.request.urlopen("http://127.0.0.1:8765/saude"); break
    except Exception: time.sleep(.25)
def shot(p,n):
    if os.environ.get("SHOTS"): os.makedirs(os.environ["SHOTS"],exist_ok=True); p.screenshot(path=os.path.join(os.environ["SHOTS"],n+".png"))
URL="http://127.0.0.1:8765/"; erros=[]; falhas=[]
def ok(n,c):
    print(("OK     " if c else "FALHA  ")+n)
    if not c: falhas.append(n)
def novo(b,w=1280,h=800):
    ctx=b.new_context(viewport={"width":w,"height":h}); pg=ctx.new_page()
    pg.on("pageerror",lambda e:erros.append("pageerror: "+str(e)))
    pg.on("console",lambda m:erros.append("console: "+m.text) if m.type=="error" and "ERR_" not in m.text and "Failed to load resource" not in m.text else None)
    return ctx,pg
def tab(pg,i): pg.click(f"#t-{i}"); pg.mouse.move(700,420); pg.wait_for_function("document.querySelector('#panel h2')"); pg.wait_for_timeout(250)
try:
  with sync_playwright() as p:
    b=p.chromium.launch(); ctx,pg=novo(b); pg.goto(URL); pg.wait_for_selector("#panel h2")
    ok("primeiro acesso aparece",pg.inner_text("#panel h2")=="Primeiro acesso")
    pg.fill("input[name=nome]","Ana Gestora"); pg.fill("input[name=login]","ana"); pg.fill("input[name=senha]","segredo1"); pg.click("form button:not([type=button])")
    pg.wait_for_selector("#t-inicio"); pg.wait_for_timeout(400)
    ok("entrou na Visão geral",pg.is_visible(".hero")); ok("saudação com o nome","Ana" in pg.inner_text(".hero"))
    shot(pg,"inicio")
    tabs=["nova","ops","rotas","rastreio","clientes","frota","motoristas","financeiro","receber","relatorios","calc","users","config"]
    ok("menu tem 14 módulos para admin",len(pg.query_selector_all("#tabs [role=tab]"))==14)
    # cadastros
    tab(pg,"clientes"); pg.fill("#c_clientes_nome","Vidraçaria Alfa"); pg.fill("#c_clientes_endereco","Rua A, 100"); pg.fill("#c_clientes_lat","-23.56"); pg.fill("#c_clientes_lng","-46.65"); pg.click("form[data-ent=clientes] button:not([type=button])"); pg.wait_for_timeout(500)
    ok("cliente cadastrado","Vidraçaria Alfa" in pg.inner_text("#panel"))
    pg.click("button[data-act=edCad]"); pg.wait_for_timeout(400); ok("edição preenche o formulário",pg.input_value("#c_clientes_nome")=="Vidraçaria Alfa")
    pg.fill("#c_clientes_telefone","1199999"); pg.click("form[data-ent=clientes] button:not([type=button])"); pg.wait_for_timeout(500); ok("cliente editado","1199999" in pg.inner_text("#panel"))
    tab(pg,"frota"); pg.fill("#c_veiculos_placa","ABC1D23"); pg.fill("#c_veiculos_capacidade_kg","1000"); pg.click("form[data-ent=veiculos] button:not([type=button])"); pg.wait_for_timeout(500); ok("veículo cadastrado","ABC1D23" in pg.inner_text("#panel"))
    tab(pg,"motoristas"); pg.fill("#c_motoristas_nome","Zé Motorista"); pg.fill("#c_motoristas_cnh","123"); pg.fill("#c_motoristas_validade_cnh","2031-01-01"); pg.click("form[data-ent=motoristas] button:not([type=button])"); pg.wait_for_timeout(500); ok("motorista cadastrado","Zé Motorista" in pg.inner_text("#panel"))
    # operação
    tab(pg,"nova"); pg.select_option("#nCli",index=1); pg.wait_for_timeout(200); ok("cliente preenche o endereço",pg.input_value("#nEnd")=="Rua A, 100")
    pg.select_option("select[name=veiculo_id]",index=1); pg.select_option("select[name=motorista_id]",index=1); pg.fill("input[name=peso_kg]","300"); pg.fill("input[name=valor_frete]","450"); pg.click("form[data-f=nova] button:not([type=button])")
    pg.wait_for_selector("#opsT table"); pg.wait_for_timeout(300); ok("operação aparece em Operações","Pendente" in pg.inner_text("#opsT"))
    pg.click("button[data-act=st][data-s=em_rota]"); pg.wait_for_timeout(600); ok("iniciar → Em rota","Em rota" in pg.inner_text("#opsT"))
    pg.click("button[data-act=st][data-s=concluida]"); pg.wait_for_timeout(600); ok("concluir → Concluída","Concluída" in pg.inner_text("#opsT"))
    pg.click("button[data-act=hist]"); pg.wait_for_timeout(400); ok("histórico exibido","histórico da operação" in pg.inner_text("#histBox").lower())
    shot(pg,"ops")
    # financeiro
    tab(pg,"receber"); ok("frete a receber listado","R$ 450,00" in pg.inner_text("#panel").replace("\xa0"," "))
    pg.once("dialog",lambda d:d.accept()); pg.click("button[data-act=pagar]"); pg.wait_for_timeout(600); ok("baixa registrada","Nada por aqui" in pg.inner_text("#panel"))
    tab(pg,"financeiro"); pg.fill("form[data-f=desp] input[name=valor]","120"); pg.click("form[data-f=desp] button"); pg.wait_for_timeout(600)
    ok("despesa lançada","120,00" in pg.inner_text("#panel").replace("\xa0"," "))
    tab(pg,"calc"); pg.fill("#cKm","200"); pg.wait_for_timeout(200); ok("calculadora calcula","frete sugerido" in pg.inner_text("#calcOut").lower())
    tab(pg,"relatorios"); ok("relatório com 1 operação","operações no período" in pg.inner_text("#panel").lower())
    tab(pg,"rastreio"); pg.click("details summary"); pg.fill("form[data-f=simul] input[name=vel]","130"); pg.click("form[data-f=simul] button"); pg.wait_for_timeout(600); ok("alerta de velocidade na tela","excesso velocidade" in pg.inner_text("#alertasBox").lower())
    shot(pg,"rastreio")
    # equipe e config
    tab(pg,"users"); pg.fill("form[data-f=user] input[name=login]","motor1"); pg.fill("form[data-f=user] input[name=senha]","motor123"); pg.select_option("form[data-f=user] select[name=perfil]","motorista"); pg.select_option("form[data-f=user] select[name=motorista_id]",index=1); pg.click("form[data-f=user] button"); pg.wait_for_timeout(600)
    ok("usuário motorista criado","motor1" in pg.inner_text("#panel"))
    tab(pg,"config"); pg.fill("input[name=limite_vel]","60"); pg.click("form[data-f=cfg] button:not([type=button])"); pg.wait_for_timeout(400); ok("configuração salva",pg.is_visible("#toast"))
    pg.click("button[data-act=mkBackup]"); pg.wait_for_timeout(600); ok("backup gerado","backup-" in pg.inner_text("#panel"))
    # busca, tema, atalhos
    pg.keyboard.press("Control+k"); pg.wait_for_selector("#pal"); pg.keyboard.type("alfa"); pg.wait_for_timeout(200); ok("busca rápida encontra o cliente","Vidraçaria Alfa" in pg.inner_text("#pall")); pg.keyboard.press("Enter"); pg.wait_for_timeout(700)
    ok("busca navega e filtra",pg.inner_text("#panel h2").startswith("Clientes"))
    pg.click("#bTema"); pg.wait_for_timeout(200); ok("tema escuro",pg.evaluate("document.documentElement.dataset.theme")=="dark"); tab(pg,"ops"); shot(pg,"ops-escuro"); pg.click("#bTema")
    pg.keyboard.press("Alt+2"); pg.wait_for_timeout(500); ok("Alt+2 troca de módulo",pg.inner_text("#panel h2").startswith("Nova"))
    pg.set_viewport_size({"width":390,"height":800}); tab(pg,"inicio"); shot(pg,"inicio-celular"); tab(pg,"ops"); shot(pg,"ops-celular")
    pg.click("#bOut"); pg.wait_for_selector("form[data-f=login]"); ok("sair volta ao login",True)
    # motorista
    ctx2,m=novo(b,390,800); m.goto(URL); m.wait_for_selector("form[data-f=login]"); m.fill("input[name=login]","motor1"); m.fill("input[name=senha]","motor123"); m.click("form button:not([type=button])"); m.wait_for_selector("#t-bordo",state="attached"); m.click("#bDock"); m.wait_for_selector("#t-bordo"); m.keyboard.press("Escape"); m.wait_for_timeout(500)
    ok("motorista cai em Minhas entregas",m.inner_text("#panel h2")=="Minhas entregas"); ok("motorista vê só 1 módulo",len(m.query_selector_all("#tabs [role=tab]"))==1)
    shot(m,"bordo")
    r=m.evaluate("fetch('/api/cad/clientes').then(r=>r.status)"); ok("API gerencial bloqueada ao motorista",r==403)
    r=m.evaluate("fetch('/api/financeiro/resumo').then(r=>r.status)"); ok("financeiro bloqueado ao motorista",r==403)
    b.close()
finally:
    srv.terminate()
print("\nERROS DO NAVEGADOR:",erros if erros else "nenhum")
print("TUDO CERTO" if not falhas and not erros else f"{len(falhas)} falha(s)")
sys.exit(1 if falhas or erros else 0)
