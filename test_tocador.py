"""O tocador juntando pedaços numa linha do tempo só — com som e voz de mentira (nada toca)."""
import os
import tempfile
import time
import unittest
import unittest.mock
import wave
from types import SimpleNamespace

import som_windows
import tocador


class SomFalso:
    """Finge o tocador do Windows: o áudio 'anda' 20x mais rápido que o normal."""
    PRESSA = 20

    def __init__(self):
        self.abertos, self.n, self.toques, self.ritmos = {}, 0, [], []

    def abrir(self, arq):
        self.n += 1
        self.abertos[self.n] = {"arq": arq, "dur": tocador.duracao(arq), "pos": 0.0, "t0": None, "v": 1.0}
        return self.n

    def tocar(self, a, desde):
        d = self.abertos[a]; d["pos"], d["t0"] = desde, time.monotonic()
        self.toques.append((int(d["arq"].rsplit("-", 1)[1][:-4]), round(desde, 2)))

    def posicao(self, a):
        d = self.abertos[a]
        return min(d["dur"], d["pos"] + ((time.monotonic() - d["t0"]) * self.PRESSA * d["v"] if d["t0"] else 0))

    def tocando(self, a): return self.abertos[a]["t0"] is not None and self.posicao(a) < self.abertos[a]["dur"]

    def parar(self, a): d = self.abertos[a]; d["pos"], d["t0"] = self.posicao(a), None

    def velocidade(self, a, v):
        d = self.abertos[a]; d["pos"] = self.posicao(a); d["t0"] = d["t0"] and time.monotonic(); d["v"] = v
        self.ritmos.append(round(v, 2))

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
        self.som = SomFalso()
        self.t = tocador.Tocador(self.pasta, lambda m: ("windows:x", 1.0), som=self.som)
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
        self.assertEqual([i for i, _ in self.som.toques], list(range(self.n)))
        self.assertAlmostEqual(self.t.total, 2.0 * self.n, places=1); self.assertEqual(self.som.abertos, {})

    def test_pular_cai_no_pedaco_certo(self):
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos))
        self.t.tocar(1, self.m, 5.0)
        self.espera(lambda: self.som.toques); self.assertEqual(self.som.toques[0], (2, 1.0))
        self.t.ir_para(0.5); self.espera(lambda: (0, 0.5) in self.som.toques)

    def test_pausa_continua_do_mesmo_ponto_e_pular_na_pausa_nao_toca(self):
        self.som.PRESSA = 1
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.t.pos > 0.2)
        self.t.pausar(); time.sleep(0.15); p, n = self.t.pos, len(self.som.toques)
        time.sleep(0.2); self.assertEqual(self.t.pos, p)
        self.t.ir_para(4.5); time.sleep(0.15); self.assertEqual(len(self.som.toques), n); self.assertAlmostEqual(self.t.pos, 4.5, places=1)
        self.t.continuar(); self.espera(lambda: len(self.som.toques) > n); self.assertEqual(self.som.toques[-1], (2, 0.5))

    def test_saltos_seguidos_se_somam_e_param_nas_pontas(self):
        self.som.PRESSA = 1
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos))
        self.t.tocar(1, self.m, 1.0); self.t.pausar(); time.sleep(0.15); p, n = self.t.pos, len(self.som.toques)
        for _ in range(3): self.t.saltar(1.5)
        time.sleep(0.15); self.assertAlmostEqual(self.t.pos, p + 4.5, places=1); self.assertEqual(len(self.som.toques), n)
        self.t.saltar(-3); time.sleep(0.15); self.assertAlmostEqual(self.t.pos, p + 1.5, places=1)
        self.t.saltar(-100); time.sleep(0.15); self.assertEqual(self.t.pos, 0.0)
        self.t.continuar(); self.espera(lambda: len(self.som.toques) > n); self.assertEqual(self.som.toques[-1], (0, 0.0))

    def test_saltar_tocando_conta_de_onde_a_voz_esta(self):
        self.som.PRESSA = 1
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos))
        self.t.tocar(1, self.m, 0.5); self.espera(lambda: self.t.pos > 0.8)
        self.t.saltar(4); self.espera(lambda: len(self.som.toques) > 1)
        i, desde = self.som.toques[1]; self.assertEqual(i, 2); self.assertTrue(0.7 < desde < 1.3, desde)

    def test_avancar_alem_do_fim_termina_a_mensagem(self):
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos))
        self.t.tocar(9, self.m, 1.0); self.t.saltar(9999)
        self.assertEqual(self.espera_evento()[:2], ("fim", 9)); self.assertEqual(self.t.pos, self.t.total)

    def test_pausar_enquanto_prepara(self):
        voz_falsa.demora = 0.2
        self.t.tocar(1, self.m, 0.0); self.t.pausar(); time.sleep(0.5); self.assertEqual(self.som.toques, [])
        self.t.continuar(); self.espera(lambda: self.som.toques)

    def test_sem_voz_avisa_o_erro(self):
        voz_falsa.falha = "windows"
        self.t.tocar(3, self.m, 0.0); self.assertEqual(self.espera_evento(), ("erro", 3, "sem voz"))

    def test_sem_internet_usa_a_voz_do_windows(self):
        voz_falsa.falha = "edge"
        a = tocador.Audio("e", self.TEXTO, "edge:x", 1.0, self.pasta); self.espera(lambda: all(a.arquivos))
        self.assertTrue(all(x.endswith(".wav") for x in a.arquivos))

    def test_dispensar_apaga_os_audios_mesmo_tocando(self):
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.som.toques)
        self.t.esquecer("m1"); self.espera(lambda: not os.listdir(self.pasta)); self.assertEqual(self.som.abertos, {})

    def test_mudar_a_velocidade_vale_na_hora_sem_gravar_de_novo(self):
        self.som.PRESSA = 1; vel = [1.0]; self.t.voz_de = lambda m: ("windows:x", vel[0])
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos)); self.t.tocar(1, self.m, 5.0); self.espera(lambda: self.som.toques)
        antes, total = sorted(os.listdir(self.pasta)), self.t.total
        vel[0] = 2.0; self.t.mudar_velocidade(2.0)
        self.assertTrue(2.4 < self.t.pos < 2.9, self.t.pos); self.assertAlmostEqual(self.t.total, total / 2)
        self.espera(lambda: self.som.ritmos[-1] == 2.0); time.sleep(0.2)
        self.assertEqual(len(self.som.toques), 1)                               # nem parou nem recomeçou
        self.assertTrue(2.6 < self.t.pos < 3.2, self.t.pos)
        self.assertIs(self.t.preparar(self.m), a); self.assertEqual(sorted(os.listdir(self.pasta)), antes)

    def test_pedacos_gravados_em_velocidades_diferentes_tocam_iguais(self):
        voz_falsa.demora = 0.15; vel = [1.0]; self.t.voz_de = lambda m: ("windows:x", vel[0]); self.som.PRESSA = 1
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.som.toques); vel[0] = 2.0; self.t.mudar_velocidade(2.0)
        a = self.t._audios["m1"]; self.espera(lambda: all(a.arquivos)); self.assertEqual((a.feitas[0], a.feitas[-1]), (1.0, 2.0))
        self.assertEqual([self.t._ritmo(0), self.t._ritmo(self.n - 1)], [2.0, 1.0])
        self.assertAlmostEqual(a.duracoes[-1], 4.0)                              # 2 s gravados em 2× são 4 s de voz normal
        self.t.ir_para(1e9); self.espera(lambda: len(self.som.toques) > 1); self.assertAlmostEqual(self.som.toques[-1][1], 1.98, places=1)

    def test_a_voz_que_nao_chega_na_velocidade_e_completada_pelo_tocador(self):
        def limitada(voz, vel, texto, arquivo): voz_falsa(voz, vel, texto, arquivo); return min(vel, 2.0)
        tocador.vozes.gerar_arquivo = limitada; self.t.voz_de = lambda m: ("edge:x", 2.5)
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.som.ritmos); self.assertEqual(self.som.ritmos[0], 1.25)

    def test_pedaco_so_de_pontuacao_vai_na_voz_do_windows(self):
        voz_falsa.falha = "nenhuma"; a = tocador.Audio("p", ". Uma frase inteira para ler.", "edge:x", 1.0, self.pasta)
        self.espera(lambda: all(a.arquivos)); self.assertEqual([x[-4:] for x in a.arquivos], [".wav", ".mp3"]); self.assertEqual(a._falhas_online, 0)

    def test_salto_e_de_tempo_ouvido_seja_qual_for_a_velocidade(self):
        self.t.voz_de = lambda m: ("windows:x", 2.0); self.som.PRESSA = 1
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos)); self.t.tocar(1, self.m, 1.0); self.espera(lambda: self.som.toques)
        self.t.pausar(); time.sleep(0.15); p = self.t.pos; self.t.saltar(3); time.sleep(0.15); self.assertAlmostEqual(self.t.pos, p + 3, places=1)

    def test_mudar_a_voz_na_pausa_nao_toca(self):
        voz = ["windows:x"]; self.t.voz_de = lambda m: (voz[0], 1.0); self.som.PRESSA = 1
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.som.toques); self.t.pausar(); time.sleep(0.1); n = len(self.som.toques)
        voz[0] = "windows:y"; self.t.mudar_voz(self.m); time.sleep(0.3); self.assertEqual(len(self.som.toques), n)
        self.t.continuar(); self.espera(lambda: len(self.som.toques) > n)

    def test_voz_nova_que_falha_nao_interrompe(self):
        voz = ["windows:x"]; self.t.voz_de = lambda m: (voz[0], 1.0); self.som.PRESSA = 4
        a = self.t.preparar(self.m); self.espera(lambda: all(a.arquivos)); self.t.tocar(4, self.m, 0.0); self.espera(lambda: self.som.toques)
        voz_falsa.falha = "onecore"; voz[0] = "onecore:z"; self.t.mudar_voz(self.m); self.som.PRESSA = 20
        self.assertEqual(self.espera_evento()[:2], ("fim", 4))

    def test_continuar_com_outra_velocidade_volta_no_mesmo_ponto_da_mensagem(self):
        self.m.total = 100.0; self.t.tocar(1, self.m, 50.0); self.espera(lambda: self.som.toques)
        self.assertTrue(0.35 < self.som.toques[0][0] / self.n < 0.6, self.som.toques)

    def test_o_mesmo_ponto_nao_depende_de_quais_audios_ficaram_prontos(self):
        a = tocador.Audio("x", self.TEXTO, "windows:x", 1.0, self.pasta, trabalhadores=0)
        antes = a.onde_fracao(0.5)[0]; a.duracoes[:3] = [0.5] * 3; self.assertEqual(a.onde_fracao(0.5)[0], antes)
        self.assertEqual(a.onde_fracao(0.0), (0, 0.0)); self.assertEqual(a.onde_fracao(1.0)[0], self.n - 1)

    def test_trocar_de_mensagem_no_meio(self):
        self.som.PRESSA = 1
        self.t.tocar(1, self.m, 0.0); self.espera(lambda: self.som.toques)
        self.t.tocar(2, SimpleNamespace(id="m2", texto="Curta.", tipo="fim"), 0.0); self.som.PRESSA = 20
        self.assertEqual(self.espera_evento()[:2], ("fim", 2))


