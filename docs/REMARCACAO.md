# Remarcação agêntica: plano de implementação

Decisão da Milena às 13h50 de 28/11. Código congelado às 17h00. Segue [REGRAS.md](REGRAS.md) e o fluxo de branch do [AGENTS.md](../AGENTS.md).

## 1. O que muda

Hoje `remarcar_visitas` só marca o atendimento como "remarcado": não há nova data, o paciente não é avisado e não consegue responder. O novo fluxo resolve o caso de cada paciente até o fim.

1. A unidade passa a um nível que afeta atendimentos (decisão vigente).
2. Na fase B, o agente levanta quem ficou sem atendimento (`agenda_do_dia`).
3. Para cada paciente afetado, o agente monta uma **oferta**: os próximos horários livres da agenda, mais duas saídas fixas, "quero outra clínica próxima" e "não consigo em nenhum desses".
4. O sistema gera um **link com código único** para aquela oferta.
5. O agente redige o aviso (SMS e e-mail): uma frase sobre o que aconteceu e o link. A mensagem só chama a atenção; as opções ficam na página.
6. O paciente abre o link e escolhe.
7. A escolha vira um **gatilho** novo, e o agente age:
   - horário escolhido: grava a nova data na agenda e confirma;
   - outra clínica: escolhe a unidade aberta mais adequada (reaproveita `melhor_clinica_e_rota`), registra o encaminhamento e confirma;
   - não consigo: deixa um aviso para a equipe da unidade procurar o paciente (`passar_para_equipe`, canal `link`) e avisa o paciente que a equipe vai procurá-lo. O aviso fica na caixa de saída e não vence; a execução termina sem esperar ninguém. Antes era uma pergunta ao gerente (`pedir_humano`), que vencia em 15 minutos e sumia.
8. Oferta, escolha e o que o agente gravou ficam no registro.

Atendimento urgente que o agente decide encaminhar hoje continua no caminho atual (`melhor_clinica_e_rota` + aviso). A oferta vale para o que seria remarcado.

## 2. Etapas e corte

**Etapa 1 (obrigatória, alvo 15h30):** oferta com link, página com as opções, resposta voltando ao agente, que grava o resultado. O aviso aparece na caixa de saída do painel com o link clicável. Demonstra o ciclo inteiro sem depender de Twilio ou Resend.

**Etapa 2 (só com a etapa 1 no deploy):** SMS e e-mail reais, apenas para o contato que quem testa informou na tela.

Fora de escopo: integração com agenda real, lembretes, reenvio de link, mais de uma resposta por oferta.

## 3. Frente do agente

Pastas `backend/app/agente/`, `backend/app/ferramentas/`, testes.

- **`horarios_livres`** (nova, leitura): `unidade_id`, `servico`, `quantos` → próximos horários livres, do mais próximo ao mais distante, com `origem`.
- **`oferecer_remarcacao`** (nova, substitui `remarcar_visitas` no prompt): `atendimento_id`, `horarios` (2 a 4, vindos de `horarios_livres` nesta execução), `texto_aviso`. Cria a oferta, grava o aviso com o link e devolve o `oferta_id`. O link é montado pelo backend; o agente escreve o marcador `{link}` no texto.
- **Freios em código de `oferecer_remarcacao`:**
  - decisão vigente e atendimento afetado pelo nível (os mesmos de hoje);
  - cada horário oferecido precisa ter aparecido em `horarios_livres` nesta execução;
  - uma oferta aberta por atendimento;
  - o texto precisa conter `{link}`, caber em 160 caracteres depois de o link entrar, e passar pelos filtros que `redigir_aviso` já aplica (sem "caminho seguro", sem número longo).
- **`conferir_resultado`:** todo atendimento afetado tem encaminhamento com aviso **ou** oferta de remarcação. "Remarcado sem oferta" passa a ser falha.
- **Gatilho novo `resposta_paciente`** em `contratos.Gatilho`, com `oferta_id`. Entrada nova no loop: `agente.executar_resposta(oferta_id)`. Prompt próprio, curto (`prompts/resposta.md`), e três ferramentas:
  - `confirmar_remarcacao(oferta_id)`: só aceita o horário que o paciente escolheu, e só se ainda estiver livre; se foi ocupado, o agente consulta `horarios_livres` e faz nova oferta;
  - `melhor_clinica_e_rota` + `redigir_aviso` para "outra clínica";
  - `passar_para_equipe` para "não consigo" e para quando nenhuma unidade pode receber. Resultado da oferta: `{tipo: "equipe", aviso_id, atendimento_id}`.
