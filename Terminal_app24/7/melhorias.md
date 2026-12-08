# Melhorias recomendadas

## MEL-031 — Empacotamento e layout de releases

**Status:** base implementada em 3 de outubro de 2026.

Package `src/app247_terminal`, assets independentes do CWD, persistência fora
da release, PyInstaller `onedir`, scripts conservadores, assinatura Ed25519,
SHA-256 e base de rollback foram adicionados. Download, supervisor,
health-check e rollback automático permanecem pendentes. Veja
[[distribuicao-atualizacao]].

Voltar para [o índice](00-index.md). Cada item informa explicitamente quando já foi implementado e quais limites permanecem.

## MEL-001 — Unificar identidade do terminal

**Status:** implementada nesta primeira etapa, incluindo compatibilidade com JSON legado.

- **Prioridade:** P0
- **Complexidade:** média
- **Benefício:** restaura ativação, heartbeat, carrinho e socket com UUID único, preservando instalações legadas.
- **Arquivos envolvidos:** `model/Terminal.py`, `CadastroTerminalScreen.py`, `Carrinho.py`, `TerminalSocket.py`, `PaymentListener.py`, migration de `terminal.json`.

## MEL-002 — Definir contrato terminal-oriented de produtos disponíveis

**Status:** implementada — revisão de status em 25 de novembro de 2026. O catálogo vem do `ProdutoSyncService` orientado a Terminal/`EstoqueCondominio` (BUG-007, BUG-008).

- **Prioridade:** P0
- **Complexidade:** alta (cliente + backend)
- **Benefício:** terminal recebe somente catálogo vendável do próprio condomínio, sem escolher empresa/condomínio.
- **Arquivos envolvidos:** `SyncService.py`, `Produtos.py`, backend Produto/Estoque/Terminal controllers e DTOs, documentação API.

## MEL-003 — Migrar cache SQLite para UUID e schema versionado

**Status:** implementada — revisão de status em 25 de novembro de 2026. PK textual, `schema_version` e migrações em `repositories/product_repository.py` (BUG-006).

- **Prioridade:** P0
- **Complexidade:** média
- **Benefício:** compatibilidade com IDs atuais e upgrades seguros em terminais instalados.
- **Arquivos envolvidos:** `DatabaseProdutos.py`, novo mecanismo de migrations, `terminal.db`.

## MEL-004 — Implementar estado explícito da tentativa de compra

**Status:** implementada — revisão de status em 25 de novembro de 2026. `CompraSession` controla a tentativa e recusa concorrência e eventos antigos (BUG-009, BUG-010, BUG-014).

- **Prioridade:** P0
- **Complexidade:** alta
- **Benefício:** impede reset prematuro, cliques duplicados e eventos antigos; permite recuperação.
- **Arquivos envolvidos:** `TerminalScreen`, `PagamentoScreen`, `ConfirmacaoScreen`, modelos/persistência operacional.

## MEL-005 — Conectar checkout Point incrementalmente

**Status:** implementada — revisão de status em 25 de novembro de 2026. Point via `POST /pagamento/terminal/{cartId}`; sucesso só com status definitivo do backend (BUG-001, BUG-004).

- **Prioridade:** P0
- **Complexidade:** alta
- **Benefício:** crédito/débito passam a criar carrinho/Order/cobrança exclusivamente via backend e aguardam confirmação.
- **Arquivos envolvidos:** `pagamento.py`, novo serviço HTTP, backend Pagamento/Order DTOs e documentação.

## MEL-006 — Corrigir entrega e correlação de status

**Status:** implementada — revisão de status em 25 de novembro de 2026. Correlação por `terminalId`, `orderId` e `paymentAttemptId` (BUG-002, BUG-005, BUG-014).

- **Prioridade:** P0
- **Complexidade:** alta (cliente + backend)
- **Benefício:** somente a Order ativa do terminal correto pode liberar a UI.
- **Arquivos envolvidos:** `PaymentListener.py`, `terminal_screen.py`, backend `PagamentoService`, `PaymentEvent`, handlers WebSocket.

## MEL-007 — Reconciliação após startup/reconexão

**Status:** implementada — revisão de status em 25 de novembro de 2026. Reconciliação após reconexão (BUG-015) e após reboot via MEL-017.

