# Agente de voz (`services/voice`)

Etapa 2.1: ligação de saída **real** para um celular do time, com áudio nos dois sentidos.
Pipeline escolhido (opção C de `fase2-provedores-voz.md`; decisão em `adr/0001-pipeline-de-voz.md`):

```
celular ⇄ operadora (Twilio Elastic SIP) ⇄ LiveKit SIP ⇄ sala LiveKit ⇄ worker do agente
                                                              Deepgram (fala → texto)
                                                              Claude Haiku 5.5 (resposta)
                                                              Cartesia ou ElevenLabs (texto → fala)
```

## Travas desta fase

- **Só liga para números em `VOICE_TEST_ALLOWED_NUMBERS`.** Lista vazia = nenhuma ligação. A regra é conferida no comando que pede a ligação **e** no worker que disca. Um job criado por outro caminho, com número fora da lista, é recusado antes de discar (testado contra um servidor LiveKit real).
- **Horário e feriados:** ligação de teste só em dias úteis 09:00–20:00 e sábado 10:00–14:00, no fuso do DDD, sem feriados nacionais (regras em `docs/compliance.md`). Conferido no comando e de novo no worker; fora do horário, a mensagem diz o próximo horário permitido.
- **Abertura fixa** e não interrompível: o agente diz que é uma inteligência artificial, que é uma ligação de teste e que a conversa é transcrita automaticamente.
- **Sem gravação.** `record=False`: áudio, transcrição e traces não vão para a gravação do LiveKit Cloud.
- **Limites:** toque de até `VOICE_RINGING_TIMEOUT_SECONDS` (30 s) e ligação de até `VOICE_MAX_CALL_SECONDS` (5 min). Quando a pessoa desliga, a sala é apagada.
- **Logs** mascaram o telefone (`+5511*******21`) e nunca trazem chaves. Cada turno registra as latências medidas pelo LiveKit (`end_of_turn_delay`, `transcription_delay`, `llm_node_ttft`, `tts_node_ttfb`, `playback_latency`), que são a base do spike 2.2.

## Comportamento na ligação (etapa 2.3)

Código em `sdr_voice/call_flow.py`; textos fixos em `sdr_voice/prompts.py`.

| Situação | O que o agente faz |
|---|---|
| Atendeu | Fala a abertura fixa, que não pode ser interrompida. |
| Lead fala por cima (*barge-in*) | O agente para de falar e ouve. Fala com menos de `VOICE_INTERRUPTION_MIN_SECONDS` (0,5 s) não conta, e se a pessoa não disser nada depois (ruído, tosse), o agente retoma de onde parou. `VOICE_INTERRUPTION_MODE=adaptive` usa o modelo do LiveKit Cloud que também ignora "uhum". |
| Silêncio | Depois de `VOICE_SILENCE_SECONDS` (8 s) sem ninguém falar: "Alô? Você ainda está me ouvindo?". Se o silêncio continuar após `VOICE_SILENCE_MAX_PROMPTS` aviso(s), despede-se e desliga. Se a pessoa voltar a falar, a contagem zera. |
| Conversa terminou, sem interesse, engano | O LLM chama `encerrar_ligacao` com o motivo (`concluida`, `sem_interesse`, `numero_errado`, `retornar_depois`, `outro`) e uma despedida curta. A despedida toca sem interrupção e a sala é apagada (a operadora desliga). |
| "Não me liguem mais" (opt-out falado) | Dois caminhos independentes, basta um: o LLM chama `registrar_opt_out`, **e** um detector em código confere toda fala final do lead (frases como "não me liga mais", "para de me ligar", "tira meu número", "me descadastra"). O agente para o que estiver falando, confirma com frase fixa ("Entendido. Não vamos mais ligar para você...") e desliga. "Não tenho interesse" e "me liga mais tarde" **não** são opt-out. |
| Lead desliga | A sessão fecha e a sala é apagada. |

O encerramento acontece uma vez só, venha de onde vier (LLM, detector ou silêncio). Se a despedida falhar (TTS fora), a ligação é desligada mesmo assim. No fim, o log `sessão encerrada` traz `end_reason` (`nao_atendida` quando a discagem falhou), `opt_out` e a categoria do AMD; o pedido de opt-out também gera o evento `opt-out` (nível WARNING).

**Ainda não feito:** gravar o opt-out na lista de bloqueio do banco (`sdr.suppression_list`). Nesta fase as ligações vão só para números do time e não estão ligadas a um lead. A gravação entra com a fila de discagem (Fase 3), e a pré-checagem de compliance (`suppressed`) já bloqueia números dessa lista.

### Caixa postal e transferência para humano (etapa 2.5)

**Caixa postal e atendimento automático.** Dois detectores, basta um:

1. **AMD do LiveKit Agents** (`VOICE_AMD_ENABLED`, ligado por padrão). Ouve os primeiros segundos depois do atendimento e classifica com o Deepgram e o Claude que a sessão já usa, sem outro provedor nem custo fixo. O resultado vai para o log `amd` (`category`, `reason`). O agente desliga quando a classificação é:

   | Categoria do AMD | `end_reason` |
   |---|---|
   | `machine-vm` (caixa postal) | `caixa_postal` |
   | `machine-unavailable` ("fora da área", "desligado") | `indisponivel` |
   | `machine-ivr` (URA, "digite 1") | `atendimento_automatico` |
   | `machine-screening` (triagem de chamadas) | `triagem_automatica` |

   `human`, `uncertain` e tempo esgotado (`VOICE_AMD_TIMEOUT_SECONDS`) seguem a conversa. Se o AMD falhar, o erro é logado (`amd falhou`) e a conversa segue com o detector de frases.
2. **Detector de frases em código**, ativo só no começo da ligação (enquanto o AMD não termina, ou durante `VOICE_AMD_TIMEOUT_SECONDS` sem AMD): "caixa postal", "deixe sua mensagem", "após o sinal", "está fora da área de serviço", "não pode atender no momento", "este número não existe" etc. Depois disso, a mesma frase dita por uma pessoa não desliga a ligação.

Em caixa postal o agente **desliga sem deixar recado**: nada de ligação em massa gravando mensagens. A abertura (aviso de IA) toca normalmente enquanto o AMD ouve, porque ele só classifica e não trava a fala.

**Transferência para humano.** Só existe se `VOICE_TRANSFER_NUMBER` estiver preenchido (um número do Brasil, em E.164). Aí o LLM ganha a ferramenta `transferir_para_humano` (motivo: `pediu_humano`, `lead_quente`, `duvida_especifica`, `outro`; e um resumo de até 500 caracteres) e a usa quando a pessoa pede para falar com alguém ou quer avançar na hora.

1. O agente avisa, sem poder ser interrompido: "Vou te passar para alguém da nossa equipe agora. Um instante, por favor."
2. O LiveKit pede à Twilio a transferência (SIP REFER) para o número do time, com tom de chamada, esperando até `VOICE_TRANSFER_RINGING_SECONDS`.
3. Deu certo: o agente sai da ligação e o log `sessão encerrada` traz `end_reason=transferida`.
4. Falhou (ninguém atendeu, Twilio recusou, erro de rede): o erro real é logado (`transferência falhou`, com o código SIP em `detail`), o agente diz "Desculpe, não consegui completar a transferência agora. Alguém da equipe vai te ligar de volta..." e continua a conversa. Não tenta de novo na mesma ligação.

Sem `VOICE_TRANSFER_NUMBER`, o agente não tem a ferramenta e, se pedirem uma pessoa, diz que não há ninguém disponível para transferir agora e que a equipe pode retornar, sem prometer horário.

O resumo da transferência vai por enquanto só para o log. Gravar em `sdr.handoffs` e avisar o vendedor entra na Fase 3.

**Configuração na Twilio (não verificada ainda, depende da conta):** no Elastic SIP Trunk, ligue **Call Transfer (SIP REFER)** e **Enable PSTN Transfer** (seção de transferência nas configurações do tronco). Sem isso, a Twilio recusa a transferência e o agente cai no caminho de falha acima. Cada transferência gera uma segunda perna de ligação cobrada pela Twilio.

**Validação pendente:** os dois recursos precisam de ligações reais. Caixa postal muda de operadora para operadora (Vivo, Claro, TIM, Oi) e o AMD precisa ser conferido em cada uma; a transferência precisa do tronco configurado.

### Script de testes de conversa

`make test-conversation` (exige `ANTHROPIC_API_KEY`) roda a mesma sessão do LiveKit Agents em texto, contra o Claude real, e confere:
- confirma que é IA quando perguntado;
- opt-out falado chama a ferramenta e desliga;
- "não tenho interesse" encerra com despedida;
- uma resposta de Situação é registrada no SPIN;
- pedir para falar com uma pessoa chama `transferir_para_humano`.

Custa centavos. Sem a chave, os testes são pulados, sem simulação. A integração das ferramentas com a sessão é testada sem rede por `tests/test_session_plumbing.py`, com um LLM roteirizado.

## Contas necessárias

