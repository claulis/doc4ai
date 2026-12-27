# Aviso de Privacidade — doc4ai

*Última atualização: 27 de dezembro de 2026* · [English](./PRIVACY-NOTICE.md)

Este aviso explica como o **doc4ai** trata dados quando você usa o serviço,
de acordo com a Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018 –
LGPD) e, para usuários na União Europeia, com o Regulamento Geral sobre a
Proteção de Dados (GDPR).

## Quem é o responsável (controlador)

- **Controlador:** Claudio Ulisse ([github.com/claulis](https://github.com/claulis))
- **Contato:** [abra uma issue](https://github.com/claulis/doc4ai/issues) no
  repositório do projeto no GitHub. As issues são públicas: diga apenas que
  você tem um pedido sobre privacidade, sem dados pessoais nem arquivos, e
  combinaremos uma forma privada de continuar.

## Resumo

O doc4ai converte o arquivo que você envia e o **apaga logo após a
conversão**. Não guardamos seus arquivos nem os enviamos a serviços de IA,
OCR ou transcrição: a conversão é feita no servidor da própria aplicação,
hospedado pelo Render, fora do Brasil.

## Quais dados são tratados e por quê

| Dado | Finalidade | Base legal (LGPD / GDPR) | Retenção |
|------|------------|--------------------------|----------|
| **Arquivo enviado** (pode conter dados pessoais que você incluiu) | Fazer a conversão para Markdown que você pediu | Atendimento ao pedido do titular / legítimo interesse — LGPD art. 7º, V e IX; GDPR art. 6(1)(b)/(f) | **Nenhuma** — o arquivo é apagado logo após a conversão. Se o servidor falhar no meio dela, uma cópia temporária pode permanecer até a próxima reinicialização, que limpa o disco temporário |
| **Endereço IP** | Evitar abuso (limite de 10 requisições por minuto) e segurança | Legítimo interesse — LGPD art. 7º, IX, e art. 10; GDPR art. 6(1)(f) | Mantido em memória por cerca de um minuto, apenas para o limite de requisições |
| **Cookies essenciais** (`csrftoken` e, se você trocar o idioma, `django_language`) | Segurança das requisições (proteção CSRF) e idioma escolhido | Legítimo interesse / necessidade técnica | `csrftoken`: um ano; `django_language`: até você fechar o navegador |

Não usamos cookies de análise, rastreamento ou publicidade. Sua escolha de
tema claro ou escuro fica salva apenas no seu navegador e não é enviada a nós.

## Hospedagem e transferência internacional

O site funciona em servidores do [Render](https://render.com), empresa com
sede nos Estados Unidos, que trata dados em nosso nome como provedor de
hospedagem. O Render [não tem região no Brasil](https://render.com/docs/regions),
por isso seu arquivo e seu endereço IP são tratados no exterior. Essa
transferência é necessária para fazer a conversão que você pede (LGPD art. 33,
IX, combinado com o art. 7º, V).

O Render pode manter registros técnicos próprios, como endereços IP. Consulte
a [política de privacidade](https://render.com/privacy) e o
[adendo de tratamento de dados](https://render.com/dpa) dele, em inglês.

Se você não quer que seu arquivo saia do seu computador, use a
[versão desktop](#versão-desktop-offline).

## O que NÃO fazemos

- **Não armazenamos** os arquivos enviados nem o conteúdo convertido.
- **Não vendemos** dados nem os compartilhamos com terceiros, além do provedor
  de hospedagem descrito acima.
- **Não enviamos** arquivos a serviços externos de IA, OCR ou transcrição — o
  reconhecimento de texto (OCR) é feito localmente pelo Tesseract, e a
  conversão, pelo MarkItDown, sem cliente de LLM.
- **Não registramos em log** o conteúdo dos seus arquivos. Os registros
  operacionais se limitam a informações técnicas (por exemplo, o código de
  erro de uma conversão que falhou), sem o conteúdo do documento.

## Arquivos de áudio enviados antes de 26 de dezembro de 2026

Entre 29 de junho e 26 de dezembro de 2026, o site aceitava arquivos MP3 e
WAV, e a biblioteca de conversão podia enviar esse áudio ao serviço de
reconhecimento de voz do Google para transcrevê-lo. As versões anteriores
deste aviso não informavam isso. Removemos o suporte a áudio em 26 de dezembro
de 2026.

Não guardamos cópia desses arquivos nem lista de quem os enviou, por isso não
conseguimos avisar cada pessoa. Se você enviou áudio nesse período e tem
dúvidas, use o contato acima. A versão desktop nunca incluiu essa transcrição.

## Versão desktop (offline)

A versão desktop do doc4ai funciona inteiramente na sua máquina, em
`http://127.0.0.1` (endereço local). Nenhum dado sai do seu computador.

## Seus direitos

Como titular dos dados, você tem os direitos previstos no art. 18 da LGPD (e,
quando aplicável, nos arts. 15 a 22 do GDPR): confirmação do tratamento,
acesso, correção, eliminação, portabilidade e informação sobre
compartilhamento, entre outros. Como o doc4ai **não retém** seus arquivos após
a conversão, não há cópia armazenada para acessar ou apagar depois. Para tirar
dúvidas ou exercer seus direitos, use o contato acima.

## Responsabilidade pelo conteúdo enviado

Você é responsável por ter os direitos necessários sobre o conteúdo que envia
para conversão e por usar o serviço de acordo com a lei. Veja também o
[`DISCLAIMER.md`](./DISCLAIMER.md) (em inglês).

## Alterações neste aviso

Este aviso pode ser atualizado. **Importante:** antes de o doc4ai passar a
enviar arquivos a qualquer outro serviço externo (por exemplo, o Azure Document
Intelligence ou um provedor de LLM), este aviso deverá ser revisado para
informar esse serviço e as regras de transferência internacional aplicáveis
(LGPD arts. 33 a 36; GDPR Capítulo V).
