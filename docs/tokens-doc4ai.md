# Consumo de tokens por formato: referência para o doc4ai

Pesquisa de 27/12/2026. Versão condensada do relatório, para uso no Claude Code.

Legenda: **[O]** documentação oficial · **[T]** medição de terceiros · **[E]** estimativa ou inferência.

## Conclusão

- Economia real: PDF e fotos no Claude; PDF e fotos na OpenAI (varia por arquivo); HTML com muita marcação em todos.
- Pequena, nula ou negativa: PDF no Gemini 3/4; DOCX, PPTX e TXT na OpenAI; CSV, JSON e planilhas grandes.
- Não exibir um percentual fixo. Calcular por fornecedor, modelo e formato, e mostrar valores negativos como negativos.
- O Markdown perde gráficos, imagens embutidas e layout.

## Estado do doc4ai (conferir no código)

- O PR #12 (26/12/2026) removeu MP3, WAV, .doc e .ppt; o README ainda os lista.
- O OCR para na 5ª página do PDF escaneado, e o aviso não vai para dentro do .md (PRs #14 e #15). Isso infla qualquer economia medida em escaneados com mais de 5 páginas.
- Conferir a lista exata de extensões aceitas: a pesquisa não conseguiu ler tudo.

## Regra de consumo do arquivo original (APIs)

| Formato | Claude (4.7+) | Gemini 3/4 | OpenAI GPT-6.x |
|---|---|---|---|
| PDF digital | texto + imagem de até 1.568/pág. [O] | 560/pág. (low 280, high 1.120); texto nativo grátis no Gemini 3 [O] | texto + imagem da página; tokens/pág. não publicados [O] |
| PDF escaneado | imagem de até 1.568/pág. [O] | 560/pág. [O] | imagem da página [E] |
| Imagem | ceil(w/28) × ceil(h/28), até 4.784 [O] | 1.120 padrão, 560 medium [O] | patches de 32 px × 1,2 [O para gpt-6-astra; E para os demais] |
| DOCX, PPTX, XLSX | não aceitos em blocos de documento [O; PPTX: E] | tratados como texto; ambíguo no Gemini 4: medir | DOCX/PPTX: só texto; XLSX: até 1.000 linhas por aba + resumo [O] |
| CSV | texto [O] | texto [O] | fluxo de planilha [O] |
| HTML, TXT, MD, JSON, XML | texto | texto | texto |
| EPUB, ZIP, MSG | conversão necessária [E] | não documentado | EPUB e MSG fora da lista oficial |

Onde o original não é aceito, a conversão é **necessária**: não há economia a calcular.

## Fórmulas

`P` = páginas; `T_txt` = tokens do texto extraído; `T_md` = tokens do Markdown; `preco` = US$ por 1M de tokens de entrada.

```text
Claude
  pdf    = soma por página de (T_txt_pag + min(1568, ceil(w/28) * ceil(h/28)))
  imagem = min(4784, ceil(w/28) * ceil(h/28))   # após reduzir o lado maior a 2576 px

Gemini 3/4
  pdf    = P * R          # R = 280 (low), 560 (medium, padrão), 1120 (high)
  imagem = 1120           # 560 em medium
  # Gemini 4: não está documentado se page_text é cobrado

OpenAI
  pdf    = T_txt + P * I_pag
  # I_pag não é publicado: teto inferido ~3000 em high, ~231 em low (A4),
  # e pode ser 0 quando a API envia só o texto [T]
  imagem = ceil(ceil(w/32) * ceil(h/32) * 1.2)  # após o limite de patches do detail
  docx, pptx, txt = aproximadamente T_md

Todos
  economia_abs = original - T_md
  economia_pct = 100 * economia_abs / original   # não zerar negativos
  economia_usd = economia_abs * preco / 1_000_000 * envios
```

### Estimar `T_md` sem chamar a API, em português [E]

- OpenAI: caracteres / 4,4
- Gemini: caracteres / 4 × 1,26
- Claude 4.7+: cerca de 1,7 × a contagem o200k (amostra muito pequena; preferir medir)

## Preços de entrada (US$ por 1M de tokens)

Só o do Haiku 5.5 foi lido em página oficial. Os outros vêm de agregadores: **confirmar antes de gravar no código**.

| Modelo | Preço |
|---|---|
| Claude Fable 5.2 | 8,00 |
| Claude Opus 5.6 | 4,00 |
| Claude Sonnet 5.6 | 2,00 |
| Claude Haiku 5.5 | 0,10 até 100 mil tokens de prompt; 0,50 acima |
| Gemini 4 Argon / Carbon | 4,00 (situação do Argon conflitante entre fontes) |
| Gemini 4 Neon / Hydrogen | 3,00 / 1,50 |
| Gemini 3.8 Flash | 0,75 até 31/12/2026; 1,50 a partir de 1/1/2027 |
| GPT-6.3 Astra | 8,00; 16,00 acima de 272 mil tokens |
| GPT-6.2 Sol / GPT-6.1 Terra / GPT-6 Luna | 2,00 / 1,00 / 0,10 |

## Exemplo [E]: PDF digital A4, 10 páginas, cerca de 500 palavras por página, português

| Modelo | Original | Markdown | Economia |
|---|---|---|---|
| Claude 4.7+ | 27.010 | 11.500 | 57% |
| Gemini, medium | 5.600 | 7.250 | -29% |
| GPT-6.3 Astra, high | 36.740 | 7.000 | 81% (teto) |
| GPT-6.3 Astra, low | 9.310 | 7.000 | 25% |
| GPT-6.3 Astra, só texto [T] | 7.000 | 7.000 | 0% |

## Medições de terceiros [T]

- Claude: mediana de 2.390 tokens por página em PDF contra 856 em texto (195 PDFs, FileConcat).
- Tabelas: Markdown custa de 1,14 a 1,45 vez o CSV; HTML custa cerca de 1,9 vez o Markdown.

## Como medir de verdade

Contar o original e o Markdown com o mesmo prompt, no modelo-alvo:

- Anthropic: `POST /v1/messages/count_tokens` (gratuito, com limite de requisições; PDF em base64)
- Gemini: `countTokens`, com `media_resolution` explícito (gratuidade não confirmada)
- OpenAI: `POST /v1/responses/input_tokens`, com `detail` low e high (`tiktoken` só conta texto puro)

Usar pelo menos 20 arquivos reais por formato, em português. Validar com o `usage` de uma chamada real. Registrar modelo, data, os dois totais e as perdas (gráficos descartados, OCR truncado). Os contadores enviam o documento ao fornecedor: na versão offline, pedir consentimento ou usar só a estimativa.

## Limites

- As fórmulas valem para as APIs. Os aplicativos de chat não cobram por token e podem processar os arquivos de outro modo.
- Recontar ao trocar de modelo.

## Fontes

- Claude, PDF: https://platform.claude.com/docs/en/build-with-claude/pdf-support
- Claude, imagens: https://platform.claude.com/docs/en/build-with-claude/vision
- Claude, contagem: https://platform.claude.com/docs/en/build-with-claude/token-counting
- Claude, preços: https://platform.claude.com/docs/en/about-claude/pricing
- Claude Haiku 5.5: https://platform.claude.com/docs/en/models/haiku-5-5/overview.md
- Gemini, documentos: https://ai.google.dev/gemini-api/docs/document-processing
- Gemini, resolução: https://ai.google.dev/gemini-api/docs/media-resolution
- OpenAI, arquivos: https://developers.openai.com/api/docs/guides/file-inputs
- OpenAI, imagens: https://developers.openai.com/api/docs/guides/images-vision
- OpenAI, contagem: https://developers.openai.com/api/docs/guides/token-counting
- Preços por agregadores: https://www.betterclaw.io/blog/claude-api-pricing · https://benchlm.ai/google/api-pricing · https://www.maximem.ai/blog/gemini-api-pricing-2026 · https://reflektlab.ai/blog/openai-api-pricing/ · https://www.aipricing.guru/models/gpt-6-3-astra/
- doc4ai: https://github.com/claulis/doc4ai (PRs 12, 14 e 15)