- **Prioridade:** P0
- **Complexidade:** alta
- **Benefício:** resolve “backend pago + terminal em erro” e eventos perdidos.
- **Arquivos envolvidos:** persistência de tentativa, sockets, client HTTP, novo/ajustado endpoint backend autorizado.

## MEL-008 — Idempotência do envio do carrinho/checkout

**Status:** implementada — revisão de status em 25 de novembro de 2026. Checkpoint do `cartId`, `PUT /carrinho/{id}` em retentativas e adoção de `PAYMENT_ALREADY_ACTIVE` (BUG-010).

- **Prioridade:** P0
- **Complexidade:** alta (contrato conjunto)
- **Benefício:** evita carrinhos, Orders e cobranças duplicadas após timeout/clique duplo.
- **Arquivos envolvidos:** telas de pagamento, serviço HTTP, backend Carrinho/Order/Pagamento e banco.

## MEL-009 — Centralizar HTTP com workers Qt

**Status:** implementada — revisão de status em 25 de novembro de 2026. `BackendClient`/`PurchaseApi` com timeout e workers `QThread` (BUG-011, BUG-012, BUG-013).

- **Prioridade:** P1
- **Complexidade:** média
- **Benefício:** timeouts, parsing e erros uniformes sem bloquear/violar a UI thread.
- **Arquivos envolvidos:** `SyncService.py`, `CadastroTerminalScreen.py`, `pagamento.py`, `app_payment_screen.py`, `login_screen.py`, `Produtos.py`.

## MEL-010 — Tratar estados internos completos

**Status:** implementada visualmente em 28 de agosto de 2026.

- **Prioridade:** P1
- **Complexidade:** média
- **Benefício:** UI coerente para intermediário, aprovado, recusado, cancelado e expirado, sem interpretar detalhes do Mercado Pago.
- **Arquivos envolvidos:** listener, telas de pagamento/confirmacão e DTO backend.
- **Implementação:** falha definitiva vermelha, ação Point laranja, aprovação verde, SVG branco em runtime e processamento em loading neutro.

## MEL-027 — CPF e comprovantes pós-compra

**Status:** comprovantes implementados em 13 de setembro de 2026; CPF pendente.

- WhatsApp usa `POST /comprovante`, idempotência do backend e worker Qt;
- teclado numérico/e-mail touch, validação, loading, sucesso e erro estão cobertos;
- envio nunca altera o estado financeiro nem finaliza a compra automaticamente;
- CPF continua sem campo/endpoint em Order/Pagamento e permanece desabilitado;
- próximo passo: definir contrato backend de CPF antes de habilitar persistência ou qualquer uso fiscal.

## MEL-011 — Lifecycle único pós-ativação

**Status:** implementada nesta primeira etapa.

- **Prioridade:** P1
- **Complexidade:** baixa
- **Benefício:** ativação em runtime inicia exatamente uma vez sync, heartbeat, listener e telas.
- **Arquivos envolvidos:** `main.py`, `CadastroTerminalScreen.py`, services.

## MEL-012 — Autenticar terminal e WebSockets

**Status:** implementada — revisão de status em 25 de novembro de 2026. Credencial individual em HTTP e nos dois WebSockets, validada pelo backend (BUG-003, BUG-026).

- **Prioridade:** P1 antes de produção
- **Complexidade:** alta
- **Benefício:** impede personificação e vazamento/liberação cross-terminal.
- **Arquivos envolvidos:** provisionamento local, headers/handshake, backend Security/WebSocket/TerminalService.

## MEL-013 — Tornar sync transacional e completo

**Status:** implementada em 24 de agosto de 2026 para o contrato atual FULL/INCREMENTAL, incluindo UPSERT/REMOVE e cursor do backend.

- **Prioridade:** P1
- **Complexidade:** média
- **Benefício:** cache não fica parcial; desativações/tombstones e cursor são aplicados atomicamente.
- **Arquivos envolvidos:** `SyncService.py`, `DatabaseProdutos.py`, contrato backend.

## MEL-014 — Normalizar preço, quantidade e peso

**Status:** implementada — revisão de status em 25 de novembro de 2026. `Carrinho.total` usa `Item.subtotal()`; o valor cobrado continua sendo o do backend (BUG-018).

