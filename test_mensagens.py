"""A caixa de mensagens do painel, em silêncio: tocador e vigia de mentira, pasta temporária."""

import os
import tempfile
import time
import unittest

os.environ["HBC_PASTA"] = os.environ.get("HBC_PASTA") or tempfile.mkdtemp(prefix="hbc-teste-")

import fala  # noqa: E402
import historico  # noqa: E402
import mensagens  # noqa: E402


class TocadorFalso:
    def __init__(self):
        self.pos = self.total = 0.0
        self.pausado = self.preparando = False
        self.tocadas, self._ev, self.ficha, self.esquecidas = [], [], 0, []
        self.preparadas, self.trocas, self.velocidades = [], [], []

    def estimar(self, m): return 10.0
    def tocar(self, ficha, m, pos):
        self.ficha, self.pos, self.total, self.pausado = ficha, pos, 10.0, False
        self.tocadas.append((m.texto, pos))
    def pausar(self): self.pausado = True
    def continuar(self): self.pausado = False
    def parar(self): self.pausado = False
    def ir_para(self, s): self.pos = s
    def saltar(self, s): self.pos = max(0.0, min(self.pos + s, self.total))
    def esquecer(self, id_): self.esquecidas.append(id_)
    def preparar(self, m): self.preparadas.append(m.texto)
    def mudar_voz(self, m): self.trocas.append(m.texto)
    def mudar_velocidade(self, v): self.velocidades.append(v)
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

    def test_voltar_e_avancar_so_na_que_esta_sendo_lida(self):
        self.manda("um"); self.manda("dois"); self.anda(); a, b = self.c.msgs
        self.t.pos = 6.0
        self.c.saltar(a.id, -4); self.assertEqual(self.t.pos, 2.0)
        self.c.saltar(b.id, 4); self.assertEqual((self.t.pos, self.c.atual), (2.0, a))   # clique numa que não está tocando
        self.c.play(a.id); self.c.saltar(a.id, 3); self.assertEqual((self.t.pos, self.t.pausado), (5.0, True))
        self.t.terminou(); self.anda(); n = len(self.t.tocadas)
        self.c.saltar(a.id, -10); self.assertEqual(len(self.t.tocadas), n)               # acabou na hora do clique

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

    def test_a_ja_ouvida_sai_logo_mas_nao_debaixo_do_mouse(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda(3); self.assertEqual(len(self.c.msgs), 1)
        self.c.segurar = lambda m: True; self.anda(10); self.assertEqual(len(self.c.msgs), 1)
        self.c.segurar = lambda m: False; self.anda(0.1); self.assertEqual(self.c.msgs, [])

    def test_prazo_antigo_em_minutos_continua_valendo(self):
        import json
        for antes, depois in ((5, 5), (30, 1800), (0, 0), (-1, -1)):
            with open(fala._arq("config.json"), "w", encoding="utf-8") as f: json.dump({"limpar_ouvidas_min": antes}, f)
            c = fala.salvar_config(); self.assertEqual(c["limpar_ouvidas_seg"], depois); self.assertNotIn("limpar_ouvidas_min", fala.config())

    def test_repetir_e_a_ultima_mesmo_que_ja_tenha_saido_do_painel(self):
        self.manda("um"); self.anda(); self.t.pos = 4.0; self.c.executar("encerrar"); self.anda(1)
        self.manda("dois"); self.anda(1); self.t.terminou(); self.anda(); self.anda(20); self.assertEqual([m.texto for m in self.c.msgs], ["um"])
        self.c.executar("repetir"); self.assertEqual(self.lidas()[-1], "dois")

    def test_controle_de_velocidade(self):
        import visual
        self.assertEqual([visual.nova_velocidade(*x) for x in ((1.3, 0.1), (3.0, 0.1), (0.7, -0.1), (1.0, -0.1))], [1.4, 3.0, 0.7, 0.9])

    def test_ouvida_que_parou_no_meio_ao_ouvir_de_novo_fica_marcada(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda(); m = self.c.msgs[0]; self.c.play(m.id); self.t.pos = 6.0
        self.c.executar("encerrar"); self.anda(60); self.assertEqual([(x.estado, x.pos) for x in self.c.msgs], [("ouvida", 6.0)])

    def test_repetir_acha_o_aviso_que_ja_saiu_e_nao_guarda_em_arquivo(self):
        fala.ligar_programa("Zap", True); self.c.executar("sinal"); self.manda("resposta"); self.anda(); self.t.terminou(); self.anda(9)
        self.manda("recado", app="Zap", tipo="notificacao"); self.anda(); self.t.terminou(); self.anda(); self.anda(9); self.assertEqual(self.c.msgs, [])
        self.assertEqual(fala.ler_json(fala._arq("ultima.json"))["texto"], "resposta")
        self.c.executar("repetir"); self.assertEqual(self.lidas()[-1], self.lidas()[-2]); self.t.terminou(); self.anda(); self.anda(9)
        fala.ligar_programa("Zap", False); self.c.executar("sinal"); self.c.executar("repetir"); self.assertEqual(self.lidas()[-1], "resposta")

    def test_repetir(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda(); self.c.dispensar(self.c.msgs[0].id)
        self.c.executar("repetir"); self.assertEqual(self.lidas(), ["um", "um"])


class Sequencia(Base):
    """No verde, ao terminar uma mensagem começa a próxima — também quando a pessoa deu o play."""

    def esperando(self, *textos):
        fala.definir_sinal("amarelo"); self.anda(2)
        for t in textos: self.manda(t)
        self.anda(); fala.definir_sinal("verde"); self.anda(2); self.assertEqual(self.lidas(), [])

    def acaba(self): self.t.terminou(); self.anda()

    def test_play_em_uma_segue_para_as_outras(self):
        self.esperando("um", "dois", "tres")
        self.c.play(self.c.msgs[1].id); self.anda(); self.acaba(); self.acaba(); self.acaba(); self.acaba()
        self.assertEqual(self.lidas(), ["dois", "tres", "um"])  # primeiro as de baixo, depois as que ficaram para trás

    def test_desligada_le_uma_por_vez(self):
        fala.salvar_config(sequencia=False); self.esperando("um", "dois")
        self.c.play(self.c.msgs[0].id); self.anda(); self.acaba(); self.anda(9); self.assertEqual(self.lidas(), ["um"])
        self.manda("tres"); self.anda(); self.assertEqual(self.lidas(), ["um", "tres"])  # a que chega sem nada tocando fala
        self.manda("quatro"); self.anda(); self.acaba(); self.anda(9); self.assertEqual(self.lidas(), ["um", "tres"])

    def test_amarelo_continua_um_play_por_mensagem_e_tocar_todas_le_tudo(self):
        fala.definir_sinal("amarelo"); self.anda(2)
        for t in ("um", "dois", "tres"): self.manda(t)
        self.anda(); self.c.play(self.c.msgs[0].id); self.anda(); self.acaba(); self.anda(9); self.assertEqual(self.lidas(), ["um"])
        self.c.executar("todas"); self.anda(); self.acaba(); self.acaba(); self.assertEqual(self.lidas(), ["um", "dois", "tres"])
        self.manda("quatro"); self.anda(); self.anda(9); self.assertEqual(self.lidas()[-1], "tres")

    def test_encerrar_para_a_sequencia(self):
        self.esperando("um", "dois"); self.c.play(self.c.msgs[0].id); self.anda()
        self.c.executar("encerrar"); self.anda(); self.anda(9); self.assertEqual(self.lidas(), ["um"])

    def test_chamada_no_meio_para_a_sequencia(self):
        self.esperando("um", "dois"); self.c.play(self.c.msgs[0].id); self.anda(); self.v.microfone = True; self.anda()
        self.v.microfone = False; self.anda(60); self.anda(); self.assertEqual(self.lidas(), ["um"])
        self.c.play(self.c.atual.id); self.anda(); self.acaba(); self.assertEqual(self.lidas(), ["um", "dois"])  # o play retoma

    def test_bipe_curto_nao_segura_e_musica_segura(self):
        self.v.som = True; self.anda(); self.manda("um"); self.anda(3); self.assertEqual(self.lidas(), [])
        self.v.som = False; self.anda(); self.assertEqual(self.lidas(), ["um"]); self.acaba()
        self.v.som = True; self.anda(); self.manda("dois"); self.anda(5); self.anda(5); self.v.som = False; self.anda(); self.anda(9)
        self.assertEqual(self.lidas(), ["um"])

    def test_prepara_a_proxima_antes_do_fim(self):
        self.manda("um"); self.manda("dois"); self.anda(); self.anda(); self.assertEqual(self.t.preparadas, ["dois"])

    def test_pausa_escolhida_entre_as_mensagens(self):
        fala.salvar_config(pausa_entre_seg=3); self.manda("um"); self.manda("dois"); self.anda(2); self.acaba()
        self.assertEqual(self.lidas(), ["um"]); self.anda(3); self.assertEqual(self.lidas(), ["um", "dois"])


class ParouNoMeio(Base):
    def test_parar_no_meio_nao_conta_como_ouvida_e_marca_o_ponto(self):
        self.manda("um"); self.anda(); self.t.pos = 4.0; self.c.executar("encerrar"); m = self.c.msgs[0]
        self.assertEqual((m.estado, m.pos), ("parada", 4.0))
        self.anda(3 * 3600); self.anda(48 * 3600); self.assertEqual(self.c.msgs, [m])     # fica até a pessoa dispensar
        self.assertEqual((self.c.novas, self.c.paradas), ([], [m]))                        # e não volta a falar sozinha
        c2 = self.nova_caixa(); self.assertEqual((c2.msgs[0].estado, c2.msgs[0].pos), ("parada", 4.0))
        self.c.play(m.id); self.assertEqual(self.t.tocadas[-1], ("um", 4.0))
        self.t.terminou(); self.anda(); self.assertEqual((m.estado, m.pos), ("ouvida", 0.0))

    def test_parar_no_ultimo_segundo_e_ter_ouvido(self):
        self.manda("um"); self.anda(); self.t.pos = 9.5; self.c.executar("encerrar"); self.assertEqual(self.c.msgs[0].estado, "ouvida")

    def test_ouvir_de_novo_e_parar_continua_ouvida(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda(); m = self.c.msgs[0]
        self.c.play(m.id); self.t.pos = 2.0; self.c.executar("encerrar"); self.assertEqual((m.estado, m.pos), ("ouvida", 2.0))

    def test_prazo_escolhido_para_as_paradas(self):
        fala.salvar_config(limpar_paradas_min=30); self.manda("um"); self.anda(2); self.t.pos = 4.0; self.c.executar("encerrar")
        self.anda(29 * 60); self.assertEqual(len(self.c.msgs), 1); self.anda(2 * 60); self.assertEqual(self.c.msgs, [])


class VozNoMeio(Base):
    def test_troca_a_voz_so_quando_a_pessoa_para_de_mexer(self):
        self.manda("um"); self.anda()
        fala.salvar_config(voz="windows:a"); self.c.executar("sinal"); self.anda(0.3); self.assertEqual(self.t.trocas, [])
        fala.salvar_config(voz="windows:b"); self.c.executar("sinal"); self.anda(0.3); self.assertEqual(self.t.trocas, [])
        self.anda(0.4); self.assertEqual(self.t.trocas, ["um"]); self.anda(5); self.assertEqual(self.t.trocas, ["um"])

    def test_velocidade_vale_na_hora_e_as_outras_acompanham(self):
        self.manda("um"); self.manda("dois"); self.anda(); a, b = self.c.msgs
        b.pos, b.total = 4.0, 10.0
        fala.salvar_config(velocidade=2.0); self.c.executar("sinal")
        self.assertEqual((self.t.velocidades, self.t.trocas), ([2.0], [])); self.assertEqual((b.pos, b.total), (2.0, 5.0))
        self.anda(1); self.assertEqual(self.t.trocas, [])


class Trecho(Base):
    def test_le_so_o_trecho_e_some(self):
        fala.definir_sinal("amarelo"); self.anda(2); self.manda("resposta inteira"); self.anda(); m = self.c.msgs[0]
        self.c.ler_trecho(m, "só isto"); self.assertEqual(self.lidas(), ["só isto"]); self.assertEqual(self.c.atual.titulo, m.titulo)
        self.t.terminou(); self.anda(); self.assertEqual(self.c.msgs, [m]); self.assertEqual(m.estado, "nova")
        self.assertEqual(fala.arquivos("item"), [fala._arq(f"item-{m.id}.json")])
        self.assertNotEqual((fala.ler_json(fala._arq("ultima.json")) or {}).get("texto"), "só isto")

    def test_parar_o_trecho_tambem_some(self):
        self.manda("um"); self.anda(); self.t.terminou(); self.anda()
        self.c.ler_trecho(self.c.msgs[0], "a"); self.c.ler_trecho(self.c.msgs[0], "b"); self.c.executar("encerrar")
        self.assertEqual([m.texto for m in self.c.msgs], ["um"])


class Guardadas(Base):
    """O histórico da tela Mensagens."""

    def setUp(self):
        super().setUp()
        self.h = historico.Historico(os.path.join(tempfile.mkdtemp(prefix="hbc-hist-"), "h.db"))
        self.c.historico = self.h

    def tearDown(self): self.h.fechar(); super().tearDown()

    def test_ouvida_e_dispensada_continuam_no_historico(self):
        self.manda("um", original="**Um**"); self.anda(); self.t.terminou(); self.anda(); self.c.dispensar(self.c.msgs[0].id)
        d, = self.h.listar(); self.assertEqual((d["estado"], d["original"]), ("ouvida", "**Um**")); self.assertEqual(self.c.msgs, [])
        m = self.c.reabrir(d); self.anda(3); self.assertEqual(self.c.msgs, [m]); self.c.play(m.id); self.assertEqual(self.lidas(), ["um", "um"])
        self.c.apagar(m.id); self.assertEqual((self.h.listar(), self.c.msgs), ([], []))

    def test_busca_sem_acento_e_filtros(self):
        fala.definir_sinal("amarelo"); self.anda(2)
        self.manda("Ação concluída", app="codex"); self.manda("outra coisa"); self.anda()
        self.assertEqual([d["texto"] for d in self.h.listar("acao")], ["Ação concluída"])
        self.assertEqual([d["texto"] for d in self.h.listar("codex concluida")], ["Ação concluída"])
        self.assertEqual(self.h.listar("100%_"), []); self.assertEqual(len(self.h.listar(app="claude", estado="nova")), 1)

    def test_prazo_e_nao_guardar(self):
        self.manda("um"); self.anda(); self.agora += 6 * 86400; self.anda(); self.assertEqual(self.h.total(), 1)
        self.agora += 2 * 86400; self.anda(); self.assertEqual(self.h.total(), 0)
        fala.salvar_config(historico_dias=0); self.anda(2); self.manda("dois"); self.anda(); self.assertEqual(self.h.total(), 0)

    def test_avisos_de_outros_programas_so_se_a_pessoa_pedir(self):
        fala.ligar_programa("X", True); self.anda(2)
        self.manda("particular", tipo="notificacao", app="X"); self.anda(); self.assertEqual(self.h.total(), 0)
        fala.salvar_config(historico_avisos=True); self.anda(2)
        self.manda("pode", tipo="notificacao", app="X"); self.anda(); self.assertEqual(self.h.total(), 1)

    def test_arquivo_estragado_nao_derruba(self):
        p = os.path.join(tempfile.mkdtemp(prefix="hbc-hist-"), "h.db")
        with open(p, "wb") as f: f.write(b"isto nao e um banco" * 100)
        h = historico.Historico(p); self.assertEqual(h.total(), 0); h.fechar()


class Config(Base):
    def test_modo_antigo_vira_sinal(self):
        for modo, chave, valor in (("desligada", "sinal", "vermelho"), ("curta", "conteudo", "curta")):
            with open(fala._arq("modo.txt"), "w", encoding="utf-8") as f: f.write(modo)
            self.assertEqual(fala.config()[chave], valor)

    def test_config_nunca_pela_metade(self):
        fala.salvar_config(voz="x"); self.assertEqual(fala.ler_json(fala._arq("config.json"))["voz"], "x")
        self.assertFalse([a for a in os.listdir(fala.PASTA) if a.endswith(".tmp")])


class RevisaoDoPainel(Base):
    """Falhas achadas na revisão de 28/12/2026."""

    def esperando(self, *textos, sinal="amarelo", **cfg):
        fala.salvar_config(sinal=sinal, **cfg)
        self.c._reler_config(agora=True)
        for t in textos:
            self.manda(t); self.anda()

    def muda(self, **cfg):
        fala.salvar_config(**cfg)
        self.c.executar("sinal")

    def test_no_amarelo_ouvir_todas_nao_volta_sozinho_depois_da_chamada(self):
        self.esperando("um", "dois", "tres")
        self.c.executar("todas"); self.anda()
        self.v.microfone = True; self.anda()
        self.assertTrue(self.t.pausado)
        self.v.microfone = False
        for _ in range(5): self.anda()
        self.assertEqual(self.lidas(), ["um"])

    def test_chamada_na_pausa_entre_duas_segura_a_proxima(self):
        self.esperando("um", "dois", pausa_entre_seg=3)
        self.c.executar("todas"); self.anda()
        self.t.terminou(); self.anda()
        self.v.microfone = True
        for _ in range(8): self.anda()
        self.v.microfone = False
        for _ in range(8): self.anda()
        self.assertEqual(self.lidas(), ["um"])

    def test_no_amarelo_a_sequencia_espera_o_nosso_ditado(self):
        self.esperando("um", "dois")
        self.c.executar("todas"); self.anda()
        self.dita = True; self.anda()
        self.t.pausado = False; self.t.terminou(); self.anda(); self.anda()
        self.assertEqual(self.lidas(), ["um"])
        self.dita = False
        for _ in range(3): self.anda()
        self.assertEqual(self.lidas(), ["um", "dois"])

    def test_ouvir_todas_numa_chamada_para_na_chamada_seguinte(self):
        self.esperando("um", "dois", sinal="amarelo")
        self.v.microfone = True; self.anda()
        self.muda(sinal="verde"); self.anda()
        self.c.executar("todas"); self.anda()
        self.assertEqual(self.lidas(), ["um"])
        self.v.microfone = False; self.anda()
        self.v.microfone = True; self.anda()
        self.v.microfone = False
        for _ in range(5): self.anda()
        self.assertEqual(self.lidas(), ["um"])

    def test_desligar_a_sequencia_no_meio_para_depois_desta(self):
        self.esperando("um", "dois")
        self.muda(sinal="verde"); self.c.executar("ouvir"); self.anda()
        self.muda(sequencia=False)
        self.t.terminou(); self.anda(); self.anda()
        self.assertEqual(self.lidas(), ["um"])

    def test_ligar_a_sequencia_no_meio_emenda_as_que_esperam(self):
        self.esperando("um", "dois", sequencia=False)
        self.muda(sinal="verde"); self.c.executar("ouvir"); self.anda()
        self.muda(sequencia=True)
        self.t.terminou(); self.anda(); self.anda()
        self.assertEqual(self.lidas(), ["um", "dois"])

    def test_sem_sequencia_so_uma_fala_sozinha(self):
        self.esperando(sinal="verde", sequencia=False)
        self.manda("um"); self.manda("dois"); self.anda()
        self.c.dispensar(self.c.atual.id); self.anda(); self.anda()
        self.assertEqual(self.lidas(), ["um"])

    def test_interrompida_antes_do_som_continua_esperando(self):
        self.esperando("um", "dois")
        self.c.ouvir(self.c.msgs[0].id)
        self.t.pos = 0.2
        self.c.ouvir(self.c.msgs[1].id)
        self.assertEqual(self.c.msgs[0].estado, mensagens.NOVA)

    def test_apagada_nao_volta_com_repetir(self):
        self.esperando("um")
        self.c.executar("ouvir"); self.anda(); self.t.terminou(); self.anda()
        self.c.apagar(self.c.msgs[0].id)
        self.c.executar("repetir"); self.anda()
        self.assertEqual((self.lidas(), self.c.msgs), (["um"], []))

    def test_parada_nao_segura_o_processo_aberto(self):
        self.esperando("um")
        self.c.executar("ouvir"); self.anda(); self.t.pos = 5.0; self.c.encerrar()
        self.assertEqual(self.c.msgs[0].estado, mensagens.PARADA)
        self.assertTrue(self.c.nada_a_fazer)
        self.assertEqual(self.nova_caixa().msgs[0].estado, mensagens.PARADA)

    def test_deixar_de_guardar_avisos_apaga_os_guardados(self):
        h = historico.Historico(os.path.join(tempfile.mkdtemp(prefix="hbc-teste-"), "h.db"))
        self.addCleanup(h.fechar)
        self.c.historico = h
        fala.ligar_programa("X", True)
        self.muda(historico_avisos=True, sinal="amarelo")
        self.manda("resposta"); self.manda("particular", tipo="notificacao", app="X"); self.anda()
        self.assertEqual(h.total(), 2)
        self.muda(historico_avisos=False); self.anda()
        self.assertEqual(h.total(), 2)   # dá tempo de voltar atrás
        self.agora += 11; self.anda()
        self.assertEqual([d["texto"] for d in h.listar()], ["resposta"])

    def test_desfazer_nao_guarda_aviso_particular(self):
        h = historico.Historico(os.path.join(tempfile.mkdtemp(prefix="hbc-teste-"), "h.db"))
        self.addCleanup(h.fechar)
        self.c.historico = h
        self.c.desfazer_apagar({"id": "1", "texto": "particular", "tipo": "notificacao", "app": "X"}, False)
        self.assertEqual(h.total(), 0)

    def test_aviso_particular_nunca_usa_voz_da_internet(self):
        cfg = {**fala.CONFIG_PADRAO, "voz": "edge:a", "voz_outros": "edge:b", "voz_avisos": "edge:c"}
        m = lambda app, tipo="fim": mensagens.Mensagem("1", "t", app=app, tipo=tipo)  # noqa: E731
        self.assertEqual([mensagens.voz_de(m(a), cfg) for a in ("claude", "codex", "X")], ["edge:a", "edge:b", "windows:Maria"])
        self.assertEqual(mensagens.voz_de(m("codex"), {**cfg, "voz_outros": "igual"}), "edge:a")


if __name__ == "__main__":
    unittest.main()