| Conta | O que pegar | Variáveis |
|---|---|---|
| LiveKit Cloud (plano Build, grátis) | URL do projeto e uma API key | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` |
| Twilio | Número BR + Elastic SIP Trunk | `SIP_TRUNK_*` (seção abaixo) |
| Deepgram | API key | `DEEPGRAM_API_KEY` |
| Anthropic | API key | `ANTHROPIC_API_KEY` |
| Cartesia **ou** ElevenLabs | API key e o ID de uma voz em português | `CARTESIA_API_KEY` + `CARTESIA_VOICE_ID`, ou `VOICE_TTS_PROVIDER=elevenlabs` + `ELEVEN_API_KEY` + `ELEVENLABS_VOICE_ID` |

As chaves vão **só no `.env`** (fora do git). Não cole chaves em chats, issues ou commits.

## Twilio: número e tronco SIP

1. **Número brasileiro:** no console da Twilio, compre um número local BR. A Twilio exige um *Regulatory Bundle* com os documentos da empresa (CNPJ); a aprovação pode levar dias.
2. **Elastic SIP Trunk:** crie um tronco e, em *Termination*:
   - defina o *Termination SIP URI* (algo como `ai-sdr.pstn.twilio.com`). Esse host vai em `SIP_TRUNK_ADDRESS`;
   - crie uma *Credential List* (usuário e senha) e associe ao tronco. Vão em `SIP_TRUNK_USERNAME` e `SIP_TRUNK_PASSWORD`.
3. Associe o número comprado ao tronco e coloque-o em `SIP_TRUNK_NUMBER`.
4. Rode `make voice-trunk`. O comando cria o tronco de saída no LiveKit e imprime o ID (`ST_...`). Coloque esse ID em `LIVEKIT_SIP_OUTBOUND_TRUNK_ID`.

Custos de referência: número ~US$ 4,25/mês; ligação para celular ~US$ 0,0623/min (ver `fase2-provedores-voz.md`).

## Primeira ligação

```bash
# 1. Telefones do time que AUTORIZARAM receber a ligação de teste:
#    VOICE_TEST_ALLOWED_NUMBERS=+5511...,+5521...   (no .env)

make voice-check                      # diz o que falta; não liga
make voice-worker                     # em um terminal: worker registrado no LiveKit
make voice-dial TO=+5511XXXXXXXXX     # em outro: pede a ligação
```

`voice-dial` imprime `call_ref` e a sala. O worker loga `discando`, depois `atendida` ou `ligação não completada` com o código SIP real (486 ocupado, 480 sem resposta etc.), e um `turno` por fala com as latências.

**Cada ligação atendida custa dinheiro de verdade** (operadora + Deepgram + Claude + TTS): cerca de US$ 0,10 por minuto.

## Erros comuns

| Mensagem | Causa |
|---|---|
| `variáveis de ambiente ausentes: ...` | Falta configurar o que está listado. |
| `... não está em VOICE_TEST_ALLOWED_NUMBERS` | O número não foi autorizado. É de propósito. |
| `fora da janela de horário permitida` ou `feriado: ...` | Regra de horário (`docs/compliance.md`). A mensagem traz o próximo horário permitido. |
| `erro do LiveKit ao discar` com `sip not connected` | O servidor LiveKit não tem o serviço SIP. O LiveKit Cloud já tem; num servidor próprio é preciso subir o `livekit/sip`. |
| `ligação não completada` com `sip_status_code` 401/403 | Usuário e senha do tronco não conferem com a Credential List da Twilio. |
| `o roteiro em ... é um rascunho` / `roteiro inválido em ...` | `VOICE_SPIN_SCRIPT_FILE` aponta para um rascunho ou um arquivo inválido. Exporte a versão publicada (`docs/spin.md`). |
| `process exited with a non-zero exit code` ao parar o worker com Ctrl+C | Normal: são os processos ociosos sendo encerrados. |
| `ligação não completada` com 404/484 | Número de destino ou formato inválido para a operadora. |
| `transferência falhou` com `detail` "SIP 403" ou "SIP 405" | A Twilio não aceitou o REFER: ligue Call Transfer e PSTN Transfer no tronco. |
| `transferência falhou` com "SIP 408", "SIP 480" ou "SIP 486" | O número do time não atendeu ou estava ocupado. |
| `VOICE_TRANSFER_NUMBER ... deve ser um número do Brasil` | O número de transferência precisa começar com +55. |

## O que foi verificado sem conta paga

- Testes unitários: trava da lista (formatos diferentes, número fora da lista, lista vazia, metadata adulterado), montagem do pedido SIP (espera atender, limites de toque e duração), montagem do tronco (Brasil, host válido), raciocínio do Claude sempre desligado e erros que não vazam telefone nem chave.
- Contra um **servidor LiveKit real** (imagem oficial, modo dev, local):
  - o worker registrou como `ai-sdr-voice`;
  - `voice-dial` para número fora da lista foi recusado antes de chamar o LiveKit;
  - um despacho com número autorizado chegou ao worker, que tentou discar e registrou o erro real `sip not connected` (servidor local sem SIP);
  - um despacho forjado direto na API, com número fora da lista, foi recusado pelo worker antes de discar.
- **Ainda não feito:** ligação para a rede telefônica. Exige as contas acima; é o critério de aceite da etapa 2.1.
