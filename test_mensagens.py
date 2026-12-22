"""A caixa de mensagens do balãozinho, em silêncio: tocador e vigia de mentira, pasta temporária."""

import os
import tempfile
import time
import unittest

os.environ["HBC_PASTA"] = os.environ.get("HBC_PASTA") or tempfile.mkdtemp(prefix="hbc-teste-")

import fala  # noqa: E402
import mensagens  # noqa: E402


class TocadorFalso:
    def __init__(self):
        self.pos = self.total = 0.0
        self.pausado = self.preparando = False
        self.tocadas, self._ev, self.ficha, self.esquecidas = [], [], 0, []

    def estimar(self, m): return 10.0
    def tocar(self, ficha, m, pos):
        self.ficha, self.pos, self.total, self.pausado = ficha, pos, 10.0, False
        self.tocadas.append((m.texto, pos))
    def pausar(self): self.pausado = True
    def continuar(self): self.pausado = False
    def parar(self): self.pausado = False
    def ir_para(self, s): self.pos = s
    def esquecer(self, id_): self.esquecidas.append(id_)
    def eventos(self):
        e, self._ev = self._ev, []
        return e
    def terminou(self): self._ev.append(("fim", self.ficha, None))
    def falhou(self): self._ev.append(("erro", self.ficha, "sem som"))


class VigiaFalso:
    pronto, microfone, som, fone = True, False, False, True


class Base(unittest.TestCase):
    def setUp(self):
        for a in os.listdir(fala.PASTA) if os.path.isdir(fala.PASTA) else []:
            os.remove(os.path.join(fala.PASTA, a))
        self.agora = time.time()
        self._abrir, fala.abrir_balao = fala.abrir_balao, lambda: None
        self._ditando, fala.ditando = fala.ditando, lambda: self.dita
        self.dita = False
        self.t, self.v = TocadorFalso(), VigiaFalso()
        self.c = self.nova_caixa()

    def tearDown(self):
        fala.abrir_balao, fala.ditando = self._abrir, self._ditando

    def nova_caixa(self):
        return mensagens.Caixa(self.t, self.v, relogio=lambda: self.agora)

    def manda(self, texto, **k):
        fala.falar({"tipo": "fim", "texto": texto, "projeto": "p", "conversa": "c-" + texto, "criado": self.agora, **k})
        time.sleep(0.001)

    def anda(self, segundos=0.1):
        self.agora += segundos
        self.c.passo()

    def lidas(self): return [t for t, _ in self.t.tocadas]


