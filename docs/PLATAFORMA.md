# Plano da plataforma (Clara)

Frente: backend sem o agente. Pastas: `backend/app/api/`, `clients/`, `db/`, `clock.py`, `Dockerfile`, `docker-compose.yml`.
Divisão do time: PLANO, seção 3. Regras: REGRAS.md. Rotas: PLANO 2.5. Ciclo do agente e camadas de regra: ORQUESTRACAO.md (branch `docs/orquestracao`).

## O que já existe (atualizado às 12h25)

- `backend/app/contratos.py`: a costura. O protocolo **`Plataforma`** tem hoje 25 métodos: fase A (unidades, tiroteios, relatos, decisões, execuções, passos, `localizar`), fase B (`obter_decisao`, `tem_pendencia_grave`, agenda, `remarcar`, `rota`, avisos, `agendar_reavaliacao`) e pausa e retomada (pendências, conversa).
- `backend/tests/fakes.py`: `PlataformaMemoria`, a versão em memória. **É a referência de comportamento** para a versão com SQLite.
- Agente (Milena): `loop.executar(gatilho, p)`, `loop.executar_fase_b(decisao_id, p)` e `loop.retomar(pendencia_id, resposta, p)`. A docstring de `Plataforma` diz quando a plataforma chama cada um.
- Esqueleto da plataforma (Clara, na `main`): `Dockerfile`, `docker-compose.yml`, `main.py`, `/saude`, `clock.py`.

## Banco: `PlataformaSQLite` (`backend/app/db/`)

- Uma classe que cumpre o protocolo `Plataforma`, com `sqlite3` da biblioteca padrão.
- **Decisões só recebem acréscimos.** Aprovar, mudar, descartar e substituir viram linhas em `decisoes_eventos`; o status atual é o do último evento. O id da decisão não muda, e é ele que vai para `executar_fase_b`.
- **Teste de contrato:** os mesmos testes rodam contra `PlataformaMemoria` e `PlataformaSQLite`. Mais um teste roda o agente de verdade (com modelo falso) sobre o SQLite.
- `localizar` e `rota` devolvem `None` até existir `clients/maps.py`. O contrato já prevê isso: o agente usa linha reta.

## Fogo Cruzado (`backend/app/clients/fogo_cruzado.py`)

Da documentação da API v2 (api.fogocruzado.org.br/docs):
- Base `https://api-service.fogocruzado.org.br/api/v2`. Login em `POST /auth/login` com `email` e `password`; token JWT em `data.accessToken`, válido por `expiresIn` segundos; `POST /auth/refresh` renova.
- `GET /occurrences` filtra por estado (`idState`, que vem de `GET /states`), cidade e datas (`initialdate`, `finaldate`), com páginas (`page`, `take`). **Não filtra por raio:** a plataforma baixa as ocorrências do estado na janela, grava no cache e filtra a distância no banco.
- Latitude e longitude chegam como texto; vítimas são uma lista (`victims`), sem contagem pronta; ação policial em `policeAction`.
- **Conferir na primeira chamada real:** o fuso de `date` (a documentação diz Brasília, mas o exemplo vem com `Z`) e o tamanho máximo de `take`.

## Combinar com a Milena (pontos abertos)

1. **`execucao_id` antes de o agente rodar.** `executar` cria a execução e só devolve o id no fim. A rota `POST /relatos` precisa devolver o id na hora para o front abrir o SSE. Proposta: `executar` aceita um `execucao_id` já criado pela rota, e a rota roda o agente numa thread de fundo.
2. **Idempotência:** o mesmo gatilho não gera duas execuções. Proposta: a rota cuida disso antes de chamar o agente.
3. **Trava de envio:** `salvar_aviso` grava na caixa de saída; o envio real (e-mail, SMS) é da plataforma, que confere o status da decisão antes de mandar.
4. **Clínicas para o paciente (ORQUESTRACAO, M2):** quem descarta as clínicas em alto ou crítico e as com tiroteio perto do destino, a ferramenta ou a plataforma?

### Respostas da Milena (agente), 12h35