- **Prioridade:** P1
- **Complexidade:** média
- **Benefício:** linha, total visual e validação backend usam semântica consistente por unidade de medida.
- **Arquivos envolvidos:** `Item.py`, `Carrinho.py`, `terminal_screen.py`, DTO/item backend.

## MEL-015 — Logging estruturado e sanitizado

**Status:** implementada no fluxo ativo — revisão de status em 25 de novembro de 2026. `logging` com `orderId`/estágio, sem segredos (BUG-023); restam `print` só em código morto (MEL-020). Persistência dos logs no Raspberry implementada em 25 de novembro de 2026 (BUG-050).

- **Prioridade:** P1
- **Complexidade:** baixa
- **Benefício:** rastreia terminal/carrinho/Order/status sem imprimir QR, tokens, body sensível ou stack trace ao usuário.
- **Arquivos envolvidos:** todos os módulos com `print`, `except` e traceback.

## MEL-016 — Monitorar backend e estado da compra

**Status:** implementada — revisão de status em 25 de novembro de 2026. `InternetMonitor` verifica `API_URL` e não altera estado financeiro (BUG-022).

- **Prioridade:** P1
- **Complexidade:** média
- **Benefício:** offline/reconexão deixam de depender do Google e não alteram status financeiro localmente.
- **Arquivos envolvidos:** `InternetMonitor.py`, `main.py`, overlay, client HTTP/socket.

## MEL-017 — Persistir estado operacional mínimo

**Status:** implementada em 3 de outubro de 2026 (`c60514c`) — revisão de status em 25 de novembro de 2026. A tabela SQLite `active_payment` guarda `cartId`, `orderId`, `paymentId` e `paymentAttemptId`; o startup chama `restore_pending_payment` e reconcilia com o backend. Teste: `test_restart_restores_unresolved_attempt_with_all_correlation_ids`.

- **Prioridade:** P1
- **Complexidade:** média
- **Benefício:** reboot preserva IDs necessários à reconciliação sem transformar SQLite em fonte de verdade.
- **Arquivos envolvidos:** SQLite/migrations, checkout e startup.

## MEL-018 — Testes automatizados sem cobrança real

**Status:** cobertura de sincronização e heartbeat implementada em 24 de agosto de 2026; cobertura global continua evolutiva.

- **Prioridade:** P1
- **Complexidade:** média
- **Benefício:** protege scanner, carrinho, DTOs, timeout, reconexão e estados de pagamento.
- **Arquivos envolvidos:** nova suíte `tests/`, doubles HTTP/WebSocket, fixtures SQLite/Qt.

## MEL-019 — Remover confirmação manual financeira do PIX legado

**Status:** implementada — revisão de status em 25 de novembro de 2026. `PixScreen` removida; não há confirmação financeira manual (BUG-019).

- **Prioridade:** P1
- **Complexidade:** baixa após contrato correto
- **Benefício:** impede aprovação por ação do usuário.
- **Arquivos envolvidos:** `pix.py`, fluxo de status.

## MEL-020 — Revisar código morto em etapa isolada

**Status:** pendente — revisão de status em 25 de novembro de 2026. Ainda existem `ui/screens/login.py`, `Produtos.get_produtos_api` e os diretórios legados com `__pycache__` (BUG-025, BUG-052).

- **Prioridade:** P2
- **Complexidade:** baixa
- **Benefício:** reduz rotas/telas quebradas e configuração duplicada sem risco ao fluxo ativo.
- **Arquivos envolvidos:** `login_screen.py`, `teclado.py`, `Produtos.get_produtos_api`, URL hardcoded, imagens temporárias.

## MEL-021 — Menu local de configurações e reset recuperável

**Status:** primeira implementação concluída.

- **Prioridade:** P2
- **Complexidade:** baixa
- **Benefício:** substitui o encerramento oculto por uma área de manutenção explícita e permite voltar ao primeiro cadastro sem apagar configuração do backend.
- **Arquivos envolvidos:** `HoldToExitLabel.py`, `bemvindo.py`, `ConfiguracaoScreen.py`, `FactoryResetService.py`, `main.py`.

## MEL-022 — Design system central e adoção visual gradual

**Status:** concluída globalmente em 27 de agosto de 2026.

