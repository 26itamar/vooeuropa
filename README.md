# vooeuropa

Programa em Python que procura passagens aéreas **ida e volta** saindo de
**La Paz (LPB)** para **Portugal** (Lisboa `LIS`, Porto `OPO` e Faro `FAO`)
no mês de **julho**, mostrando só as ofertas **abaixo de R$ 4.000**.

Não precisa instalar nada além do Python 3.9+ (usa só a biblioteca padrão).

## Fontes de preço

| Fonte | Variável de ambiente | Custo | Observação |
|-------|----------------------|-------|------------|
| [Travelpayouts / Aviasales](https://www.travelpayouts.com/) | `TRAVELPAYOUTS_TOKEN` | grátis | 1 chamada por destino cobre o mês todo; preços em cache (podem estar desatualizados) |
| [SerpApi – Google Flights](https://serpapi.com/) | `SERPAPI_KEY` | 100 buscas/mês grátis | Preço em tempo real, 1 chamada por par de datas |

Com as duas configuradas, o programa consulta ambas e junta os resultados.
Sem nenhuma chave, ele mostra links do Google Flights para consulta manual.

## Uso

```bash
export TRAVELPAYOUTS_TOKEN="seu_token"   # e/ou
export SERPAPI_KEY="sua_chave"

python3 buscar_passagens.py
```

Opções úteis:

```bash
# viagem de 10 a 20 dias, no máximo 1 escala por trecho, salvando em CSV
python3 buscar_passagens.py --min-dias 10 --max-dias 20 --max-escalas 1 --csv resultados.csv

# permitir volta em agosto
python3 buscar_passagens.py --volta-qualquer-mes

# só Lisboa, outro teto de preço, outro ano
python3 buscar_passagens.py --destinos LIS --preco-max 3500 --ano 2027

# Google Flights testando mais datas (gasta mais buscas da SerpApi)
python3 buscar_passagens.py --fonte serpapi --passo 2 --max-consultas 50
```

`python3 buscar_passagens.py --help` lista todas as opções.

Códigos de saída: `0` encontrou ofertas, `1` sem chave de API, `2` argumentos inválidos, `3` nenhuma oferta dentro dos critérios.

## Alerta automático no Telegram / WhatsApp

O workflow `.github/workflows/monitorar-passagens.yml` roda **todo dia** no GitHub Actions
(grátis) e manda mensagem quando aparece passagem abaixo de R$ 4.000. Ele testa 6 combinações
de datas por dia, alternando, e cobre o mês inteiro a cada 4 dias (~180 buscas/mês na SerpApi).

### 1. Configure pelo menos um canal

**Telegram (recomendado)**
1. No Telegram, fale com [@BotFather](https://t.me/BotFather), envie `/newbot` e siga os passos. Guarde o *token*.
2. Abra o seu bot novo e envie `/start`.
3. Descubra o seu chat id: `TELEGRAM_BOT_TOKEN=seu_token python3 notificar.py --chat-id`
   (ou abra `https://api.telegram.org/bot<SEU_TOKEN>/getUpdates` no navegador e procure `"chat":{"id":...`).

**WhatsApp (via [CallMeBot](https://www.callmebot.com/blog/free-api-whatsapp-messages/), grátis)**
1. Adicione o número do CallMeBot indicado no site aos seus contatos.
2. Envie para ele pelo WhatsApp: `I allow callmebot to send me messages`.
3. Você recebe uma *apikey* de resposta.

### 2. Cadastre os secrets no GitHub

Em **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Valor |
|--------|-------|
| `SERPAPI_KEY` | chave da SerpApi |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | do passo do Telegram |
| `WHATSAPP_PHONE` / `CALLMEBOT_APIKEY` | seu número com DDI (`+55...`) e a apikey do CallMeBot |

### 3. Teste

Em **Actions → Monitorar passagens → Run workflow**, deixe "teste" marcado e clique em *Run workflow*.
Você deve receber a mensagem de teste. Para rodar uma busca real na hora, desmarque "teste".

Localmente: `python3 notificar.py --teste` (com as variáveis de ambiente definidas).

## Testes

```bash
python3 -m unittest discover -s tests -v
```
