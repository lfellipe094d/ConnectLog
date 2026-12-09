# ConnectLog — Gestão de Transporte e Logística

Produto da linha Connect, na mesma arquitetura do ConnectFood/ConnectGlass: servidor por empresa, Central do fornecedor, Gateway, aplicativo desktop e instaladores Windows.

## O que o sistema faz

- **Gestão de transportes:** cadastro de transportadoras, clientes, veículos e motoristas; controle de coletas e entregas; documento de transporte; histórico de cada operação (quem, quando, o quê).
- **Rastreamento e monitoramento:** localização da frota em mapa, histórico de trajetos por dia, alerta de excesso de velocidade, identificação de paradas e alerta de desvio de rota. A posição vem de rastreadores GPS (API com `X-Device-Key`) ou do celular/tablet do motorista.
- **Gestão de rotas:** ordenação das paradas pela mais próxima a partir da base, distância estimada e link do Google Maps.
- **Gestão de entregas:** fluxo pendente → em rota → concluída/cancelada, com validações (CNH, manutenção, capacidade, veículo/motorista em uso).
- **Gestão de frota e de motoristas:** status do veículo automático, vencimento de documento do veículo e da CNH (painel avisa 30 dias antes).
- **Financeiro logístico:** despesas por tipo e veículo, receita dos fretes concluídos, lucro por mês e por veículo.
- **Usuários e perfis** (administrador, operador, financeiro e motorista), vários logins simultâneos, backup diário automático, PWA instalável.

## Interface (mesmo padrão do ConnectFood e do ConnectGlass)

Barra superior com **busca rápida (Ctrl+K)**, **sino de avisos** e tema claro/escuro; menu flutuante (lateral no computador, inferior no celular) com atalhos **Alt+1…9**; **Visão geral** com saudação, atalhos, indicadores clicáveis, gráfico dos últimos 7 dias e bloco de notas; tabelas que viram cartões no celular; acessibilidade por teclado e leitor de tela.

| Módulo | Quem usa | Para quê |
|---|---|---|
| Visão geral | admin, operador, financeiro | Indicadores, vencimentos e alertas |
| Nova operação / Operações | admin, operador (financeiro só consulta) | Coletas e entregas, status, histórico, documento |
| Rotas | admin, operador | Ordem das paradas e link do Google Maps |
| Rastreamento | admin, operador | Mapa da frota, trajeto, paradas, alertas |
| Clientes, Frota, Motoristas | admin, operador (clientes: também financeiro) | Cadastros, incluindo transportadoras |
| Financeiro, A receber | admin, financeiro | Despesas, lucro e baixa de fretes |
| Relatórios, Calculadoras | admin, operador, financeiro | Resultados por período (CSV) e custo/frete da viagem |
| **Minhas entregas** | motorista | Só as próprias entregas, iniciar/concluir, mapa e compartilhar localização |
| Equipe, Configurações | admin | Usuários, base da operação, regras de rastreamento e backups |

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

Esta é a **primeira versão** do ConnectLog. Testes que acompanham o pacote: `servidor/testar_servidor.py` (regras, permissões, rastreamento, financeiro, suporte do Central, backups) e `servidor/testar_interface.py` (navegador real com Playwright: primeiro acesso, cadastros, operação do início ao fim, perfis, busca, tema, celular). Ambos passaram, sem erros no console. **Não foram testados** a geração dos `.exe`/instaladores, o Electron e o Central com este servidor, nem o GPS real do celular (exige https), nem o servidor Waitress (os testes usam o servidor do Flask). Teste o fluxo completo num computador antes de instalar em cliente.

Ainda não existe:
- **CT-e/MDF-e** (o documento emitido é interno), integração fiscal e com SEFAZ.
- **Roteirização por estradas** (a rota é por proximidade em linha reta) e o desvio de rota usa a linha reta base→parada.
- **Tradutor de protocolos de rastreadores** (cada modelo fala um protocolo; é preciso um serviço intermediário) e app Android nativo para GPS contínuo.
- Manutenção preventiva por km, emissão de faturas, comprovante de entrega com foto/assinatura, auditoria detalhada e licença assinada para o formato A.

O Central e o Gateway foram reaproveitados do ConnectFood apenas com troca de marca; o contrato com o servidor (`/saude`, `/api/v1/suporte/*`, ping do agente) foi implementado e testado no servidor, mas o Central em si não foi executado aqui.
