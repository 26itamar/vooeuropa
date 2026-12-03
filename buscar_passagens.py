#!/usr/bin/env python3
"""
Busca passagens aereas ida e volta saindo de La Paz (LPB) para Portugal
(Lisboa, Porto e Faro) no mes de julho, filtrando por preco maximo em reais.

Fontes de preco suportadas (escolha com --fonte):

  travelpayouts  API de dados do Aviasales/Travelpayouts (gratuita, precisa de
                 token). Retorna os precos mais baratos encontrados recentemente
                 para o mes inteiro em uma unica chamada por destino.
                 Token: https://www.travelpayouts.com/  ->  variavel TRAVELPAYOUTS_TOKEN

  serpapi        Google Flights via SerpApi (plano gratuito com 100 buscas/mes).
                 Consulta precos em tempo real para cada par de datas.
                 Chave: https://serpapi.com/  ->  variavel SERPAPI_KEY

  auto (padrao)  Usa as fontes cujas chaves estiverem configuradas.

Sem nenhuma chave configurada, o programa imprime links prontos do Google
Flights para voce consultar manualmente.

Exemplos:
  python3 buscar_passagens.py
  python3 buscar_passagens.py --ano 2027 --preco-max 4000 --min-dias 10 --max-dias 20
  python3 buscar_passagens.py --fonte serpapi --passo 3 --max-consultas 40
  python3 buscar_passagens.py --csv resultados.csv
"""

from __future__ import annotations

import argparse
import calendar
import csv
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field

ORIGEM_PADRAO = "LPB"  # El Alto International Airport - La Paz, Bolivia
DESTINOS_PORTUGAL = {
    "LIS": "Lisboa",
    "OPO": "Porto",
    "FAO": "Faro",
}
PRECO_MAX_PADRAO = 4000.0
MES_JULHO = 7

USER_AGENT = "buscar-passagens/1.0"
TIMEOUT_S = 40


@dataclass
class Oferta:
    fonte: str
    origem: str
    destino: str
    ida: str  # AAAA-MM-DD
    volta: str  # AAAA-MM-DD
    preco_brl: float
    companhias: str = ""
    escalas_ida: int | None = None
    escalas_volta: int | None = None
    duracao_ida_min: int | None = None
    link: str = ""
    observacao: str = ""

    @property
    def dias(self) -> int:
        return (dt.date.fromisoformat(self.volta) - dt.date.fromisoformat(self.ida)).days

    def chave(self) -> tuple:
        return (self.origem, self.destino, self.ida, self.volta, round(self.preco_brl), self.companhias)


@dataclass
class Criterios:
    origem: str
    destinos: list[str]
    ano: int
    mes: int
    preco_max: float
    min_dias: int
    max_dias: int
    volta_no_mesmo_mes: bool = True
    max_escalas: int | None = None
    erros: list[str] = field(default_factory=list)

    @property
    def primeiro_dia(self) -> dt.date:
        return dt.date(self.ano, self.mes, 1)

    @property
    def ultimo_dia(self) -> dt.date:
        return dt.date(self.ano, self.mes, calendar.monthrange(self.ano, self.mes)[1])

    def aceita(self, oferta: Oferta) -> bool:
        try:
            ida = dt.date.fromisoformat(oferta.ida)
            volta = dt.date.fromisoformat(oferta.volta)
        except ValueError:
            return False
        if oferta.preco_brl <= 0 or oferta.preco_brl > self.preco_max:
            return False
        if not (self.primeiro_dia <= ida <= self.ultimo_dia):
            return False
        if self.volta_no_mesmo_mes and not (self.primeiro_dia <= volta <= self.ultimo_dia):
            return False
        if not (self.min_dias <= (volta - ida).days <= self.max_dias):
            return False
        if self.max_escalas is not None:
            for escalas in (oferta.escalas_ida, oferta.escalas_volta):
                if escalas is not None and escalas > self.max_escalas:
                    return False
        return True


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #

