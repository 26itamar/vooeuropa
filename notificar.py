"""
Envio de notificacoes por Telegram e/ou WhatsApp (via CallMeBot).

Variaveis de ambiente:
  TELEGRAM_BOT_TOKEN   token do bot criado no @BotFather
  TELEGRAM_CHAT_ID     id do chat (descubra com: python3 notificar.py --chat-id)
  WHATSAPP_PHONE       seu numero com DDI, ex.: +55...
  CALLMEBOT_APIKEY     apikey recebida do CallMeBot

Os canais sao usados se as variaveis estiverem definidas. Uso direto:
  python3 notificar.py --teste      envia uma mensagem de teste
  python3 notificar.py --chat-id    mostra o chat id de quem mandou mensagem ao bot
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT_S = 30


def _request(url: str, data: dict | None = None) -> str:
    body = json.dumps(data).encode() if data is not None else None
    headers = {"User-Agent": "buscar-passagens/1.0"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"falha de rede: {exc.reason}") from exc


def canais_configurados() -> list[str]:
    canais = []
    if os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"):
        canais.append("telegram")
    if os.environ.get("WHATSAPP_PHONE") and os.environ.get("CALLMEBOT_APIKEY"):
        canais.append("whatsapp")
    return canais


def enviar_telegram(texto: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    resp = json.loads(_request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        {"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": texto[:4000], "disable_web_page_preview": True},
    ))
    if not resp.get("ok"):
        raise RuntimeError(resp.get("description", "erro desconhecido"))


def enviar_whatsapp(texto: str) -> None:
    params = urllib.parse.urlencode({
        "phone": os.environ["WHATSAPP_PHONE"],
        "text": texto[:1500],
        "apikey": os.environ["CALLMEBOT_APIKEY"],
    })
    resp = _request(f"https://api.callmebot.com/whatsapp.php?{params}")
    if "error" in resp.lower() and "queued" not in resp.lower():
        raise RuntimeError(resp.strip()[:300])


def enviar(texto: str) -> dict[str, str]:
    """Envia para todos os canais configurados. Retorna {canal: 'ok' | mensagem de erro}."""
    resultado = {}
    for canal, func in (("telegram", enviar_telegram), ("whatsapp", enviar_whatsapp)):
        if canal not in canais_configurados():
            continue
        try:
            func(texto)
            resultado[canal] = "ok"
        except (RuntimeError, KeyError, ValueError) as exc:
            resultado[canal] = f"erro: {exc}"
    return resultado


def descobrir_chat_id() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Defina TELEGRAM_BOT_TOKEN primeiro.")
        return 1
    resp = json.loads(_request(f"https://api.telegram.org/bot{token}/getUpdates"))
    chats = {}
    for upd in resp.get("result", []):
        chat = (upd.get("message") or upd.get("edited_message") or {}).get("chat")
        if chat:
            chats[chat["id"]] = chat.get("first_name") or chat.get("title") or ""
    if not chats:
        print("Nenhuma mensagem encontrada. Abra o seu bot no Telegram, envie /start e rode de novo.")
        return 1
    for cid, nome in chats.items():
        print(f"TELEGRAM_CHAT_ID={cid}   ({nome})")
    return 0


def main(argv: list[str]) -> int:
    if "--chat-id" in argv:
        return descobrir_chat_id()
    if "--teste" in argv:
        if not canais_configurados():
            print("Nenhum canal configurado. Veja as variaveis no topo de notificar.py.")
            return 1
        res = enviar("Teste do vooeuropa: as notificacoes de passagens estao funcionando!")
        for canal, status in res.items():
            print(f"{canal}: {status}")
        return 0 if all(s == "ok" for s in res.values()) else 1
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