- **Prioridade:** P1 para novas telas; P2 para migração das telas estáveis.
- **Complexidade:** média.
- **Benefício:** uma única linguagem visual, estados previsíveis e menos QSS/hexadecimais duplicados sem uma reescrita ampla da interface.
- **Implementação:** todas as telas usam tokens/temas centrais; QSS duplicado foi removido; tipografia, touch targets, cards, loading e estados foram unificados.

## MEL-025 — Portrait e confirmação explícita

**Status:** implementada em 27 de agosto de 2026.

- layout prioritário `768x1360`, com landscape utilizável;
- lista rolável e total/ações fixos;
- confirmação visual antes do Point, sem cópia do carrinho;
- rotação Wayland opcional e não bloqueante em `start.sh`;
- pendência: validar saída, transform e calibração touch no hardware final.

## MEL-026 — Menu administrativo autenticado

**Status:** implementada em 28 de agosto de 2026.

- mesmo toque longo e mesma `ConfiguracaoScreen`;
- senha obrigatória de ambiente antes de qualquer opção;
- autorização descartada ao sair;
- reset preservado e nova opção `Fechar Terminal`;
- aviso para compra/pagamento ativo e shutdown cooperativo sem cancelamento financeiro local.

## MEL-028 — Grid de catálogo para o display físico

**Status:** implementada em 28 de agosto de 2026.

- prioridade para 3 colunas no display de 7 polegadas em `1024×600`;
- cards de 250–292 px calculados pelo viewport, sem coordenadas absolutas;
- segunda linha preservada por scroll vertical e scroll horizontal bloqueado;
- nomes em até duas linhas sem redução de fonte;
- total e ações fixos, com tipografia de compra/confirmação ampliada;
- cobertura automatizada e render visual exato em `1024×600`.

## MEL-029 — Lifecycle central do timeout de checkout

**Status:** implementada em 28 de agosto de 2026.

- deadline global configurável, com 600 segundos em produção;
- evento único de expiração por geração;
- bloqueio imediato de scanner e ações de lista/confirmação;
- reset central pelo método já existente ou reconciliação financeira correlacionada;
- invalidação de callbacks antigos por tentativa, `cartId` e `orderId`;
- testes rápidos sem espera de dez minutos e sem chamada financeira real.

## MEL-030 — Wi-Fi no painel administrativo

**Status:** implementada em 28 de agosto de 2026; validação física no Raspberry pendente.

- reutiliza a autenticação e `ConfiguracaoScreen` existentes;
- `WifiService` concentra NetworkManager/`nmcli`, argv seguro e mensagens tipadas;
- senha segue por `stdin` do `nmcli --ask`, sem argv, persistência local ou log;
- `WifiWorker` protege a UI com timeouts de 3–18 s;
- página `1024×600` cobre estado/SSID/sinal/IP, redes deduplicadas e teclado com símbolos;
- manutenção offline continua autenticada e não duplica socket, sync ou heartbeat.

## MEL-031 — Orientação persistente pelo compositor

**Status:** implementada em 28 de agosto de 2026; validação física no Raspberry pendente.

- `DisplayService` detecta saída e usa `wlr-randr` em Wayland/wlroots ou `xrandr` em X11;
- UI administrativa oferece `HORIZONTAL`/`VERTICAL` e bloqueia durante compra/pagamento;
- worker e timeout de oito segundos evitam congelamento;
- orientação é gravada atomicamente em `APP247_DISPLAY_ORIENTATION_PATH` (padrão `data/display_orientation`) e reaplicada no `start.sh`;
- não há rotação de widgets, shell ou output hardcoded.

## MEL-023 — Coalescer invalidações de catálogo em tempo real

**Status:** implementada em 24 de agosto de 2026.

- **Prioridade:** P0.
- **Benefício:** eventos recebidos durante uma sincronização não abrem writers SQLite concorrentes nem são perdidos.
- **Implementação:** `SyncService.request_sync` usa lock, `sync_in_progress` e `sync_pending`; conexão/reconexão e `PRODUCT_SYNC_REQUIRED` passam pelo mesmo coordenador.
- **Cobertura:** vários eventos rápidos resultam na execução atual mais, no máximo, uma execução pendente.

## MEL-024 — Estado persistente de inicialização do catálogo