def http_get_json(url: str, params: dict, headers: dict | None = None) -> dict:
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        corpo = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} em {url}: {corpo}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Falha de rede em {url}: {exc.reason}") from exc


# --------------------------------------------------------------------------- #
# Fonte: Travelpayouts / Aviasales
# --------------------------------------------------------------------------- #

TRAVELPAYOUTS_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


def parse_travelpayouts(resposta: dict) -> list[Oferta]:
    ofertas = []
    if not resposta.get("success", True):
        raise RuntimeError(f"Travelpayouts retornou erro: {resposta.get('error')}")
    for item in resposta.get("data") or []:
        ida = (item.get("departure_at") or "")[:10]
        volta = (item.get("return_at") or "")[:10]
        if not ida or not volta:
            continue
        link = item.get("link") or ""
        if link.startswith("/"):
            link = "https://www.aviasales.com" + link
        ofertas.append(
            Oferta(
                fonte="travelpayouts",
                origem=item.get("origin_airport") or item.get("origin", ""),
                destino=item.get("destination_airport") or item.get("destination", ""),
                ida=ida,
                volta=volta,
                preco_brl=float(item.get("price") or 0),
                companhias=item.get("airline", ""),
                escalas_ida=item.get("transfers"),
                escalas_volta=item.get("return_transfers"),
                duracao_ida_min=item.get("duration_to"),
                link=link,
                observacao="preco em cache (confirme no site)",
            )
        )
    return ofertas


def buscar_travelpayouts(crit: Criterios, token: str) -> list[Oferta]:
    mes = f"{crit.ano:04d}-{crit.mes:02d}"
    ofertas: list[Oferta] = []
    for destino in crit.destinos:
        params = {
            "origin": crit.origem,
            "destination": destino,
            "departure_at": mes,
            "return_at": mes if crit.volta_no_mesmo_mes else None,
            "one_way": "false",
            "direct": "false",
            "currency": "brl",
            "sorting": "price",
            "limit": 1000,
            "token": token,
        }
        try:
            ofertas += parse_travelpayouts(http_get_json(TRAVELPAYOUTS_URL, params))
        except RuntimeError as exc:
            crit.erros.append(f"[travelpayouts {destino}] {exc}")
    return ofertas


# --------------------------------------------------------------------------- #
# Fonte: SerpApi (Google Flights)
# --------------------------------------------------------------------------- #

SERPAPI_URL = "https://serpapi.com/search.json"


