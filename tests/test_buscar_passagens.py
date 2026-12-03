import datetime as dt
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import buscar_passagens as bp  # noqa: E402


def criterios(**kw):
    base = dict(origem="LPB", destinos=["LIS", "OPO"], ano=2027, mes=7,
                preco_max=4000, min_dias=7, max_dias=25)
    base.update(kw)
    return bp.Criterios(**base)


def oferta(**kw):
    base = dict(fonte="t", origem="LPB", destino="LIS", ida="2027-07-05",
                volta="2027-07-20", preco_brl=3500)
    base.update(kw)
    return bp.Oferta(**base)


class TestFiltro(unittest.TestCase):
    def test_aceita_oferta_valida(self):
        self.assertTrue(criterios().aceita(oferta()))

    def test_rejeita_acima_do_preco(self):
        self.assertFalse(criterios().aceita(oferta(preco_brl=4000.01)))
        self.assertTrue(criterios().aceita(oferta(preco_brl=4000)))

    def test_rejeita_fora_de_julho(self):
        self.assertFalse(criterios().aceita(oferta(ida="2027-06-30", volta="2027-07-15")))
        self.assertFalse(criterios().aceita(oferta(ida="2027-07-20", volta="2027-08-03")))
        self.assertTrue(criterios(volta_no_mesmo_mes=False).aceita(oferta(ida="2027-07-20", volta="2027-08-03")))

    def test_duracao(self):
        self.assertFalse(criterios().aceita(oferta(ida="2027-07-05", volta="2027-07-08")))

    def test_escalas(self):
        self.assertFalse(criterios(max_escalas=1).aceita(oferta(escalas_ida=2)))
        self.assertTrue(criterios(max_escalas=1).aceita(oferta(escalas_ida=1, escalas_volta=1)))


class TestParsers(unittest.TestCase):
    def test_travelpayouts(self):
        resp = {"success": True, "currency": "brl", "data": [{
            "origin": "LPB", "destination": "LIS", "origin_airport": "LPB", "destination_airport": "LIS",
            "price": 3890, "airline": "UX", "departure_at": "2027-07-03T10:15:00-04:00",
            "return_at": "2027-07-18T12:00:00+01:00", "transfers": 1, "return_transfers": 1,
            "duration_to": 900, "link": "/search/LPB0307LIS18071"}]}
        [o] = bp.parse_travelpayouts(resp)
        self.assertEqual((o.ida, o.volta, o.preco_brl, o.dias), ("2027-07-03", "2027-07-18", 3890.0, 15))
        self.assertTrue(o.link.startswith("https://www.aviasales.com/search/"))

    def test_serpapi(self):
        resp = {"best_flights": [{"price": 3700, "total_duration": 1200, "flights": [
            {"departure_airport": {"id": "LPB"}, "arrival_airport": {"id": "MAD"}, "airline": "Air Europa"},
            {"departure_airport": {"id": "MAD"}, "arrival_airport": {"id": "OPO"}, "airline": "Air Europa"},
        ]}], "other_flights": []}
        [o] = bp.parse_serpapi(resp, "LPB", "2027-07-05", "2027-07-19")
        self.assertEqual((o.destino, o.escalas_ida, o.preco_brl), ("OPO", 1, 3700.0))

    def test_serpapi_erro(self):
        with self.assertRaises(RuntimeError):
            bp.parse_serpapi({"error": "Invalid API key"}, "LPB", "2027-07-05", "2027-07-19")


class TestUtil(unittest.TestCase):
    def test_pares_de_datas_dentro_do_mes(self):
        pares = bp.pares_de_datas(criterios(), passo=4)
        self.assertTrue(pares)
        for ida, volta in pares:
            self.assertEqual((ida.month, volta.month), (7, 7))
            self.assertTrue(7 <= (volta - ida).days <= 25)

    def test_proximo_julho(self):
        self.assertEqual(bp.proximo_julho(dt.date(2026, 12, 3)), 2027)
        self.assertEqual(bp.proximo_julho(dt.date(2027, 3, 1)), 2027)

    def test_formatar_brl(self):
        self.assertEqual(bp.formatar_brl(3899.5), "R$ 3.899,50")

    def test_deduplicar_ordena_por_preco(self):
        a, b = oferta(preco_brl=3900), oferta(preco_brl=3100)
        self.assertEqual([o.preco_brl for o in bp.deduplicar([a, b, a])], [3100, 3900])


class TestAutomacao(unittest.TestCase):
    def test_rodizio_cobre_todos_os_pares(self):
        pares = list(range(20))
        vistos = set()
        for d in range(10):
            fatia = bp.fatia_do_dia(pares, 6, dt.date(2027, 1, 1) + dt.timedelta(days=d))
            self.assertLessEqual(len(fatia), 6)
            vistos.update(fatia)
        self.assertEqual(vistos, set(pares))

    def test_mensagem_alerta(self):
        msg = bp.mensagem_alerta([oferta(preco_brl=3500, companhias="TAP")], criterios())
        self.assertIn("R$ 3.500,00", msg)
        self.assertIn("LPB-LIS", msg)

    def test_canais_configurados(self):
        import notificar
        env = {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1"}
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(notificar.canais_configurados(), ["telegram"])
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(notificar.canais_configurados(), [])


if __name__ == "__main__":
    unittest.main()