**Status:** implementada em 24 de agosto de 2026.

- **Prioridade:** P0.
- **Benefício:** impede usar cursor incremental quando o SQLite foi recriado, truncado ou nunca recebeu FULL.
- **Implementação:** marcador singleton e contagem ativa esperada na mesma transação de catálogo; inconsistência força FULL sem apagar cache antes da resposta.
- **Semântica de vazio:** FULL vazio é válido e inicializa contagem zero; produto da empresa sem `EstoqueCondominio` não aparece no Terminal.

## Ordem recomendada das correções

1. Congelar e testar o contrato de identidade; migrar `terminal.json`.
2. Criar o contrato seguro de catálogo disponível por terminal e migrar SQLite.
3. Definir tentativa/estado/idempotência e DTO de início Point.
4. Conectar cartão ao backend sem reset antecipado.
5. Publicar/consumir estados correlacionados e adicionar consulta após reconexão.
6. Centralizar rede fora da UI, logging e monitoramento.
7. Cobrir tudo com testes antes de remover legado.

## MEL-032 — Instalação validada e unidade systemd gerenciada

**Status:** implementada em 3 de outubro de 2026.

- prepara e ativa a mesma release em duas etapas sem sobrescrever o artefato;
- usa template próprio de produção e exige edição antes da ativação;
- instala a unidade com usuário, grupo e paths resolvidos pelo instalador;
- executa `daemon-reload`, habilita e inicia/reinicia o serviço;
- restaura o symlink anterior quando o diagnóstico pré-start falha;
- preserva modo de staging com `APP247_MANAGE_SYSTEMD=false`.

## MEL-033 — Diagnóstico operacional da instalação

**Status:** implementada em 3 de outubro de 2026.

`app247-terminal --check` agora verifica configuração e placeholders,
permissões do ambiente, segurança local, assets, diretório de dados, integridade
SQLite, credencial individual, health do backend e release ativa. O relatório
separa `OK`, `WARN` e `ERROR` e usa exit code para bloquear ativações inválidas.

## MEL-034 — Empacotamento oficial e verificável

**Status:** implementada em 4 de outubro de 2026.

- artefato `onedir` completo sob raiz versionada e arquitetura Debian detectada;
- tar razoavelmente reproduzível, `RELEASE_INFO.json`, manifesto, assinatura
  destacada e `SHA256SUMS`;
- assinatura/tamanho/hash/arquitetura/estrutura verificados antes da publicação
  local, reutilizando Ed25519 do updater;
- inspeção bloqueia segredos, credenciais, estado SQLite, fontes e caches;
- instalador standalone lê `VERSION`, preserva dados/configuração e mantém
  rollback/health-check da ativação;
- publicação remota continua deliberadamente fora do escopo.

## MEL-035 — Atalho e autostart da sessão gráfica

**Status:** implementada em 4 de outubro de 2026; validação física no Raspberry pendente.

- `install.sh --activate` cria o atalho exibido como `Terminal 24/7` e o
  autostart XDG da sessão;
- usuário gráfico vem de override, `SUDO_USER` ou `loginctl`, nunca de UID
  hardcoded;
- o launcher preserva Wayland/X11 e bloqueia outra instância quando a unit está
  ativa ou em ativação;
- grupo `app247`, diretórios setgid e `umask 0007` dão acesso operacional sem
  expor configuração, SQLite ou credencial a outros usuários;
- arquivo `.desktop` alheio nunca é sobrescrito silenciosamente.

## MEL-036 — Lifecycle gráfico pelo systemd de usuário

**Status:** implementada em 4 de outubro de 2026; validação física no Raspberry pendente.

- GUI PyQt não é mais iniciada por serviço systemd de sistema; a unit fica no
  home do usuário gráfico descoberto;
- launcher carrega env, espera Wayland/X11 válido e mantém lock; atalho e
  autostart usam `systemctl --user` e não criam cópia direta;
- limite de cinco partidas/minuto e orientação não fatal eliminam o loop de
  reinício causado por display indisponível;
- fechar pelo painel para serviços cooperativamente e finaliza `main` com
  código zero, o único que não reabre (`Restart=always` +
  `RestartPreventExitStatus=0`); crash, `pkill` ou Ctrl+C reabrem (BUG-063);