class Fila(Base):
    def test_verde_le_uma_de_cada_vez_na_ordem(self):
        self.manda("um"); self.manda("dois"); self.anda()
        self.assertEqual(self.lidas(), ["um"])
        self.anda(); self.assertEqual(self.lidas(), ["um"])
        self.t.terminou(); self.anda()
        self.assertEqual(self.lidas(), ["um", "dois"])

    def test_encerrar_nao_apaga_as_outras(self):
        self.manda("um"); self.manda("dois"); self.anda()
        self.c.executar("encerrar"); self.anda()
        self.assertIsNone(self.c.atual)
        self.assertEqual([m.texto for m in self.c.novas], ["dois"])
        self.assertEqual(self.lidas(), ["um"])  # e não sai falando sozinha
        self.c.executar("ouvir"); self.assertEqual(self.lidas(), ["um", "dois"])

    def test_mensagem_nova_nao_tira_a_pausa(self):
        self.manda("um"); self.anda(); self.c.executar("pausar")
        self.manda("dois"); self.anda()
        self.assertTrue(self.t.pausado); self.assertEqual(self.lidas(), ["um"])

    def test_aviso_passa_na_frente_e_some_quando_a_conversa_anda(self):
        self.manda("um"); self.anda()
        self.manda("dois", sessao="s"); self.manda("permissão", tipo="aviso", sessao="t"); self.anda()
        self.t.terminou(); self.anda()
        self.assertEqual(self.lidas(), ["um", "permissão"])
        self.t.terminou(); self.anda(); self.t.terminou(); self.anda()
        self.manda("de novo", tipo="aviso", sessao="x")
        fala.definir_sinal("amarelo"); self.anda(2)
        self.manda("acabou", sessao="x"); self.anda()
        self.assertEqual([m.texto for m in self.c.novas], ["acabou"])

    def test_aviso_repetido_entra_uma_vez(self):
        fala.definir_sinal("amarelo")
        self.manda("um", app="codex", sessao="s", turno="t1"); self.manda("um", app="codex", sessao="s", turno="t1")
        self.anda(2); self.assertEqual(len(self.c.msgs), 1)

    def test_arquivo_preso_nao_repete(self):
        self.manda("um")
        antigo, fala.apagar = fala.apagar, lambda c: False
        try:
            self.anda(); self.anda(); self.anda()
        finally:
            fala.apagar = antigo
        self.assertEqual(len(self.c.msgs), 1); self.assertEqual(self.lidas(), ["um"])

    def test_falha_no_som_volta_a_esperar(self):
        self.manda("um"); self.anda(); self.t.falhou(); self.anda()
        self.assertIsNone(self.c.atual); self.assertEqual(len(self.c.novas), 1)
        self.anda(); self.assertEqual(self.lidas(), ["um"])

    def test_programa_caiu_no_meio_mensagem_volta(self):
        self.manda("um"); self.anda()
        c2 = self.nova_caixa(); self.c = c2; self.anda()
        self.assertEqual([m.texto for m in c2.novas], ["um"]); self.assertEqual(self.lidas(), ["um"])


class Semaforo(Base):
    def test_amarelo_espera_o_play(self):
        fala.definir_sinal("amarelo"); self.anda(2)
        self.manda("um"); self.anda()
        self.assertTrue(self.c.mostrar); self.assertEqual(self.lidas(), [])
        self.c.play(self.c.msgs[0].id); self.assertEqual(self.lidas(), ["um"])

    def test_vermelho_nao_fala_nem_mostra_mas_guarda(self):
        fala.definir_sinal("vermelho"); self.anda(2); self.c.mostrar = False
        self.manda("um"); self.anda()
        self.assertFalse(self.c.mostrar); self.assertEqual(self.lidas(), []); self.assertEqual(len(self.c.novas), 1)

    def test_vermelho_no_meio_cala(self):
        self.manda("um"); self.anda(); fala.definir_sinal("vermelho"); self.anda(2)
        self.assertIsNone(self.c.atual)

    def test_voltar_ao_verde_nao_despeja_a_fila(self):
        fala.definir_sinal("amarelo"); self.anda(2); self.manda("um"); self.anda()
        fala.definir_sinal("verde"); self.anda(2)
        self.assertEqual(self.lidas(), [])

    def test_microfone_e_som_seguram_e_depois_nao_disparam(self):
        for campo in ("microfone", "som"):
            with self.subTest(campo):
                self.setUp(); setattr(self.v, campo, True)
                self.manda("um"); self.anda()
                self.assertEqual(self.c.sinal_agora, "amarelo"); self.assertEqual(self.lidas(), [])
                setattr(self.v, campo, False); self.anda(9)
                self.assertEqual(self.lidas(), []); self.assertEqual(self.c.sinal_agora, "verde")
                self.manda("dois"); self.anda(); self.assertEqual(self.lidas(), ["dois"])

    def test_ligou_o_microfone_no_meio_pausa_uma_vez(self):
        self.manda("um"); self.anda(); self.v.microfone = True; self.anda()
        self.assertTrue(self.t.pausado)
        self.c.play(self.c.atual.id); self.anda(); self.assertFalse(self.t.pausado)

    def test_monitor_desligado_nao_segura(self):
        fala.salvar_config(esperar_microfone=False, esperar_som=False); self.anda(2)
        self.v.microfone = self.v.som = True
        self.manda("um"); self.anda(); self.assertEqual(self.lidas(), ["um"])

    def test_depois_do_nosso_ditado_a_fila_anda(self):
        self.dita = self.v.microfone = True; self.anda()
        self.manda("um"); self.anda(); self.assertEqual(self.lidas(), [])
        self.dita = False; self.anda(); self.assertEqual(self.lidas(), [])  # microfone ainda fechando
        self.v.microfone = False; self.anda(); self.assertEqual(self.lidas(), ["um"])

    def test_vigia_ainda_nao_sabe(self):
        self.v.pronto = False; self.manda("um"); self.anda(); self.assertEqual(self.lidas(), [])
        self.v.pronto = True; self.anda(); self.assertEqual(self.lidas(), ["um"])


