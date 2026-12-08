# ConnectLog — Gestão de Transporte e Logística

Produto da linha Connect, na mesma arquitetura do ConnectFood/ConnectGlass: servidor por empresa, Central do fornecedor, Gateway, aplicativo desktop e instaladores Windows.

## O que o sistema faz

- **Gestão de transportes:** cadastro de transportadoras, clientes, veículos e motoristas; controle de coletas e entregas; documento de transporte; histórico de cada operação (quem, quando, o quê).
- **Rastreamento e monitoramento:** localização da frota em mapa, histórico de trajetos por dia, alerta de excesso de velocidade, identificação de paradas e alerta de desvio de rota. A posição vem de rastreadores GPS (API com `X-Device-Key`) ou do celular/tablet do motorista.
- **Gestão de rotas:** ordenação das paradas pela mais próxima a partir da base, distância estimada e link do Google Maps.
- **Gestão de entregas:** fluxo pendente → em rota → concluída/cancelada, com validações (CNH, manutenção, capacidade, veículo/motorista em uso).
- **Gestão de frota e de motoristas:** status do veículo automático, vencimento de documento do veículo e da CNH (painel avisa 30 dias antes).
- **Financeiro logístico:** despesas por tipo e veículo, receita dos fretes concluídos, lucro por mês e por veículo.
- **Usuários e perfis** (admin, operador, financeiro), vários logins simultâneos, backup diário automático, PWA instalável.

## Estrutura

- `servidor/`: aplicação (Flask + SQLite + Waitress), interface e banco.
- `central/`: painel administrativo do fornecedor (empresas, status, suspensão, backup, redefinição de admin).
- `gateway/`: direcionamento `/ir/<empresa>` para a instância de cada cliente.
- `desktop/` e `cliente/`: aplicativo Windows e launcher.
- `scripts/`: instalação e geração de executáveis.
- `docs/`: arquitetura e modelo de configuração.

## Como executar localmente

1. Instale Python 3.11 ou superior.
2. Execute `scripts\instalar.bat` e depois `scripts\iniciar.bat` (ou `pip install -r servidor/requirements.txt` e `python servidor/main.py`).
3. Acesse `http://127.0.0.1:8000` e crie o administrador na tela de **Primeiro acesso** (não há usuário padrão).
4. Para mais detalhes: `MANUAL-DE-INSTALACAO.md`.

## Escopo desta versão (leia antes de vender)

Esta é a **primeira versão** do ConnectLog. Testei o servidor com `servidor/testar_servidor.py` (cadastros, operações, validações, rastreamento, alertas, financeiro, suporte do Central, backups); **não testei** a geração dos `.exe`/instaladores, o Electron, o Central e o Gateway com este servidor, nem a interface num navegador. Teste o fluxo completo num computador antes de instalar em cliente.

Ainda não existe:
- **CT-e/MDF-e** (o documento emitido é interno), integração fiscal e com SEFAZ.
- **Roteirização por estradas** (a rota é por proximidade em linha reta) e o desvio de rota usa a linha reta base→parada.
- **Tradutor de protocolos de rastreadores** (cada modelo fala um protocolo; é preciso um serviço intermediário) e app Android nativo para GPS contínuo.
- Manutenção preventiva por km, cobrança/faturas, comprovante de entrega com foto/assinatura, auditoria detalhada e licença assinada para o formato A.

O Central e o Gateway foram reaproveitados do ConnectFood apenas com troca de marca; o contrato com o servidor (`/saude`, `/api/v1/suporte/*`, ping do agente) foi implementado e testado no servidor, mas o Central em si não foi executado aqui.