1. **`execucao_id` antes de o agente rodar: feito.** `loop.executar(gatilho, p, execucao_id=...)` e `loop.executar_fase_b(decisao_id, p, execucao_id=...)` aceitam um id já criado pela rota com `p.criar_execucao(gatilho)`. Sem o parâmetro, continuam criando sozinhas. Para a fase B, o gatilho é `Gatilho("fase_b", unidade_id, decisao_id=...)`.
2. **Idempotência: de acordo, fica na rota.** O agente não confere gatilho repetido.
3. **Trava de envio: de acordo.** O agente só chama `salvar_aviso`, e só roda a fase B com a decisão `vigente` (`executar_fase_b` levanta `ValueError` se não estiver). O envio real e a conferência do status antes de mandar são da plataforma.
4. **Clínicas para o paciente (M2): é a ferramenta.** `FerramentasB._aberta` descarta a unidade que não oferece o serviço, a que está em alto ou crítico (`decisao_vigente`), a que tem fechamento esperando aprovação (`tem_pendencia_grave`) e a que a regra-guarda põe em alto ou crítico agora (tiroteio recente perto). A plataforma só precisa responder a esses métodos com dado correto.

Outros pontos do contrato que valem saber:
- `obter_decisao` precisa devolver `nivel` (o que está valendo: o do gerente, se ele mudou) e `nivel_agente` (o proposto). A fase B avisa o agente quando os dois diferem.
- `finalizar_execucao` recebe `metricas` (chamadas ao modelo, tokens, custo, duração). O status `aguardando_humano` também passa por ela.
- `salvar_conversa` guarda um JSON grande (a conversa inteira do agente); é o que permite o `retomar`.
- Depois de `executar`, a rota olha as decisões daquela execução: as que saíram `vigente` com nível médio precisam de `executar_fase_b` em seguida. As pendentes esperam o gerente.

### Fogo Cruzado: o que a chamada real mostrou (conta do time, 12h30)

- **Login devolve 201,** não 200. O token vem em `data.accessToken`.
- **Estado do Rio:** `b112ffbe-17b3-4ad0-8f2a-2038745d1d14`. **Cidade do Rio:** `d1bf56cc-6d85-4e6a-a5f5-0ab3f4074be3` (`GET /cities?stateId=...&cityName=Rio de Janeiro`). O filtro por cidade é `idCities`.
- **`take=200` funcionou.** A resposta traz `pageMeta` com `itemCount`, `pageCount` e `hasNextPage`.
- **Volume:** 24/01/2025 tem 18 registros no estado e 17 na cidade do Rio, 16 deles com ação policial. Nos últimos 7 dias, a cidade teve de 2 a 7 registros por dia. **Hoje, até 12h30, zero.**
- **Fuso de `date`: provavelmente é horário de Brasília com um `Z` no fim, e não UTC.** Indício: os 16 registros com ação policial de 24/01/2025 se concentram entre `04:30` e `07:40`, o que bate com uma operação ao amanhecer em horário local (as clínicas adiaram a abertura das 7h). Se fosse UTC, seriam 01:30 a 04:40 locais. Não é prova. **Isso muda o resultado da regra** ("3h antes da abertura"), então vale conferir com um registro de horário conhecido antes do backtest.
- **Atualização das 13h: o fuso é horário de Brasília.** Os dados da frente de dados (`data/tiroteios_2025-01-24.json`) já foram convertidos assim, e o placar confirma: lidos como horário local, os tiroteios com ação policial entre 04:30 e 06:26 ficam a menos de 1,3 km das seis clínicas citadas pela CNN. `Z_E_HORA_DE_BRASILIA` já está `True` em `clients/fogo_cruzado.py` (commit `ef40928`, 12h37), e uma chamada real às 13h10 confirmou: a primeira ação policial de 24/01/2025 sai como 04:30 em Brasília.
- **Para a página Validação, além de `app.regra.placar.placar_do_dia()`:** `app.agente.backtest` tem `rodar_agente()` (o agente contra o gabarito, com chamadas reais; cerca de 5 minutos para as 6 citadas e 8 controles, então roda em segundo plano) e `comentar_erros()` (o agente analisa os erros da regra e sugere ajuste, sem aplicar). Sem argumentos, os dois usam os arquivos de `data/`. A última execução real está gravada em `data/placar_agente_2025-01-24.json`, com `executado_em`; a tela pode mostrar esse resultado com a hora e oferecer o botão para rodar de novo.
- **Campos:** `latitude` e `longitude` como texto; `victims` é lista; `policeAction` e `agentPresence` são booleanos; há também `neighborhood`, `locality` e `address`, que não devem ir para a tela nem para os avisos (regra do produto: nada de bairro).

