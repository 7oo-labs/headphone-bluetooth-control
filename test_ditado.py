"""O ditado que acaba sem passar pelo app (enviado com Enter, ou o Claude parou sozinho) — sem tocar em nada."""
import unittest

import ditado


class UiaFalsa:
    def __init__(self): self.ligado, self.txt, self.conversa, self.enviados = True, "", "A", []
    def microfone(self, j): return None if self.ligado is None else "botao"
    def estado(self, b): return int(self.ligado)
    def campo(self, j): return "campo"
    def texto(self, c): return self.txt
    def conversa_aberta(self, j): return self.conversa
    def enviar(self, j, c): self.enviados.append(self.txt); self.txt = ""; return "teste"
    def janela_em_foco(self): return "janela"
    def desligar(self, j): self.ligado = False


class Acompanhar(unittest.TestCase):
    def setUp(self):
        self.marcas, self.avisos = [], []
        self.d = ditado.Ditado.__new__(ditado.Ditado)
        self.d.marcar, self.d.avisar = self.marcas.append, self.avisos.append
        self.d._gravando_em, self.d._texto_inicial, self.d._conferir = "janela", "", None
        self.d._parado = self.d._sem_ver = 0
        self.d._sozinho, self.d._conversa, self.d._trocou_para, self.d.lendo_aviso = False, None, None, None
        self.lidos = []
        self.d.sons, self.d.ler, self.d.dizer, self.d.destino = False, self.lidos.append, None, None
        self.d._esperar_texto = lambda uia, campo: uia.txt
        self.u = UiaFalsa()

    def olha(self, n):
        for _ in range(n): self.d._acompanhar(self.u)

    def test_gravando_nao_muda_nada(self):
        self.olha(20); self.assertEqual(self.marcas, []); self.assertTrue(self.d.gravando)

    def test_enviado_a_mao(self):
        self.u.ligado = False; self.olha(2); self.assertEqual(self.marcas, [])
        self.olha(1); self.assertEqual(self.marcas, [False]); self.assertFalse(self.d.gravando)

    def test_parou_sozinho_o_play_ainda_envia(self):
        self.u.ligado, self.u.txt = False, "texto ditado"; self.olha(5)
        self.assertEqual(self.marcas, [False]); self.assertFalse(self.d.gravando); self.assertTrue(self.d.parou_sozinho)
        self.u.txt = "texto corrigido"; self.d._executar(self.u, "alternar", True)
        self.assertEqual(self.u.enviados, ["texto corrigido"]); self.assertFalse(self.d.conferindo)

    def test_parou_sozinho_e_enviado_a_mao(self):
        self.u.ligado, self.u.txt = False, "texto"; self.olha(5); self.u.txt = ""; self.olha(1)
        self.assertFalse(self.d.gravando or self.d.conferindo)

    def test_parou_sozinho_em_outra_conversa_nao_envia(self):
        self.u.ligado, self.u.txt = False, "texto"; self.olha(5)
        self.u.conversa, self.u.txt = "B", "rascunho de outra conversa"
        botao = type("Botao", (), {"GetCurrentPattern": lambda s, p: True})()
        self.u.microfone, self.u.U = lambda j: botao, type("U", (), {"UIA_TogglePatternId": 1})
        self.u.alternar = lambda mic: setattr(self.u, "ligado", True)
        self.d._executar(self.u, "alternar", True); self.assertEqual(self.u.enviados, [])

    def test_parou_sozinho_e_a_pessoa_pede_para_conferir(self):
        self.u.ligado, self.u.txt = False, "texto"; self.olha(5); self.d._executar(self.u, "conferir", False)
        self.assertEqual(self.lidos, ["texto"]); self.assertTrue(self.d.conferindo); self.assertFalse(self.d.parou_sozinho)

    def test_prazo_de_conferir_conta_do_fim_da_leitura(self):
        self.d._gravando_em, self.d._conferir, self.d._conferir_ate, self.u.txt = None, ("janela", "t"), 0.0, "t"
        self.d.lendo_aviso = lambda: True; self.olha(1); self.assertTrue(self.d.conferindo)
        self.d.lendo_aviso = lambda: False; self.olha(1); self.assertTrue(self.d.conferindo)

    def test_botao_sumiu_por_um_instante(self):
        self.u.ligado = None; self.olha(5); self.assertEqual(self.marcas, [])
        self.u.ligado = True; self.olha(1); self.u.ligado = None; self.olha(9); self.assertEqual(self.marcas, [])
        self.olha(1); self.assertEqual(self.marcas, [False])

    def test_conferencia_acaba_quando_o_campo_esvazia_ou_no_prazo(self):
        for txt, ate in (("", 1e18), ("texto", 0.0)):
            self.d._gravando_em, self.d._conferir, self.d._conferir_ate = None, ("janela", "texto"), ate
            self.u.txt = txt; self.olha(1); self.assertFalse(self.d.conferindo)
        self.d._conferir, self.d._conferir_ate, self.u.txt = ("janela", "texto"), 1e18, "texto"
        self.olha(3); self.assertTrue(self.d.conferindo)


if __name__ == "__main__":
    unittest.main()