- dados compartilhados ficam no grupo `app247`; credencial continua privada
  (`0600`) e deve pertencer ao usuário gráfico.

## MEL-037 — Robustez de campo do Raspberry

**Status:** proposta em 17 de outubro de 2026; ver [[auditoria-2026-10]].

- ~~recuperar `terminal.json` inválido e gravá-lo com `fsync` (BUG-046)~~ — implementado em 17/10/2026 com quarentena e reativação por serial;
- ~~política persistente de Wi-Fi sem economia de energia~~ — implementado em 17/10/2026 pelo instalador (NetworkManager `conf.d`);
- ~~tratar `SIGTERM` com encerramento cooperativo dentro de `TimeoutStopSec` (BUG-047)~~ — implementado em 17/10/2026 (ponte de sinais + orçamento único de 20 s);
- ~~ping/pong no socket de pagamento (BUG-049)~~ — implementado em 25 de novembro de 2026;
- ~~logs persistentes e rotativos sem segredos (BUG-050)~~ — implementado em 25 de novembro de 2026 (`/var/lib/app247/logs/terminal.log`);
- ~~reinício automático de heartbeat/listener ao voltar a `OPERATIONAL` (BUG-048)~~ — implementado em 2 de novembro de 2026 (`9c7fd81`, release 1.0.4).


## MEL-038 — Layout responsivo à orientação do display

**Status:** implementado em 17 de outubro de 2026; corrige BUG-056 ([[auditoria-bugs]]).

- perfil compacto por largura lógica da tela (`ui/responsive.py`), não por tamanho de widget;
- widgets que mudam de arranjo assinam `follow_layout_profile` com método próprio (desconexão automática ao destruir);
- novas telas devem caber em `600×1024` e em `1024×600`; `tests/test_portrait_screens.py` é o gate;
- telas com teclado e estados de pagamento também cabem em `1024×600` deitado (gate de paisagem no mesmo teste).


## MEL-039 — Reduzir o consumo de CPU com o Terminal ocioso

**Status:** implementado em 25 de novembro de 2026 (`BrandLogo` em `ui/brand.py`); medição no display do Pi pendente.

- parado no Bem-vindo, o app gastava cerca de 10% de um núcleo do Pi 4 de forma constante;
- origem medida no Pi (offscreen, código com as duas primeiras mudanças abaixo): animação do logo ~3,2 pontos, relógio ~0,5, resto ~0,5. Com a pintura do logo desligada o custo quase não caía: o caro era o Qt repintar o fundo do cartão (gradiente e borda) atrás do logo transparente a cada degrau;
- mudanças, sem alterar o visual (curva InOutSine, período de 2,4 s, 16 degraus, crescimento de 5%):
  - QTimer de 50 ms no lugar da animação a 60 Hz (nunca pula degrau);
  - os 17 degraus são escalados uma vez e guardados; a pintura só copia o quadro;
  - o logo animado fotografa uma vez o fundo da página atrás dele e pinta opaco (`WA_OpaquePaintEvent`), então o Qt não repinta o cartão; a foto é refeita ao mudar de tamanho, de lugar ou ao reaparecer. Sem fundo opaco (página transparente), continua no modo transparente. Logos estáticos não mudaram;
- comparação pixel a pixel com o código anterior no Bem-vindo em retrato: idêntico no degrau 0; nos degraus maiores, mesmo tamanho e posição, um pouco mais nítido (escala direta do PNG em vez de ampliar a imagem já reduzida);
- medido na máquina de desenvolvimento (offscreen): 2,2% → 0,9% antes da foto do fundo; no Pi (offscreen): ~5,4% → ~3,7% antes da foto do fundo;
- testes em `tests/test_brand_kit.py` (curva, quadros em cache, fundo opaco e modo transparente).


## MEL-040 — Abrir a confirmação da compra mais rápido

**Status:** proposta em 25 de novembro de 2026; medida em [[hardware-desempenho]].

- abrir a confirmação com 40 itens leva cerca de 165 ms no Pi 4, a operação mais lenta da compra;
- é a que mais piora com CPU lenta (431 ms a 40% do núcleo, 1,26 s a 25%);
- investigar a montagem da lista; reaproveitar widgets entre aberturas é o candidato óbvio.