class Revisao(Base):
    """Situações achadas na revisão."""

    def test_pausado_pelo_ditado_continua_sozinho(self):
        self.manda("um"); self.anda(); self.dita = self.v.microfone = True; self.anda(); self.assertTrue(self.t.pausado)
        self.dita = False; self.anda(); self.assertTrue(self.t.pausado)
        self.v.microfone = False; self.anda(); self.assertFalse(self.t.pausado); self.assertEqual(self.lidas(), ["um"])

    def test_pausado_pelo_microfone_antes_do_marcador_do_ditado(self):
        self.manda("um"); self.anda(); self.v.microfone = True; self.anda(); self.dita = True; self.anda()
        self.dita = self.v.microfone = False; self.anda(); self.assertFalse(self.t.pausado)

    def test_pausado_por_chamada_espera_mas_nao_segura_as_novas(self):
        self.manda("um"); self.anda(); self.t.pos = 3.0; self.v.microfone = True; self.anda()
        self.v.microfone = False; self.anda(60); self.assertTrue(self.t.pausado)       # o play do fone ainda continua
        self.manda("dois"); self.anda(); self.assertEqual(self.lidas(), ["um", "dois"])
        um = self.c.achar(self.c.msgs[0].id); self.assertEqual((um.estado, um.pos), ("nova", 3.0))

    def test_fila_de_antes_da_chamada_nao_fala_sozinha_depois(self):
        self.manda("um"); self.manda("dois"); self.anda(); self.v.microfone = True; self.anda(); self.anda(600)
        self.v.microfone = False; self.anda(); self.anda(60); self.assertEqual(self.lidas(), ["um"])

    def test_fila_continua_depois_do_ditado(self):
        self.manda("um"); self.manda("dois"); self.anda(); self.dita = self.v.microfone = True; self.anda(); self.anda(30)
        self.dita = False; self.anda(); self.v.microfone = False; self.anda(); self.t.terminou(); self.anda()
        self.assertEqual(self.lidas(), ["um", "dois"])

    def test_recuperadas_aparecem(self):
        fala.definir_sinal("amarelo"); self.anda(2); self.manda("um"); self.anda()
        nova = self.nova_caixa(); nova.passo(); self.assertTrue(nova.mostrar); self.assertEqual(self.lidas(), [])
        self.agora += 30 * 3600; velha = self.nova_caixa(); self.assertFalse(velha.mostrar); self.assertEqual(velha.msgs, [])

    def test_pausa_da_pessoa_nao_e_desfeita_pelo_ditado(self):
        self.manda("um"); self.anda(); self.c.executar("pausar"); self.dita = True; self.anda()
        self.dita = False; self.anda(9); self.assertTrue(self.t.pausado)

    def test_pausar_antes_de_comecar(self):
        self.manda("um"); time.sleep(0.001); fala.comando("pausar", id=None); self.anda(); self.assertEqual(self.lidas(), [])

    def test_calar_e_depois_dizer(self):
        self.manda("um"); self.anda(); fala.comando("encerrar"); time.sleep(0.001); fala.anunciar("Velocidade."); self.anda()
        self.assertEqual(self.lidas(), ["um", "Velocidade."])

    def test_calar_aviso_nao_mexe_nas_respostas(self):
        self.dita = True; self.anda(); self.manda("um"); fala.anunciar("Para conferir: oi"); self.anda()
        self.assertEqual(self.lidas(), ["Para conferir: oi"])
        self.c.executar("calar_aviso"); self.dita = False; self.anda(); self.assertEqual(self.lidas()[-1], "um")
        self.assertEqual(len(self.t.esquecidas), 1)  # o áudio do que foi ditado não fica guardado

    def test_prazo_da_conversa_conta_do_fim(self):
        guardadas = []; antigo, fala.guardar_conversa = fala.guardar_conversa, lambda m: guardadas.append(m["texto"])
        try:
            self.manda("um"); self.anda(); self.t.terminou(); self.anda()
        finally:
            fala.guardar_conversa = antigo
        self.assertEqual(guardadas, ["um", "um"])

    def test_sair_do_vermelho_mostra_o_que_ficou(self):
        fala.definir_sinal("vermelho"); self.anda(2); self.manda("um"); self.anda(); self.assertFalse(self.c.mostrar)
        fala.definir_sinal("amarelo"); self.anda(2); self.assertTrue(self.c.mostrar)