## Combinar com o Marcell

| O quê | Até |
|---|---|
| `Dockerfile` e `PORT` prontos para ligar o Railway; volume montado em `/data` | 12h15 |
| Lista de variáveis do `.env.example` (nomes, sem valores) para o painel do Railway | 12h15 |
| Mock JSON de cada rota da seção 2.5 em `backend/app/api/mocks/` | 12h45 |

## Com o time

- **Quem faz os dados** (CNES, gabarito, pacientes fictícios)? Proposta: a Clara faz a parte do Fogo Cruzado em `scripts/preparar_dados.py` (cache de 24/01/2025), porque usa o mesmo cliente.
- **Quem cria as contas** Google, Resend e Twilio.

## O que as regras do evento pedem desta frente

- **O júri pergunta sobre o código.** Cada módulo daqui precisa ser explicável pela Clara: por que SQLite, como funciona a reserva, onde fica a trava.
- **Commits depois das 17h30 não valem**, nem os de agente. O código congela às 17h00.
- **Um terceiro testa sozinho, no deploy.** Toda rota responde com dado útil mesmo sem chave: `origem: cache` ou `sintetico`, nunca 500.
- **Engenharia nota 5 pede integração.** `GET /decisoes.csv` e o registro de decisões são o gancho com a Plataforma Digital AMS da Cruz Vermelha. Diga isso no README.

## Blocos

### Até 12h15: esqueleto no ar
- [x] `backend/requirements-plataforma.txt` (fastapi, uvicorn) e `backend/requirements.txt` incluindo os dois; linhas novas em "O que veio pronto"
- [x] `backend/app/main.py` com FastAPI, servindo `frontend/` como estático
- [x] `GET /saude`: versão e status de cada serviço (`ao_vivo`, `cache`, `sem_chave`)
- [x] `clock.py`: `agora()` em UTC, modo real e modo simulado
- [x] `Dockerfile` (Python 3.12 slim, `uvicorn` na `PORT`, diretório de trabalho `backend/` por causa do `pytest.ini`) e `docker-compose.yml` com recarga e `./data` montado
- [x] `.env.example`: acrescentar `PORT` e `DATABASE_PATH`
- [x] `docker compose run --rm api pytest` passando, incluindo os testes da Milena
- [x] Push e aviso ao Marcell

### Até 13h00: protótipo
- [x] `db/`: esquema e `PlataformaSQLite`, uma conexão compartilhada com trava
- [x] Teste de contrato contra `PlataformaMemoria`, e o agente (fases A e B, pausa e retomada) rodando sobre o SQLite
- [x] Carga de `data/` na subida (arquivos de exemplo até os dados reais chegarem)
- [x] `clients/fogo_cruzado.py`: login com `FOGO_CRUZADO_EMAIL` e `FOGO_CRUZADO_PASSWORD`, renovação do token, tempo limite, nova tentativa, cache
- [x] Rotas: `POST /relatos`, `GET /painel`, `GET /decisoes/{id}`, `POST /decisoes/{id}/aprovar|mudar|descartar`
- [ ] Junção com o agente e teste no deploy

### Até 14h30: rastro e pendências
- [x] `GET /execucoes/{id}/stream` (SSE lendo `passos_agente`)
- [x] `GET /pendencias`, `POST /pendencias/{id}/responder` chamando `retomar`
- [x] `GET /avisos` (caixa de saída)
- [x] Idempotência e limites de custo (40 por hora no total, 10 por IP)

### Até 15h30: P0 completo
- [x] Reserva do Fogo Cruzado: API fora → cache com `origem: cache`; `/saude` mostra isso
- [x] Métodos da fase B no `PlataformaSQLite` (agenda, unidades abertas, remarcar, avisos)
- [ ] `clients/avisos.py`: caixa de saída com a trava de envio e a reserva "não enviado"
- [x] Testes dos clientes com respostas falsas (fora do ar, tempo limite, dado sujo)

