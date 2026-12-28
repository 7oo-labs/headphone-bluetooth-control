"""O tocador juntando pedaços numa linha do tempo só — com som e voz de mentira (nada toca)."""
import os
import tempfile
import time
import unittest
import wave
from types import SimpleNamespace

import tocador


class MciFalso:
    """Finge o tocador do Windows: o áudio 'anda' 20x mais rápido que o normal."""
    PRESSA = 20

    def __init__(self):
        self.abertos, self.n, self.toques = {}, 0, []

    def abrir(self, arq):
        self.n += 1; a = f"a{self.n}"
        self.abertos[a] = {"arq": arq, "dur": tocador.duracao(arq), "pos": 0.0, "t0": None}
        return a

    def tocar(self, a, desde):
        d = self.abertos[a]; d["pos"], d["t0"] = desde, time.monotonic()
        self.toques.append((int(d["arq"].rsplit("-", 1)[1][:-4]), round(desde, 2)))

    def posicao(self, a):
        d = self.abertos[a]
        return min(d["dur"], d["pos"] + ((time.monotonic() - d["t0"]) * self.PRESSA if d["t0"] else 0))

    def tocando(self, a): return self.abertos[a]["t0"] is not None and self.posicao(a) < self.abertos[a]["dur"]

    def _cmd(self, texto):
        a = texto.split()[1]; d = self.abertos[a]; d["pos"], d["t0"] = self.posicao(a), None

    def fechar(self, a): self.abertos.pop(a, None)