class Linhas(Base):
    def test_play_em_outra_guarda_onde_parou(self):
        self.manda("um"); self.manda("dois"); self.anda(); self.t.pos = 4.0
        a, b = self.c.msgs
        self.c.play(b.id); self.assertEqual(self.c.atual, b)
        self.c.play(a.id); self.assertEqual(self.t.tocadas[-1], ("um", 4.0))

    def test_linha_do_tempo(self):
        self.manda("um"); self.anda(); m = self.c.msgs[0]
        self.c.ir_para(m.id, 7.0); self.assertEqual(self.t.pos, 7.0)
        self.t.terminou(); self.anda()
        self.c.ir_para(m.id, 3.0); self.assertEqual(self.t.tocadas[-1], ("um", 3.0))

    def test_ouvida_sai_sozinha_e_nova_fica(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda()
        fala.definir_sinal("amarelo"); self.anda(2); self.manda("dois"); self.anda()
        self.anda(5 * 60 + 1)
        self.assertEqual([m.texto for m in self.c.msgs], ["dois"])
        self.assertEqual(len(fala.arquivos("item")), 1)

    def test_limpar_tira_as_ouvidas_primeiro(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda()
        fala.definir_sinal("amarelo"); self.anda(2); self.manda("dois"); self.anda()
        self.c.limpar(); self.assertEqual([m.texto for m in self.c.msgs], ["dois"])
        self.c.limpar(); self.assertEqual(self.c.msgs, [])

    def test_play_responde_a_conversa_ouvida(self):
        self.manda("um"); self.manda("dois"); self.anda()
        self.assertEqual(fala.ultima_conversa(5), "c-um")

    def test_conversa_do_codex_nao_vira_destino_do_ditado(self):
        self.manda("um", app="codex"); self.anda(); self.assertIsNone(fala.ultima_conversa(5))

    def test_repetir(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda(); self.c.dispensar(self.c.msgs[0].id)
        self.c.executar("repetir"); self.assertEqual(self.lidas(), ["um", "um"])


class Config(Base):
    def test_modo_antigo_vira_sinal(self):
        for modo, chave, valor in (("desligada", "sinal", "vermelho"), ("curta", "conteudo", "curta")):
            with open(fala._arq("modo.txt"), "w", encoding="utf-8") as f: f.write(modo)
            self.assertEqual(fala.config()[chave], valor)

    def test_config_nunca_pela_metade(self):
        fala.salvar_config(voz="x"); self.assertEqual(fala.ler_json(fala._arq("config.json"))["voz"], "x")
        self.assertFalse([a for a in os.listdir(fala.PASTA) if a.endswith(".tmp")])


if __name__ == "__main__":
    unittest.main()