### Até 16h30: P1
- [ ] E-mail pelo Resend
- [ ] `clients/maps.py`: geocodificação (`localizar`) e rota em transporte público, com limite por execução e reserva em linha reta
- [x] Agendador da reavaliação (APScheduler), chamando `executar` com gatilho `reavaliacao`
- [x] `GET /replay/placar` e `POST /replay/backtest` (sem trocar o relógio global; ver PLANO 2.5)
- [x] `GET /decisoes.csv`

### 16h30–17h00: congelar
- [ ] Teste no deploy numa aba anônima, seguindo o README
- [ ] `git log -p | grep -i key` sem nada
- [ ] `.env.example` e "O que veio pronto" em dia

## Se atrasar, corta nesta ordem

1. SMS (o ORQUESTRACAO já põe como P2)
2. Google Maps (a sugestão cai para a clínica mais próxima em linha reta)
3. Exportação CSV
4. Agendador (reavaliação só manual, por `POST /avaliacao/rodar`)

O que nunca se corta: `/saude`, cache do Fogo Cruzado, rótulo `origem`, aprovação em alto ou crítico, registro dos passos.


## Roteamento: o que o agente espera de `rota()` e `localizar()` (Milena, 13h30)

**Atualização das 14h00: os dois estão ligados** (branch `plataforma/rota-localizar`, feita pela Milena). `rota()` chama `clients/transito.rota` com o relógio da plataforma, e o GTFS é carregado em segundo plano na subida. `localizar()` usa `clients/geocodificacao.py` (Nominatim, sem chave; `GEOCODIFICACAO=0` desliga). Os dois entram pelo construtor de `PlataformaSQLite` (`rotas=`, `geocodificador=`) e devolvem `None` em qualquer falha. Conferido com dados reais: da CF Zilda Arns à CF Rodrigo Roig sai a linha 908 em cerca de 10 minutos. O texto abaixo é o que valia antes: os dois métodos devolviam `None`. O agente funciona assim (cai para linha reta e pergunta ao gerente), mas a fase B fica sem linha de ônibus no aviso ao paciente.

### `rota(origem, destino)`

- **Entrada:** dois pontos `(lat, lon)`. **Saída:** dicionário ou `None` quando não há rota.
- **Campos que o agente usa:** `duracao_min` (número; ordena as clínicas), `resumo` (texto curto com linha e ponto) e `origem` (`historico` para o GTFS, `ao_vivo` para o Google).
- **Já existe:** `clients/transito.rota(origem, destino, quando)` devolve esse formato com `origem: historico`. A ligação é chamar essa função dentro de `PlataformaSQLite.rota()`, passando o relógio da plataforma (`self._agora()`), para valer também com o relógio simulado.
- **Quem chama:** a ferramenta `melhor_clinica_e_rota`, no máximo 6 vezes por atendimento (as unidades abertas mais próximas). Antes desta mudança eram todas as unidades em 15 km.
- **Cuidados:**
  - a primeira chamada lê o GTFS e leva cerca de 20 s: carregar na subida do servidor (`transito.carregar()`), fora da execução do agente;
  - só há linhas diretas, então muitos pares devolvem `None`; está certo, o agente ordena por linha reta;
  - devolver `None` em vez de levantar exceção (a ferramenta captura, mas o passo fica registrado como falha);
  - o `resumo` é copiado para o aviso ao paciente: sem bairro e sem nada sobre segurança do trajeto. Linha e nome de ponto podem. O resumo atual do GTFS atende;
  - a origem hoje é a própria unidade fechada, porque a agenda fictícia não tem coordenada de paciente. Se a agenda ganhar `lat` e `lon`, a rota passa a sair de lá sem mudar nada.
- **Se a chave do Google chegar:** Google primeiro, GTFS de reserva, `None` por último; mesmo formato com `origem: ao_vivo`; cache por par de pontos e limite de chamadas por execução.

### `localizar(texto, perto)`

