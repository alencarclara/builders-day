# Ligação ao paciente quando a unidade fecha

Quando a decisão vigente da unidade é de nível alto ou crítico, um agente liga para quem perde o atendimento, explica, responde às perguntas e sai da ligação com o caso resolvido: atendimento remarcado, paciente encaminhado hoje a outra unidade aberta, ou equipe avisada para procurá-lo. A conversa é livre (o modelo redige cada fala); o que o agente pode fazer por ela é fechado e conferido em código.

Os pacientes são fictícios. O telefone que toca é o de quem informa o próprio número no teste, e o número não é gravado no banco.

## Peças

| Arquivo | Papel |
|---|---|
| `backend/app/agente/ligacao.py` | Motor de turnos: `iniciar` (primeira fala), `responder` (fala do paciente entra, fala do agente sai), `estado` (transcrição e resultado). A conversa fica salva como fase `L` |
| `backend/app/agente/prompts/ligacao.md` | Como falar ao telefone, roteiro e julgamento |
| `backend/app/ferramentas/ligacao.py` | As seis ferramentas e os freios |
| `backend/app/clients/telefonia_twilio.py` | Discagem pelo Twilio e TwiML (`<Say>` ou `<Play>`, `<Gather input="speech">`) |
| `backend/app/clients/voz_elevenlabs.py` | Voz do ElevenLabs: texto da fala vira MP3, guardado em memória sob id aleatório |
| `backend/app/api/ligacao.py` | Rotas, webhooks de voz e a página de ligação simulada |

## Ferramentas e freios

`horarios_livres`, `outras_unidades`, `marcar_horario`, `encaminhar_para_unidade`, `passar_para_equipe`, `encerrar_ligacao`.

- Só existe ligação com decisão vigente alto ou crítico (rota devolve 409 fora disso).
- `marcar_horario` só aceita horário devolvido por `horarios_livres` nesta ligação.
- `encaminhar_para_unidade` só aceita unidade aberta, que oferece o serviço e sem tiroteio recente perto.
- `encerrar_ligacao` só depois de o caso estar resolvido por uma das três saídas.
- Falha do modelo, 16 falas sem resolver ou silêncio repetido: a ligação termina com a equipe avisada (`FALA_DE_CONTINGENCIA`).
- A fala do paciente entra como dado transcrito, entre aspas angulares; não muda o papel do agente.
- O agente fala do atendimento, não da segurança do trajeto: quem avalia a segurança é a unidade.
- Cada desfecho gera um aviso com `canal: "ligacao"` (ao paciente, com data ou link do mapa; ou à equipe).

## Rotas

| Rota | Uso |
|---|---|
| `POST /atendimentos/{id}/ligacao` `{telefone?}` | Abre a ligação. Com telefone e Twilio configurado, o telefone toca; sem isso, devolve `pagina` (ligação simulada). Conta no limite de execuções |
| `GET /ligacao/{id}` | Página de ligação simulada no navegador (voz do navegador, microfone ou texto), rotulada como simulação |
| `GET /ligacao/{id}/estado` | Transcrição, resultado e se encerrou; o front mostra isso ao gerente |
| `POST /ligacao/{id}/fala` `{texto}` | Fala do paciente por texto |
| `GET /voz/audio/{id}.mp3` | Áudio de uma fala do agente (ElevenLabs); 404 se o id não existe ou já saiu do cache |
| `POST /voz/{id}/inicio`, `/fala`, `/continua` | Webhooks do Twilio; respondem TwiML. Se o modelo passar de 8 s, o paciente ouve "só um instante" |

## Ligação agendada (simulação do Twilio no celular)

Sem conta do Twilio nenhum telefone toca. O gerente agenda a ligação para uma hora de hoje; quem testa abre `/l/{codigo}` no próprio celular e, na hora, a página toca (campainha por WebAudio e vibração), atende e conversa com o agente como na ligação simulada, com a voz do ElevenLabs quando configurada. A página avisa que é simulação. Nenhum número é pedido.