def pares_de_datas(crit: Criterios, passo: int) -> list[tuple[dt.date, dt.date]]:
    """Gera pares (ida, volta) dentro dos criterios, variando a ida de `passo` em `passo` dias."""
    pares = []
    hoje = dt.date.today()
    ida = crit.primeiro_dia
    while ida <= crit.ultimo_dia:
        if ida > hoje:
            duracoes = sorted({crit.min_dias, (crit.min_dias + crit.max_dias) // 2, crit.max_dias})
            for d in duracoes:
                volta = ida + dt.timedelta(days=d)
                if crit.volta_no_mesmo_mes and volta > crit.ultimo_dia:
                    continue
                pares.append((ida, volta))
        ida += dt.timedelta(days=max(1, passo))
    return pares


def parse_serpapi(resposta: dict, origem: str, ida: str, volta: str) -> list[Oferta]:
    if resposta.get("error"):
        raise RuntimeError(resposta["error"])
    ofertas = []
    for grupo in (resposta.get("best_flights") or []) + (resposta.get("other_flights") or []):
        trechos = grupo.get("flights") or []
        if not trechos or grupo.get("price") is None:
            continue
        companhias = sorted({t.get("airline", "") for t in trechos if t.get("airline")})
        destino = (trechos[-1].get("arrival_airport") or {}).get("id", "")
        ofertas.append(
            Oferta(
                fonte="google-flights",
                origem=(trechos[0].get("departure_airport") or {}).get("id", origem),
                destino=destino,
                ida=ida,
                volta=volta,
                preco_brl=float(grupo["price"]),
                companhias=", ".join(companhias),
                escalas_ida=len(trechos) - 1,
                escalas_volta=None,  # a volta so aparece numa segunda consulta (departure_token)
                duracao_ida_min=grupo.get("total_duration"),
                link=link_google_flights(origem, destino or "LIS", ida, volta),
                observacao="preco total ida+volta",
            )
        )
    return ofertas


def fatia_do_dia(pares: list, tamanho: int, hoje: dt.date | None = None) -> list:
    """Divide os pares em blocos de `tamanho` e devolve o bloco do dia (rodizio diario)."""
    if tamanho <= 0 or len(pares) <= tamanho:
        return pares
    blocos = -(-len(pares) // tamanho)
    i = (hoje or dt.date.today()).toordinal() % blocos
    return pares[i * tamanho:(i + 1) * tamanho]


def buscar_serpapi(crit: Criterios, api_key: str, passo: int, max_consultas: int,
                   rodizio: int = 0) -> list[Oferta]:
    pares = pares_de_datas(crit, passo)
    if rodizio:
        total = len(pares)
        pares = fatia_do_dia(pares, rodizio)
        print(f"  [google-flights] rodizio diario: {len(pares)} de {total} combinacoes hoje", file=sys.stderr)
    if len(pares) > max_consultas:
        crit.erros.append(
            f"[serpapi] {len(pares)} combinacoes de datas; limitando a {max_consultas} "
            f"(aumente --max-consultas ou --passo)."
        )
        pares = pares[:max_consultas]
    ofertas: list[Oferta] = []
    for i, (ida, volta) in enumerate(pares, 1):
        print(f"  [google-flights] {i}/{len(pares)}  ida {ida}  volta {volta}", file=sys.stderr)
        params = {
            "engine": "google_flights",
            "departure_id": crit.origem,
            "arrival_id": ",".join(crit.destinos),
            "outbound_date": ida.isoformat(),
            "return_date": volta.isoformat(),
            "type": 1,  # ida e volta
            "currency": "BRL",
            "hl": "pt",
            "gl": "br",
            "adults": 1,
            "max_price": int(crit.preco_max),
            "api_key": api_key,
        }
        try:
            resposta = http_get_json(SERPAPI_URL, params)
            ofertas += parse_serpapi(resposta, crit.origem, ida.isoformat(), volta.isoformat())
        except RuntimeError as exc:
            crit.erros.append(f"[serpapi {ida}->{volta}] {exc}")
    return ofertas


# --------------------------------------------------------------------------- #
# Links e saida
# --------------------------------------------------------------------------- #

def link_google_flights(origem: str, destino: str, ida: str, volta: str) -> str:
    q = f"Flights from {origem} to {destino} on {ida} through {volta}"
    return "https://www.google.com/travel/flights?" + urllib.parse.urlencode(
        {"q": q, "curr": "BRL", "hl": "pt-BR", "gl": "BR"}
    )


def links_manuais(crit: Criterios) -> list[str]:
    ida = crit.primeiro_dia + dt.timedelta(days=4)
    volta = min(ida + dt.timedelta(days=crit.max_dias), crit.ultimo_dia)
    linhas = []
    for d in crit.destinos:
        linhas.append(f"  {crit.origem} -> {d} ({DESTINOS_PORTUGAL.get(d, d)}): "
                      f"{link_google_flights(crit.origem, d, ida.isoformat(), volta.isoformat())}")
    return linhas


def deduplicar(ofertas: list[Oferta]) -> list[Oferta]:
    vistas, unicas = set(), []
    for o in sorted(ofertas, key=lambda o: o.preco_brl):
        if o.chave() not in vistas:
            vistas.add(o.chave())
            unicas.append(o)
    return unicas


def formatar_brl(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def imprimir_tabela(ofertas: list[Oferta], limite: int) -> None:
    cab = f"{'#':>3}  {'Preco':>12}  {'Rota':<9}  {'Ida':<10}  {'Volta':<10}  {'Dias':>4}  {'Esc.':>4}  {'Cia':<18}  Fonte"
    print(cab)
    print("-" * len(cab))
    for i, o in enumerate(ofertas[:limite], 1):
        esc = "-" if o.escalas_ida is None else str(o.escalas_ida)
        print(f"{i:>3}  {formatar_brl(o.preco_brl):>12}  {o.origem + '-' + o.destino:<9}  "
              f"{o.ida:<10}  {o.volta:<10}  {o.dias:>4}  {esc:>4}  {o.companhias[:18]:<18}  {o.fonte}")
        if o.link:
            print(f"     {o.link}")


def salvar(ofertas: list[Oferta], csv_path: str | None, json_path: str | None) -> None:
    linhas = [{**asdict(o), "dias": o.dias} for o in ofertas]
    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            campos = list(linhas[0].keys()) if linhas else [*Oferta.__dataclass_fields__, "dias"]
            w = csv.DictWriter(f, fieldnames=campos)
            w.writeheader()
            w.writerows(linhas)
        print(f"\nCSV salvo em {csv_path}")
    if json_path:
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(linhas, f, ensure_ascii=False, indent=2)
        print(f"JSON salvo em {json_path}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def proximo_julho(hoje: dt.date | None = None) -> int:
    hoje = hoje or dt.date.today()
    return hoje.year if hoje < dt.date(hoje.year, MES_JULHO, 31) else hoje.year + 1


def montar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Busca passagens ida e volta La Paz -> Portugal em julho abaixo de um preco maximo.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Exemplos:")[1] if "Exemplos:" in __doc__ else None,
    )
    p.add_argument("--origem", default=ORIGEM_PADRAO, help="IATA de origem (padrao: LPB, La Paz)")
    p.add_argument("--destinos", default=",".join(DESTINOS_PORTUGAL),
                   help="IATAs de destino separados por virgula (padrao: LIS,OPO,FAO)")
    p.add_argument("--ano", type=int, default=proximo_julho(), help="ano da viagem (padrao: proximo julho)")
    p.add_argument("--mes", type=int, default=MES_JULHO, help="mes da viagem (padrao: 7 = julho)")
    p.add_argument("--preco-max", type=float, default=PRECO_MAX_PADRAO, help="preco maximo em BRL (padrao: 4000)")
    p.add_argument("--min-dias", type=int, default=7, help="duracao minima da viagem em dias (padrao: 7)")
    p.add_argument("--max-dias", type=int, default=25, help="duracao maxima da viagem em dias (padrao: 25)")
    p.add_argument("--max-escalas", type=int, default=None, help="numero maximo de escalas por trecho")
    p.add_argument("--volta-qualquer-mes", action="store_true",
                   help="permite que a volta caia depois do fim do mes")
    p.add_argument("--fonte", choices=["auto", "travelpayouts", "serpapi"], default="auto")
    p.add_argument("--passo", type=int, default=4, help="[serpapi] intervalo em dias entre datas de ida (padrao: 4)")
    p.add_argument("--max-consultas", type=int, default=25, help="[serpapi] limite de chamadas (padrao: 25)")
    p.add_argument("--rodizio", type=int, default=0,
                   help="[serpapi] consulta so N combinacoes de datas por dia, alternando entre dias "
                        "(economiza buscas em execucoes automaticas)")
    p.add_argument("--notificar", action="store_true",
                   help="envia as ofertas encontradas por Telegram/WhatsApp (veja notificar.py)")
    p.add_argument("--limite", type=int, default=20, help="quantas ofertas mostrar (padrao: 20)")
    p.add_argument("--csv", help="salva os resultados em CSV")
    p.add_argument("--json", help="salva os resultados em JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    args = montar_parser().parse_args(argv)
    if args.min_dias > args.max_dias:
        print("Erro: --min-dias nao pode ser maior que --max-dias", file=sys.stderr)
        return 2

    crit = Criterios(
        origem=args.origem.upper(),
        destinos=[d.strip().upper() for d in args.destinos.split(",") if d.strip()],
        ano=args.ano,
        mes=args.mes,
        preco_max=args.preco_max,
        min_dias=args.min_dias,
        max_dias=args.max_dias,
        volta_no_mesmo_mes=not args.volta_qualquer_mes,
        max_escalas=args.max_escalas,
    )

    tp_token = os.environ.get("TRAVELPAYOUTS_TOKEN")
    serp_key = os.environ.get("SERPAPI_KEY")
    usar_tp = args.fonte in ("auto", "travelpayouts") and tp_token
    usar_serp = args.fonte in ("auto", "serpapi") and serp_key

    nome_mes = ["", "janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
                "agosto", "setembro", "outubro", "novembro", "dezembro"][crit.mes]
    print(f"Buscando {crit.origem} -> {', '.join(crit.destinos)} | ida e volta em {nome_mes}/{crit.ano} "
          f"| {crit.min_dias}-{crit.max_dias} dias | ate {formatar_brl(crit.preco_max)}\n")

    if not (usar_tp or usar_serp):
        faltando = {"travelpayouts": "TRAVELPAYOUTS_TOKEN", "serpapi": "SERPAPI_KEY"}
        if args.fonte != "auto":
            print(f"Defina a variavel {faltando[args.fonte]} para usar a fonte '{args.fonte}'.")
        else:
            print("Nenhuma chave de API configurada (TRAVELPAYOUTS_TOKEN ou SERPAPI_KEY).")
        print("Veja o README para obter uma chave gratuita. Enquanto isso, consulte manualmente:\n")
        print("\n".join(links_manuais(crit)))
        return 1

    ofertas: list[Oferta] = []
    if usar_tp:
        print("Consultando Travelpayouts/Aviasales...", file=sys.stderr)
        ofertas += buscar_travelpayouts(crit, tp_token)
    if usar_serp:
        print("Consultando Google Flights (SerpApi)...", file=sys.stderr)
        ofertas += buscar_serpapi(crit, serp_key, args.passo, args.max_consultas, args.rodizio)

    encontradas = len(ofertas)
    ofertas = deduplicar([o for o in ofertas if crit.aceita(o)])

    for erro in crit.erros:
        print(f"Aviso: {erro}", file=sys.stderr)

    print(f"\n{encontradas} ofertas retornadas; {len(ofertas)} dentro dos criterios.\n")
    if not ofertas:
        print(f"Nenhuma passagem abaixo de {formatar_brl(crit.preco_max)} encontrada. "
              "Tente --volta-qualquer-mes, ampliar --min-dias/--max-dias ou rodar de novo mais tarde.")
        print("\nLinks para consulta manual:")
        print("\n".join(links_manuais(crit)))
    else:
        imprimir_tabela(ofertas, args.limite)
        print("\nObs.: precos podem mudar; confirme no site antes de comprar.")

    salvar(ofertas, args.csv, args.json)

    if args.notificar and ofertas:
        import notificar
        if not notificar.canais_configurados():
            print("Aviso: --notificar sem Telegram/WhatsApp configurado.", file=sys.stderr)
        for canal, status in notificar.enviar(mensagem_alerta(ofertas, crit)).items():
            print(f"Notificacao {canal}: {status}")
    return 0 if ofertas else 3


def mensagem_alerta(ofertas: list[Oferta], crit: Criterios, maximo: int = 5) -> str:
    linhas = [f"✈️ Passagem abaixo de {formatar_brl(crit.preco_max)}!", ""]
    for o in ofertas[:maximo]:
        linhas.append(f"{formatar_brl(o.preco_brl)} | {o.origem}-{o.destino} | {o.ida} a {o.volta} "
                      f"({o.dias} dias) | {o.companhias}")
        if o.link:
            linhas.append(o.link)
        linhas.append("")
    if len(ofertas) > maximo:
        linhas.append(f"...e mais {len(ofertas) - maximo} ofertas.")
    return "\n".join(linhas).strip()


if __name__ == "__main__":
    sys.exit(main())