- **Entrada:** a descrição do lugar citada no relato e o ponto da unidade. **Saída:** `lat`, `lon`, `descricao`, e `ambiguo: True` quando houver mais de um lugar plausível; `None` quando não achar.
- Busca restrita a cerca de 2 km de `perto`.
- Sem chave do Google, o Nominatim do OpenStreetMap resolve: uma consulta por segundo, cache no banco, e uma linha em "O que veio pronto".
- O texto vem de um relato público: mandar ao geocodificador só a descrição do lugar.

### Como saber que funcionou

- Referência de comportamento: `PlataformaMemoria` em `backend/tests/fakes.py`.
- Teste com dado real: rota entre duas unidades de `data/unidades.csv` devolve linha e duração, ou `None` sem erro.
- No ciclo: depois de aprovar um nível alto, o aviso ao paciente em `GET /avisos` cita a linha.

## Envio de avisos e prazo de pendência: o que o agente espera (Milena, 14h00)

Achados do portão com chamadas reais (`backend/tests/casos_reais.py`, caso `clinica_fecha_no_meio`):

- **Só enviar avisos de execução `concluida`.** Durante a fase B o agente grava avisos na caixa de saída e ainda pode corrigi-los: no teste, a clínica de destino fechou depois de dois encaminhamentos, e o agente chegou a perguntar ao gerente se dava para "segurar o envio". A conferência (`conferir_resultado`) só passa com tudo certo, e a execução só fica `concluida` depois dela. Enviar antes disso manda paciente para unidade fechada.
- **Por público e por atendimento, vale o aviso mais recente.** Para corrigir, o agente redige outro; o anterior fica no registro e não deve ser enviado.
- **`GET /avisos` pode marcar isso:** um campo como `situacao` (`aguardando_conferencia`, `pronto`, `substituido`, `enviado`, `nao_enviado`) deixa a tela honesta sobre o que saiu de fato.
- **Prazo da pendência:** `loop.expirar_pendencia(pendencia_id, plataforma)` encerra a espera e leva a execução para revisão manual; na fase A, a unidade fica com o nível da regra. A plataforma escolhe o prazo (sugestão: 15 minutos no ao vivo) e chama a função, por exemplo no mesmo laço que dispara as reavaliações. Depois dela, `retomar` com aquela pendência levanta `ValueError`.
- **Revisão final da fase A:** antes de encerrar, o código confere se alguma unidade do escopo a até 1,5 km da unidade do gatilho tem sinal de risco pela regra e ficou sem decisão; se houver, devolve a lista ao agente uma vez. Para a plataforma não muda nada, mas a execução pode levar uma rodada a mais.

## Custo dos modelos no deploy (Milena, 14h25)

- **O Railway precisa de duas chaves de modelo:** `ANTHROPIC_API_KEY` (fase A, que pensa o nível) e `OPENROUTER_API_KEY` (fase B, resposta do paciente e comentário do placar, em modelos chineses). Com uma só, o agente funciona, mas tudo roda no provedor que tiver chave.
- **A chave do OpenRouter tem limite de US$ 5 por dia, e o deploy gasta dela.** Às 14h20 estava em US$ 1,52. Antes da troca de modelos, cada execução pelo OpenRouter custava de US$ 0,12 a US$ 0,19 (Opus); agora uma fase B custa menos de um centavo.
- **Teto no código:** `AGENTE_TETO_OPENROUTER_USD` (em dólares; padrão 5, o limite diário da chave; 0 desliga). O agente confere o gasto real da chave no OpenRouter no máximo uma vez por minuto. Passou do teto, o OpenRouter deixa de ser chamado: a tarefa segue na Anthropic, se houver chave, ou a execução vai para revisão manual.
- **O agendador gasta sozinho.** Toda fase B marca uma reavaliação; a reavaliação roda a fase A; se o nível continuar em médio ou mais, vem outra fase B e outra reavaliação. Enquanto houver unidade acima de baixo no banco do deploy, o ciclo se repete sem ninguém olhar. Para a demo isso é o comportamento desejado. Fora dela, `AGENDADOR=0` desliga, e `LIMITE_EXECUCOES_HORA` limita.
- **Médio mantido não refaz a fase B.** Se a reavaliação mantém a unidade em médio e a fase B da decisão anterior chegou a `concluida`, `servicos._fase_b_das_medias` não roda outra: agenda a próxima reavaliação no `reavaliar_em` da nova decisão e grava o passo `fase_b_dispensada` na execução da fase A, para o registro dizer por que não saiu aviso. Se a fase B anterior terminou em revisão manual ou não terminou, roda de novo. Mudança de nível e aprovação do gerente seguem rodando a fase B; `POST /decisoes/{id}/mudar` para o nível que já vale devolve 409.
- **Variáveis antigas que o código não lê mais:** `AGENTE_MODELO` e `AGENTE_MODELOS_RESERVA` (globais). Valem agora as por tarefa: `AGENTE_PROVEDOR_<TAREFA>`, `AGENTE_MODELO_<TAREFA>`, `AGENTE_RESERVA_<TAREFA>`, `AGENTE_EFFORT_<TAREFA>`, com `FASE_A`, `FASE_B`, `RESPOSTA` e `COMENTARIO`. `AGENTE_PROVEDOR` (global) ainda força um provedor para todas as tarefas; se estiver como `openrouter` no Railway, a fase A roda em `qwen/qwen4-max` em vez do Claude.