def voz_falsa(voz, vel, texto, arquivo):
    if voz_falsa.falha and voz.startswith(voz_falsa.falha):
        raise OSError("sem voz")
    time.sleep(voz_falsa.demora)
    with wave.open(arquivo, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(1000); w.writeframes(b"\0\0" * 2000)  # 2 s


class Tocador(unittest.TestCase):
    TEXTO = " ".join(f"Frase número {i} com algumas palavras a mais para dar tamanho ao pedaço." for i in range(20))

    def setUp(self):
        self.pasta = tempfile.mkdtemp(prefix="hbc-toc-")
        self._gerar, tocador.vozes.gerar_arquivo = tocador.vozes.gerar_arquivo, voz_falsa
        voz_falsa.falha, voz_falsa.demora = "", 0.0
        self.mci = MciFalso()
        self.t = tocador.Tocador(self.pasta, lambda m: ("windows:x", 1.0), mci=self.mci)
        self.m = SimpleNamespace(id="m1", texto=self.TEXTO, tipo="fim")
        self.n = len(tocador.vozes.dividir_rapido(self.TEXTO))
        self.assertGreater(self.n, 3)

    def tearDown(self): tocador.vozes.gerar_arquivo = self._gerar

    def espera(self, cond, s=6):
        fim = time.monotonic() + s
        while time.monotonic() < fim:
            if cond(): return
            time.sleep(0.01)
        self.fail("demorou demais")

    def espera_evento(self):
        ev = []
        self.espera(lambda: ev.extend(self.t.eventos()) or ev); return ev[0]

    def test_toca_todos_os_pedacos_na_ordem_e_avisa_o_fim(self):
        self.t.tocar(7, self.m, 0.0)
        self.assertEqual(self.espera_evento()[:2], ("fim", 7))
        self.assertEqual([i for i, _ in self.mci.toques], list(range(self.n)))
        self.assertAlmostEqual(self.t.total, 2.0 * self.n, places=1); self.assertEqual(self.mci.abertos, {})

    def test_pular_cai_no_pedaco_certo(self):
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos))
        self.t.tocar(1, self.m, 5.0)
        self.espera(lambda: self.mci.toques); self.assertEqual(self.mci.toques[0], (2, 1.0))
        self.t.ir_para(0.5); self.espera(lambda: (0, 0.5) in self.mci.toques)

    def test_pausa_continua_do_mesmo_ponto_e_pular_na_pausa_nao_toca(self):
        self.mci.PRESSA = 1
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.t.pos > 0.2)
        self.t.pausar(); time.sleep(0.15); p, n = self.t.pos, len(self.mci.toques)
        time.sleep(0.2); self.assertEqual(self.t.pos, p)
        self.t.ir_para(4.5); time.sleep(0.15); self.assertEqual(len(self.mci.toques), n); self.assertAlmostEqual(self.t.pos, 4.5, places=1)
        self.t.continuar(); self.espera(lambda: len(self.mci.toques) > n); self.assertEqual(self.mci.toques[-1], (2, 0.5))

    def test_pausar_enquanto_prepara(self):
        voz_falsa.demora = 0.2
        self.t.tocar(1, self.m, 0.0); self.t.pausar(); time.sleep(0.5); self.assertEqual(self.mci.toques, [])
        self.t.continuar(); self.espera(lambda: self.mci.toques)

    def test_sem_voz_avisa_o_erro(self):
        voz_falsa.falha = "windows"
        self.t.tocar(3, self.m, 0.0); self.assertEqual(self.espera_evento(), ("erro", 3, "sem voz"))

    def test_sem_internet_usa_a_voz_do_windows(self):
        voz_falsa.falha = "edge"
        a = tocador.Audio("e", self.TEXTO, "edge:x", 1.0, self.pasta); self.espera(lambda: all(a.arquivos))
        self.assertTrue(all(x.endswith(".wav") for x in a.arquivos))

    def test_dispensar_apaga_os_audios_mesmo_tocando(self):
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.mci.toques)
        self.t.esquecer("m1"); self.espera(lambda: not os.listdir(self.pasta)); self.assertEqual(self.mci.abertos, {})

    def test_mudar_a_velocidade_no_meio_segue_do_mesmo_ponto(self):
        self.mci.PRESSA = 1; vel = [1.0]; self.t.voz_de = lambda m: ("windows:x", vel[0])
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos)); self.t.tocar(1, self.m, 5.0); self.espera(lambda: self.mci.toques)
        vel[0] = 1.5; self.t.mudar_voz(self.m); vel[0] = 2.0; self.t.mudar_voz(self.m)   # duas mudanças seguidas
        self.espera(lambda: len(self.mci.toques) > 1); pedaco, desde = self.mci.toques[-1]
        self.assertEqual(pedaco, 2); self.assertTrue(0.9 < desde < 1.9, desde); self.assertFalse(self.t.pausado)
        b = self.t.preparar(self.m); self.assertEqual(b.velocidade, 2.0); self.espera(lambda: all(b.arquivos))
        self.espera(lambda: len(os.listdir(self.pasta)) == self.n)   # os áudios antigos foram apagados

    def test_mudar_a_voz_na_pausa_nao_toca(self):
        voz = ["windows:x"]; self.t.voz_de = lambda m: (voz[0], 1.0); self.mci.PRESSA = 1
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.mci.toques); self.t.pausar(); time.sleep(0.1); n = len(self.mci.toques)
        voz[0] = "windows:y"; self.t.mudar_voz(self.m); time.sleep(0.3); self.assertEqual(len(self.mci.toques), n)
        self.t.continuar(); self.espera(lambda: len(self.mci.toques) > n)

    def test_voz_nova_que_falha_nao_interrompe(self):
        voz = ["windows:x"]; self.t.voz_de = lambda m: (voz[0], 1.0); self.mci.PRESSA = 4
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos)); self.t.tocar(4, self.m, 0.0); self.espera(lambda: self.mci.toques)
        voz_falsa.falha = "onecore"; voz[0] = "onecore:z"; self.t.mudar_voz(self.m); self.mci.PRESSA = 20
        self.assertEqual(self.espera_evento()[:2], ("fim", 4))

    def test_continuar_com_outra_velocidade_volta_no_mesmo_ponto_da_mensagem(self):
        self.m.total = 100.0; self.t.tocar(1, self.m, 50.0); self.espera(lambda: self.mci.toques)
        self.assertTrue(0.35 < self.mci.toques[0][0] / self.n < 0.6, self.mci.toques)

    def test_o_mesmo_ponto_nao_depende_de_quais_audios_ficaram_prontos(self):
        a = tocador.Audio("x", self.TEXTO, "windows:x", 1.0, self.pasta, trabalhadores=0)
        antes = a.onde_fracao(0.5)[0]; a.duracoes[:3] = [0.5] * 3; self.assertEqual(a.onde_fracao(0.5)[0], antes)
        self.assertEqual(a.onde_fracao(0.0), (0, 0.0)); self.assertEqual(a.onde_fracao(1.0)[0], self.n - 1)

    def test_trocar_de_mensagem_no_meio(self):
        self.mci.PRESSA = 1
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.mci.toques)
        self.t.tocar(2, SimpleNamespace(id="m2", texto="Curta.", tipo="fim"), 0.0); self.mci.PRESSA = 20
        self.assertEqual(self.espera_evento()[:2], ("fim", 2))


if __name__ == "__main__":
    unittest.main()
