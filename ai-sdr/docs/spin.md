# Roteiros SPIN (etapa 2.4)

O roteiro diz ao agente de voz **o que a empresa vende** e **o que descobrir** em cada
etapa do método SPIN:

| Etapa | Para quê |
|---|---|
| Situação (`situation`) | Entender o contexto atual do lead, sem perguntas óbvias. |
| Problema (`problem`) | Descobrir dificuldades e insatisfações. |
| Implicação (`implication`) | Explorar o impacto e o custo dessas dificuldades. |
| Necessidade de solução (`need_payoff`) | Levar o lead a dizer o valor de resolver. |

Cada etapa tem **objetivos** (pelo menos um) e **perguntas de referência** (opcionais;
o agente adapta, não lê). O roteiro também traz objeções com a resposta sugerida e
assuntos proibidos.

## Onde está cada parte

| Parte | Arquivo |
|---|---|
| Validação, rastreador de cobertura e instruções do agente | `packages/sdr_core/src/sdr_core/spin.py` |
| Versões e travas no banco | `supabase/migrations/20261217120000_roteiros_spin.sql` |
| API | `services/api/sdr_api/scripts/router.py` |
| Editor | `apps/web/src/app/o/[orgId]/roteiros/` |
| Uso na ligação | `services/voice/sdr_voice/spin_agent.py` |

## Versões

- Um roteiro nasce como **rascunho** (versão 1). Rascunho pode ser editado e excluído.
- **Publicar** uma versão despublica a anterior com o mesmo nome, na mesma transação.
  Só uma versão por nome fica publicada (índice único parcial no banco).
- A versão publicada é **imutável**: o banco recusa alterar o conteúdo ou excluí-la
  (gatilhos `spin_scripts_freeze_published` e `spin_scripts_no_delete_published`).
  Para mudar, cria-se uma nova versão (rascunho) a partir de qualquer versão.
- O nome não muda entre versões. Toda alteração entra na auditoria.

Assim, uma ligação sempre pode ser ligada à versão exata do roteiro que a guiou.

## Permissões

Todos os membros leem. Só `owner`, `admin` e `manager` criam, editam, publicam e excluem.
A API confere o papel; o RLS garante que uma empresa não enxerga roteiros de outra.

## API

| Método e rota | O que faz |
|---|---|
| `GET /orgs/{org}/spin-scripts` | Lista as versões e diz se o usuário pode editar. |
| `GET /orgs/{org}/spin-scripts/template` | Modelo inicial: objetivos genéricos, empresa e oferta em branco. |
| `POST /orgs/{org}/spin-scripts` | Cria a versão 1 (rascunho). 409 se o nome já existe. |
| `GET /orgs/{org}/spin-scripts/{id}` | Conteúdo completo e a lista de versões do mesmo nome. |
| `PUT /orgs/{org}/spin-scripts/{id}` | Altera um rascunho. 409 se publicado. |
| `POST /orgs/{org}/spin-scripts/{id}/versions` | Nova versão (rascunho) com o conteúdo enviado. |
| `POST /orgs/{org}/spin-scripts/{id}/publish` | Publica esta versão. |
| `DELETE /orgs/{org}/spin-scripts/{id}` | Exclui um rascunho. 409 se publicado. |

Conteúdo inválido volta como 422 com a mensagem em português (ex.: "a etapa Problema
precisa de pelo menos um objetivo"). Limites: nome até 120 caracteres, contexto até 4000,
até 10 itens por lista com até 300 caracteres cada, 15 objeções e 20 assuntos proibidos.

## Na ligação

Com `VOICE_SPIN_SCRIPT_FILE` e `VOICE_COMPANY_NAME` definidos (ver `docs/env.md`), o
worker usa o roteiro:

1. Exporte a versão **publicada**: a resposta de `GET /orgs/{org}/spin-scripts/{id}`
   salva num arquivo JSON. Rascunho é recusado.
2. `make voice-check` valida o arquivo antes de subir o worker; o worker valida de novo
   na partida.
3. As instruções do agente são montadas do roteiro e ficam fixas durante a ligação
   (o prompt fica em cache no Claude). A ordem natural é S → P → I → N, mas o agente
   segue o fluxo do lead.
4. Quando o lead responde algo que cumpre um objetivo, o agente chama a ferramenta
   `registrar_spin` (etapa, número do objetivo, resumo). O `SpinTracker` marca a
   cobertura e devolve o próximo foco sugerido. Argumento inválido volta ao modelo
   como erro da ferramenta, para ele corrigir.
5. No fim, a cobertura vai para o log (`cobertura spin`) no formato de
   `sdr.call_analyses.spin`: por etapa, objetivos cobertos e pendentes, percentual e
   anotações, mais a ordem em que as etapas foram tocadas. A gravação no banco vem na
   Fase 3, com o registro das ligações.

O arquivo é provisório: quando a fila de discagem existir (Fase 3), o worker lerá a
versão publicada direto do banco, pela campanha.

## O que foi verificado

- 26 testes do núcleo (validação, cobertura em qualquer ordem, resumo, instruções).
- 11 testes pgTAP: versão publicada imutável, sem exclusão, uma publicada por nome,
  isolamento entre empresas, auditoria.
- Teste de integração da API contra o Supabase local: rascunho, validação, permissões,
  publicação, nova versão, exclusão, isolamento e auditoria.
- Testes do agente: leitura do arquivo exportado, recusa de rascunho e arquivo inválido,
  ferramenta, formato enviado ao Claude e checagem antes de subir o worker.
- Navegador (Playwright) contra API e web reais: criar, erro de validação sem perder o
  que foi digitado, salvar rascunho, publicar, nova versão, excluir rascunho.
- Worker com roteiro contra um servidor LiveKit local: registra com roteiro publicado e
  recusa um rascunho na partida.
- **Ainda não feito:** conversa real com o Claude usando a ferramenta. Depende da chave
  da Anthropic e da ligação real da etapa 2.1.