| Rota | Uso |
|---|---|
| `POST /atendimentos/{id}/ligacao-agendada` `{hora: "HH:MM"}` | 201 `{id, codigo, hora, status: "agendada", pagina}`. 404 atendimento inexistente; 409 unidade fora de alto/crítico ou já há ligação agendada/tocando; 422 hora inválida ou mais de 1 min no passado. Não chama o modelo; limite próprio por IP |
| `GET /unidades/{id}/agenda` | Cada item ganha `ligacao_agendada`: `null` ou `{codigo, hora, status, pagina}`, a mais recente |
| `GET /l/{codigo}` | Página do celular: botão "Ativar para receber a ligação" (libera som e pede Wake Lock), contagem, tela de chamada, conversa |
| `GET /l/{codigo}/estado` | `{status, hora, agora, unidade, paciente, servico, ligacao_id}` |
| `POST /l/{codigo}/atender` | Só tocando (30 s de folga antes da hora). Confere de novo o nível, conta no limite de execuções, abre a ligação e devolve `{ligacao_id, fala, audio_url?}`. Depois a página usa `/ligacao/{id}/fala` e `/estado` |
| `POST /l/{codigo}/cancelar` | Recusar ou cancelar; só agendada ou tocando |

Status: `agendada` (antes da hora), `tocando` (da hora até 15 min depois), `perdida` (passou sem atender), `atendida`, `cancelada`. Só `agendada`, `atendida` e `cancelada` ficam gravados (tabela `ligacoes_agendadas`, hora em UTC); os outros saem do relógio da plataforma. O código tem 8 caracteres sem 0/O e 1/I.

## Twilio (conta de teste)

Variáveis no Railway: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` (número com voz, `+1...`), `BASE_URL` (`https://www.lepv.online`) e, opcional, `TWILIO_VOZ`. Na conta de teste o Twilio só liga para números verificados no painel e abre a ligação com um aviso próprio em inglês.

## Voz (ElevenLabs)

O ElevenLabs é só a voz: o agente continua escrevendo cada fala e o Twilio continua discando e ouvindo. Variáveis: `ELEVENLABS_API_KEY` (liga a voz), `ELEVENLABS_VOICE_ID` (padrão `nTlnHbWVNC3Uiuychvrv`, voz em português da biblioteca pública) e `ELEVENLABS_MODELO` (padrão `eleven_flash_v2_5`, o de menor latência com português). Saída MP3 22,05 kHz a 32 kbps.

- Telefone: com áudio, o TwiML usa `<Play>` com a URL absoluta do MP3; sem chave ou com falha da síntese, volta ao `<Say>` de antes.
- Latência: a primeira fala é sintetizada ao abrir a ligação, antes de discar. As seguintes são sintetizadas na mesma tarefa que gera a fala, então os 8 s de espera do webhook cobrem modelo e voz juntos. "Só um instante" e a fala de contingência são geradas uma vez, em segundo plano, e o webhook só usa o áudio se já estiver pronto. A síntese tem tempo limite de 4 s e textos acima de 600 caracteres ficam com `<Say>`.
- Página simulada: `/fala`, `/estado` e a abertura da ligação devolvem `audio_url` quando há voz; a página toca com `Audio()` e cai na voz do navegador se não houver áudio ou a reprodução falhar. Se o navegador bloquear o som antes do primeiro clique, aparece o botão "Ouvir".
- Os áudios ficam só em memória (últimos 300); reiniciar o serviço apaga todos.

## Medido em 28/11 (dados sintéticos, GLM 5.3, esforço baixo)

Conversa de 5 falas do paciente (pergunta o motivo, pergunta de outra unidade e ônibus, pede manhã, escolhe): 9 chamadas ao modelo, cerca de 3 s por fala (pior 5,5 s), US$ 0,0024 a ligação. Repetir: `python -m tests.manual_ligacao` (ou `conversar` para digitar as falas).

Não verificado: ligação telefônica real pelo Twilio (falta a conta); qualidade do reconhecimento de fala em português na linha.

### Endereço único no celular

`GET /ligacao` é a página do celular sem código: ela pergunta a `GET /ligacao-agendada/proxima` qual é a próxima ligação agendada (a de hora mais cedo que ainda vai tocar ou está tocando) e toca na hora. O campo `pagina` do agendamento aponta para ela. `/l/{codigo}` continua valendo para uma ligação específica.
