# Copiloto do Programa Acesso

Projeto do Builders Day Rio (Trilha Aberta), entrega em 28/11/2026 às 17h30. Um agente ajuda o gerente de Clínica da Família a decidir o nível de risco da unidade quando há tiroteio por perto, cuida de quem dependia dela e avisa equipe e pacientes.

## Antes de qualquer mudança

1. Leia [docs/REGRAS.md](docs/REGRAS.md) inteiro. Ele traz os portões do hackathon que desclassificam, os freios do agente e as práticas do backend. Toda mudança de código, dado, prompt ou dependência segue essas regras.
2. Consulte [docs/PLANO.md](docs/PLANO.md) quando precisar de: decisões já tomadas (seção 0), ferramentas do agente (2.2), contrato da API (2.5), prioridades e horários (4), checklist de entrega (5).

## Índice dos documentos

Abra o documento quando a tarefa tocar o assunto dele.

| Documento | Abra quando for |
|---|---|
| [docs/REGRAS.md](docs/REGRAS.md) | Mudar qualquer código, dado, prompt ou dependência. Portões do hackathon, freios do agente, práticas do backend |
| [docs/PLANO.md](docs/PLANO.md) | Conferir uma decisão já tomada (seção 0), as ferramentas e os freios do agente (2.2), a regra-guarda (2.3), o contrato da API (2.5), prazos (4) ou o checklist de entrega (5) |
| [docs/MODELOS.md](docs/MODELOS.md) | Escolher ou trocar modelo, provedor ou reserva; estimar custo; investigar erro do modelo no deploy. Traz o que foi medido em cada modelo |
| [docs/PLATAFORMA.md](docs/PLATAFORMA.md) | Mexer em rotas, banco, clientes externos ou deploy; saber o que o agente espera da plataforma (rota, localizar, envio de avisos, prazo de pendência, custo no deploy) |
| [docs/REMARCACAO.md](docs/REMARCACAO.md) | Mexer na remarcação pelo paciente: ofertas de horário, link, página do paciente, fase de resposta |
| [docs/LIGACAO.md](docs/LIGACAO.md) | Mexer na ligação ao paciente: conversa por voz, ferramentas e freios da ligação, rotas de voz, Twilio |
| [docs/fluxo-agentico.html](docs/fluxo-agentico.html) | Explicar o fluxo do agente a alguém. Fluxograma interativo; as duas imagens `.png` ao lado são exportações dele |

Código que vale a pena conhecer antes de mexer no agente: `backend/app/contratos.py` (a costura entre agente e plataforma), `backend/app/agente/loop.py` (o loop e as entradas), `backend/app/ferramentas/` (ferramentas e freios), `backend/tests/casos_reais.py` (casos com o modelo real; gastam crédito).

## Git: branch primeiro, merge na `main` depois

Todo trabalho sobe numa branch e só então entra na `main`. Assim duas pessoas editando ao mesmo tempo resolvem o conflito na própria branch, e a `main` continua publicável no Railway.

1. Parta da `main` atualizada: `git switch main`, `git pull`, `git switch -c <frente>/<assunto>`. As frentes são `agente`, `plataforma`, `front`, `dados` e `docs`; por exemplo, `agente/fase-b`.
2. Faça commits pequenos na branch e envie com `git push -u origin <branch>`.
3. Antes de integrar, traga a `main` para a branch (`git fetch origin`, `git merge origin/main`), resolva os conflitos ali e rode os testes.
4. Integre: `git switch main`, `git pull`, `git merge --no-ff <branch>`, `git push`. Depois confira `/saude` no Railway.
5. Mantenha a branch curta: integre a cada entrega que funciona, várias vezes por dia. Uma branch parada por horas é onde os conflitos nascem.

## Comandos

- Subir: `docker compose up --build`
- Testar: `docker compose run --rm api pytest`
- Preparar dados: `docker compose run --rm api python ../scripts/preparar_dados.py` (a imagem copia `scripts/` para `/app/scripts`)

## Ao terminar uma tarefa

Confira o critério "Pronto significa" (REGRAS, seção 6) e marque o item nos checklists do PLANO.