class PlayerFalso:
    """O tocador do Windows, com o defeito dele: mudar a velocidade em pausa deixa o som parado, dizendo que toca."""

    def __init__(self, cb):
        self.dura, self.mandou, self.insistiu, self.ultima, self.quero, self.posta = 9.0, 0.0, False, -1.0, 1.0, 1.0
        self.e, self.pos, self.preso, self.toques = som_windows.PAUSADO, 0.0, False, 0

    def abrir(self, arquivo): pass
    def estado(self): return self.e
    def posicao(self): return self.pos
    def parar(self): self.e, self.preso = som_windows.PAUSADO, False
    def largar_arquivo(self): pass

    def tocar(self, desde=None):
        self.e, self.pos, self.mandou, self.toques = som_windows.TOCANDO, desde, som_windows.time.monotonic(), self.toques + 1

    def velocidade(self):
        self.preso = self.preso or self.e != som_windows.TOCANDO
        self.posta = self.quero


class SomDoWindows(unittest.TestCase):
    def setUp(self):
        self.agora = 100.0
        cb = SimpleNamespace(RoInitialize=lambda n: 0, RoUninitialize=lambda: None)
        for alvo, valor in (("_combase", lambda: cb), ("_Player", PlayerFalso), ("time", SimpleNamespace(monotonic=lambda: self.agora))):
            p = unittest.mock.patch.object(som_windows, alvo, valor)
            p.start(); self.addCleanup(p.stop)
        self.s = som_windows.SomWindows(); self.n = self.s.abrir("x"); self.p = self.s._abertos[self.n]

    def test_velocidade_mudada_em_pausa_so_vale_quando_o_som_volta(self):
        self.s.velocidade(self.n, 1.5); self.assertEqual((self.p.posta, self.p.preso), (1.0, False))
        self.s.tocar(self.n, 2.0); self.assertEqual((self.p.posta, self.p.preso), (1.5, False))
        self.s.velocidade(self.n, 2.0); self.assertEqual(self.p.posta, 2.0)
        self.s.parar(self.n); self.s.velocidade(self.n, 1.0); self.assertEqual((self.p.posta, self.p.preso), (2.0, False))

    def test_velocidade_pedida_quando_o_som_estava_comecando_nao_se_perde(self):
        self.s.tocar(self.n, 0.0); self.p.e = som_windows.PAUSADO; self.s.velocidade(self.n, 2.5)
        self.p.e = som_windows.TOCANDO; self.s.tocando(self.n); self.assertEqual(self.p.posta, 2.5)

    def test_som_que_diz_que_toca_mas_nao_anda_e_retomado_uma_vez_e_depois_avisa(self):
        self.s.tocar(self.n, 3.0); self.assertTrue(self.s.tocando(self.n))
        for self.agora in (100.5, 101.2, 102.0, 104.0):
            self.assertTrue(self.s.tocando(self.n))
        self.assertEqual((self.p.toques, self.p.pos), (2, 3.0))
        self.agora = 105.5
        with self.assertRaises(OSError): self.s.tocando(self.n)

    def test_som_que_anda_nunca_e_retomado(self):
        self.s.tocar(self.n, 0.0)
        for i in range(80):
            self.agora += 0.1; self.p.pos += 0.1; self.assertTrue(self.s.tocando(self.n))
        self.assertEqual(self.p.toques, 1)


if __name__ == "__main__":
    unittest.main()