## Agendador: prazo da pergunta e gatilho de tiroteio novo (Milena, 15h10)

Feito na branch `plataforma/gatilhos-do-agendador`, em `backend/app/servicos.py`, com testes em `backend/tests/test_gatilhos.py`. O laço do agendador (`iniciar_agendador`) agora roda três tarefas a cada volta; a falha de uma não impede as outras.

- **`expirar_pendencias_vencidas()`**: pergunta do agente sem resposta há mais de `PRAZO_PENDENCIA_MIN` minutos (padrão 15; 0 desliga) chama `loop.expirar_pendencia`. A execução vai para revisão manual; na fase A, a unidade fica com o nível da regra. A pendência é fechada com o gerente "sistema" e sai da lista de `GET /pendencias`.
- **`rodar_tiroteios_novos()`**: o gatilho "tiroteio novo" do fluxograma. A cada volta, consulta os tiroteios recentes (o que sincroniza com o Fogo Cruzado, no máximo a cada 2 minutos) e, para cada tiroteio que ainda não tinha visto, dispara a fase A para a unidade da atenção primária mais próxima, se ela estiver dentro do raio da regra-guarda. Só dispara quando a regra vê risco e a unidade não tem decisão valendo nesse nível nem proposta esperando o gerente. As vizinhas ficam com o agente, que as avalia na mesma execução.
  - A primeira volta depois que o servidor sobe só toma nota do que já existia: tiroteio anterior à subida não dispara.
  - Conta no limite de custo, na mesma cota das reavaliações. Se o limite estourar, o tiroteio fica para a volta seguinte.
  - `GATILHO_TIROTEIO=0` desliga. No relógio simulado (Validação) os dois ficam parados.
- **Custo:** cada tiroteio novo perto de uma clínica é uma fase A, que hoje roda no Claude Opus pela API da Anthropic. Em dia de operação, com vários registros seguidos, isso soma.

**Recuperação no boot** (`servicos.recuperar_execucoes_orfas()`, chamada em `ciclo_de_vida` antes do agendador; testes em `backend/tests/test_recuperacao.py`): o agente roda em threads do processo, e todo deploy reinicia o processo. Execução que estava `rodando` nessa hora não tem mais quem a termine, então vai para revisão manual pelo mesmo caminho das outras falhas (`loop._revisao_manual`), com o motivo "o serviço reiniciou durante a execução" e as métricas salvas na conversa. Na fase A, a unidade do gatilho fica com o nível da regra, salvo se já tinha decisão daquela execução, que é mantida. `aguardando_humano` não é tocada e continua retomável, e a ligação também não (ela fica `rodando` entre as falas). Falha numa execução vira log e não impede as outras nem a subida; uma linha de log diz quantas foram recuperadas. A conversa não é retomada do ponto em que parou.

## Envio real de avisos por e-mail (Milena, 15h25)

