# Ligação ao paciente quando a unidade fecha

Quando a decisão vigente da unidade é de nível alto ou crítico, um agente liga para quem perde o atendimento, explica, responde às perguntas e sai da ligação com o caso resolvido: atendimento remarcado, paciente encaminhado hoje a outra unidade aberta, ou equipe avisada para procurá-lo. A conversa é livre (o modelo redige cada fala); o que o agente pode fazer por ela é fechado e conferido em código.

Os pacientes são fictícios. O telefone que toca é o de quem informa o próprio número no teste, e o número não é gravado no banco.

## Peças

| Arquivo | Papel |
|---|---|
| `backend/app/agente/ligacao.py` | Motor de turnos: `iniciar` (primeira fala), `responder` (fala do paciente entra, fala do agente sai), `estado` (transcrição e resultado). A conversa fica salva como fase `L` |
| `backend/app/agente/prompts/ligacao.md` | Como falar ao telefone, roteiro e julgamento |
| `backend/app/ferramentas/ligacao.py` | As seis ferramentas e os freios |
| `backend/app/clients/telefonia_twilio.py` | Discagem pelo Twilio e TwiML (`<Say>`, `<Gather input="speech">`) |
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
| `POST /voz/{id}/inicio`, `/fala`, `/continua` | Webhooks do Twilio; respondem TwiML. Se o modelo passar de 8 s, o paciente ouve "só um instante" |

## Twilio (conta de teste)

Variáveis no Railway: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` (número com voz, `+1...`), `BASE_URL` (`https://www.lepv.online`) e, opcional, `TWILIO_VOZ`. Na conta de teste o Twilio só liga para números verificados no painel e abre a ligação com um aviso próprio em inglês.

## Medido em 28/11 (dados sintéticos, GLM 5.3, esforço baixo)

Conversa de 5 falas do paciente (pergunta o motivo, pergunta de outra unidade e ônibus, pede manhã, escolhe): 9 chamadas ao modelo, cerca de 3 s por fala (pior 5,5 s), US$ 0,0024 a ligação. Repetir: `python -m tests.manual_ligacao` (ou `conversar` para digitar as falas).

Não verificado: ligação telefônica real pelo Twilio (falta a conta); qualidade do reconhecimento de fala em português na linha.