- **Proteção contra injeção:** a escolha do paciente chega ao agente como um valor de uma lista fechada (`horario:<id>`, `outra_clinica`, `nao_consigo`), nunca como texto livre.
- **Prompt da fase B:** trocar "remarcar com `remarcar_visitas`" por "oferecer remarcação"; remover "paciente remarcado dispensa aviso próprio"; tirar qualquer "responda REMARCAR" e usar o link.
- **Testes:** oferta com horário não visto é recusada; texto sem `{link}` ou longo demais é recusado; conferência falha sem oferta; as três respostas levam às três saídas; horário ocupado gera nova oferta; código expirado ou já usado não dispara o agente.

## 4. Costura com a plataforma (`contratos.py`)

```
horarios_livres(unidade_id, servico, desde, quantos) -> list[Horario]   # Horario: id, unidade_id, servico, inicio
criar_oferta(atendimento_id, execucao_id, horario_ids, expira_em) -> {oferta_id, token, url}
obter_oferta(oferta_id) -> {atendimento_id, horarios, status, escolha, expira_em}
reservar_horario(horario_id, atendimento_id, execucao_id) -> bool        # False se já ocupado
concluir_oferta(oferta_id, resultado) -> None
```

A plataforma em memória dos testes (`backend/tests/fakes.py`) implementa as cinco.

## 5. Plataforma, front e dados (mínimo para a etapa 1)

- **Banco:** tabela `horarios` (livre ou ocupado) e tabela `ofertas` (token, atendimento, horários, status `aberta`/`respondida`/`expirada`, escolha, datas).
- **Token:** `secrets.token_urlsafe(32)`, um por oferta, expira em 48 horas, uso único. A resposta com token inválido, expirado ou já usado devolve a mesma mensagem genérica.
- **Rotas públicas:** `GET /r/{token}` mostra a página; `POST /r/{token}` recebe a escolha, grava e dispara `agente.executar_resposta`. Entram no limite de requisições por IP.
- **Página do paciente:** HTML simples servido pelo backend, para celular, sem login. Mostra o rótulo ("Paciente 12"), o serviço, a unidade, os horários como botões e as duas saídas. Rótulo visível de dados fictícios. Depois da escolha, uma tela de "recebemos, você receberá a confirmação".
- **Painel do gerente:** a caixa de saída mostra o aviso com o link clicável; a decisão mostra as ofertas e o estado de cada uma.
- **Dados:** horários livres fictícios para os próximos 5 dias úteis em cada unidade, gerados por script, com `origem: sintetico`.

## 6. Pronto significa

- Testes passando; `/saude` ok no Railway.
- No deploy: fechar uma unidade, aprovar, ver as ofertas na caixa de saída, abrir um link, escolher um horário e ver a agenda atualizada e o passo do agente no registro.
- As três saídas funcionam, e um token usado duas vezes é recusado.
- README: uma linha sobre a página do paciente e o que fica como próximo passo (agenda real, lembretes).

## 7. Como ficou (etapa 1 implementada)

Onde o código difere do plano acima, vale o código:

- **Agenda de horários livres:** não há script nem arquivo. `app/agenda_ficticia.py` gera os horários de cada unidade na primeira consulta, de forma determinística (5 dias úteis, cerca de um terço já ocupado), com `origem: sintetico`.
- **Token:** `secrets.token_urlsafe(12)` (96 bits, 16 caracteres) em vez de 32 bytes, para o link caber no SMS. Uso único, validade de 48 horas.
- **Texto do SMS:** limite de 92 caracteres sem o link (160 menos 68 reservados para o link), conferido antes de a oferta ser criada.
- **Oferta:** de 1 a 4 horários (o plano dizia 2 a 4), porque a unidade pode ter um só horário livre.
- **Sexta função no contrato:** `ofertas_do_atendimento`, usada pelo freio de uma oferta aberta por atendimento e pela conferência.
- **`remarcar_visitas` saiu** das ferramentas do agente. `Plataforma.remarcar` continua existindo e é chamada por `reservar_horario`.
- **Fase de resposta:** `app/ferramentas/resposta.py` e `prompts/resposta.md`. A execução só encerra com a oferta resolvida: `remarcado` (com aviso de confirmação), `encaminhado`, `nova_oferta` (o horário escolhido foi ocupado) ou `equipe` (pendência aberta).
- **Painel:** o repo não tem tela do gerente. Os dados estão nas rotas: `GET /decisoes/{id}` devolve `ofertas` (link, estado, escolha, resultado) e `GET /avisos` devolve o aviso com o campo `link`.
- **Limite por IP:** vale para o `POST /r/{token}`, que dispara o agente. O `GET` não conta.

Fora desta etapa: envio real por SMS e e-mail (etapa 2), reenvio de link e lembretes.
