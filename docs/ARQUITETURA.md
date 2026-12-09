# Arquitetura

## 1. Isolamento entre empresas
**Cada empresa tem o seu próprio servidor e o seu próprio banco** (SQLite). Não há banco compartilhado e nenhum login vale em outra empresa (cada servidor tem a sua chave de assinatura). Dois formatos, o mesmo código:

| | A) Rede interna da empresa | B) Nuvem (uma instância por empresa) |
|---|---|---|
| Onde roda | `ConnectLog-Servidor.exe` num PC sempre ligado | Render/VPS, um serviço + disco por empresa |
| Dados | pasta `dados` ao lado do programa | disco persistente `/data` |
| Acesso de fora (veículos) | precisa de túnel/VPN com HTTPS | já tem HTTPS |
| Painel Central | não alcança | alcança |

## 2. Servidor
Flask + Waitress (16 threads), SQLite em modo WAL (vários usuários simultâneos), cadastros genéricos com colunas fixas, operações com máquina de estados e validações, rastreamento com alertas, financeiro, backups (diário + manual).

Contrato com o Central/Gateway: `GET /saude`, `GET /ir/<empresa>`, `GET /api/v1/suporte/resumo`, `POST /api/v1/suporte/suspender`, `POST /api/v1/suporte/resetar-admin`, `GET /api/v1/suporte/backup` (cabeçalho `X-Suporte-Token`, variável `SUPORTE_TOKEN`) e ping do agente a cada minuto (`CENTRAL_URL`, `CHAVE_ACESSO`).

## 3. Pontos críticos
- **GPS exige HTTPS** no navegador (ou localhost). **GPS em segundo plano** não funciona em app web: use rastreador veicular ou app nativo.
- **Mapas:** OpenStreetMap + Leaflet (grátis). Navegação por links do Google Maps (sem chave).
- **Documento de transporte** é interno; CT-e exige integração com a SEFAZ e certificado digital.

## 4. Estado atual
| Item | Situação |
|---|---|
| Interface no padrão ConnectFood/ConnectGlass (busca, avisos, menu, tema, celular, perfil motorista) | Pronto e testado em navegador |
| Cadastros, operações, histórico, documento interno | Pronto e testado (servidor) |
| Rastreamento, trajeto, paradas, alertas | Pronto e testado (servidor) |
| Rotas por proximidade + link do Google Maps | Pronto |
| Financeiro logístico | Pronto e testado (servidor) |
| Contrato com o Central, backups, primeiro acesso | Pronto e testado (servidor) |
| .exe, instaladores, Electron, Central e Gateway | Reaproveitados com troca de marca; **não testados aqui** |
| CT-e/MDF-e, roteirização por estradas, tradutor de rastreadores, app Android | A fazer |
| Licença assinada (formato A) | A fazer |