Branch `plataforma/envio-por-email`. SMS ficou fora por decisão do time.

- **`backend/app/clients/email_resend.py`**: `enviar(para, assunto, texto)` pelo Resend. Variáveis `RESEND_API_KEY` e `EMAIL_FROM`. Nunca levanta: devolve `{"enviado": bool, "id" | "motivo"}`.
- **`backend/app/envio.py`**: `enviar_avisos(p, execucao_id, para)`, com as travas em código: só execução `concluida`; por público e por atendimento vale o aviso mais recente; no máximo 12 avisos por pedido; cada aviso sai uma vez por destinatário. O texto leva um rodapé dizendo que é demonstração com dados fictícios.
- **Rota `POST /execucoes/{id}/enviar-avisos`** com `{"email": "..."}`: é o campo "receber os avisos deste teste" do PLANO 2.7. Os pacientes fictícios nunca são destinatários. Limite próprio: `LIMITE_ENVIOS_HORA` (30) e `LIMITE_ENVIOS_IP_HORA` (5).
- **Banco:** `marcar_envio(aviso_id, estado)`; a coluna `envio` do aviso passa a valer `caixa_de_saida`, `nao_enviado` ou `enviado:<endereço>`.
- **Domínio:** `avisos.lepv.online` já foi adicionado na conta do Resend e espera três registros de DNS na Hostinger (um TXT de DKIM e dois CNAME). Enquanto não forem criados, `EMAIL_FROM=onboarding@resend.dev` só entrega no e-mail de quem criou a conta do Resend.
- **Falta no front:** um campo de e-mail que chame a rota depois de a execução concluir, e mostrar o estado de envio de cada aviso. `GET /avisos` ainda devolve `origem: simulado` para tudo.

## Simulação de 24/01/2025 (aba Validação)

Cada clique em "Simular" abre uma simulação isolada (`backend/app/simulacoes.py`, rotas em `backend/app/api/simulacao.py`, tela em `frontend/src/Simulacao.tsx`): banco em memória só dela, com as unidades do CNES, os tiroteios do Fogo Cruzado de 24/01/2025 registrados até as 06:40 e a agenda fictícia, e relógio só dela, parado em 06:40. O agente roda de verdade (fase A, fase B e resposta do paciente, com o modelo de cada tarefa) e não vê o que aconteceu depois. O modo ao vivo não é tocado, e duas pessoas simulando não se misturam.

| Rota | Uso |
|---|---|
| `GET /simulacoes/clinicas` | Clínicas que podem ser simuladas (as do gabarito) e a hora inicial |
| `POST /simulacoes` `{unidade_id?}` | Abre a simulação e acorda o agente com o tiroteio mais próximo. Conta no limite de execuções |
| `GET /simulacoes/{id}` | Estado inteiro: relógio, tiroteios, execuções com passos, decisões com ofertas, perguntas, avisos, agenda e o que aconteceu de fato |
| `POST /simulacoes/{id}/decisoes/{decisao_id}/aprovar\|mudar\|descartar` | O gerente da simulação decide; aprovar e mudar disparam a fase B |
| `POST /simulacoes/{id}/pendencias/{pendencia_id}/responder` | Resposta a uma pergunta do agente |

A aba Validação mostra a Sala da gerente real sobre a simulação: com uma simulação aberta, o front manda `?sim=<id>` em toda chamada (`frontend/src/lib/api.ts`), um middleware (`backend/app/main.py`) põe o banco e o relógio dela no contexto da requisição (`backend/app/contexto.py`), e `servicos.plataforma()` e `clock.agora()` passam a responder por ela, inclusive no trabalho em fundo que a requisição dispara. Sem `?sim=`, tudo é ao vivo; simulação inexistente responde 410.

O link do paciente (`/r/{token}`) encontra a simulação pelo token. Limites: 12 simulações abertas, duas horas de vida cada. A tela rotula tudo: relógio simulado, tiroteios como dado histórico, pacientes fictícios. Medido em 28/11: fase A em 64 s, fase B em menos de 50 s, resposta do paciente em 6 s.

Não feito: avançar o relógio para a reavaliação das 09:00; envio de e-mail dentro da simulação.
