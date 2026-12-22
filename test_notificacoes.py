"""Notificações do Windows: banco de mentira, textos inventados, nada é lido em voz alta."""
import json
import os
import sqlite3
import tempfile
import time
import unittest
from xml.sax.saxutils import escape

os.environ["HBC_PASTA"] = os.environ.get("HBC_PASTA") or tempfile.mkdtemp(prefix="hbc-teste-")

import fala  # noqa: E402
import notificacoes as N  # noqa: E402
import respostas as R  # noqa: E402
from test_mensagens import Base as BaseCaixa  # noqa: E402

CODEX, ANTI, CLAUDE = "OpenAI.Codex_abc!App", "electron.app.Antigravity", "Claude_abc!Claude"


def aviso(*textos, site="", resposta=True):
    t = "".join(f"<text>{escape(x)}</text>" for x in textos) + (f'<text placement="attribution">{site}</text>' if site else "")
    campo = '<actions><input id="r" type="text"/></actions>' if resposta else ""
    return f'<toast><visual><binding template="ToastGeneric">{t}</binding></visual><audio silent="true"/>{campo}</toast>'.encode()


class Com_banco(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hbc-not-")
        self._antes = N.BANCO, R.PASTA_CODEX, R.PASTA_ANTIGRAVITY, N._nome_no_windows
        N.BANCO, R.PASTA_CODEX, R.PASTA_ANTIGRAVITY = os.path.join(self.d, "w.db"), self.d, self.d
        N._nome_no_windows = lambda i: ""
        for a in ("config.json", "programas.json"):
            fala.apagar(fala._arq(a)) if os.path.exists(fala._arq(a)) else None
        self.w = sqlite3.connect(N.BANCO, isolation_level=None)
        self.w.execute("pragma journal_mode=wal")
        self.w.execute('create table Notification("Order" integer not null primary key, Id integer unique, HandlerId, '
                       "Type, Payload, ArrivalTime)")  # como no Windows: o número volta a ser usado
        self.w.execute("create table NotificationHandler(RecordId integer primary key, PrimaryId unique)")
        self.n, self.lidas = 10, []
        c = sqlite3.connect(os.path.join(self.d, "state_5.sqlite"))
        c.execute("create table threads(id,name,title,cwd,archived,updated_at,thread_source)")
        c.execute("insert into threads values('id-1','Minha conversa','x','C:\\p\\meu-site',0,1,'user')"); c.commit(); c.close()
        self.leitor = N.Leitor(self.lidas.append, esperar=lambda s: None)

    def tearDown(self):
        self.leitor._fechar(); self.w.close()
        N.BANCO, R.PASTA_CODEX, R.PASTA_ANTIGRAVITY, N._nome_no_windows = self._antes

    def chega(self, id_, xml, ha=0):
        self.n += 1
        self.w.execute("insert or ignore into NotificationHandler(PrimaryId) values(?)", (id_,))
        h = self.w.execute("select RecordId from NotificationHandler where PrimaryId=?", (id_,)).fetchone()[0]
        self.w.execute("insert into Notification(Id,HandlerId,Type,Payload,ArrivalTime) values(?,?,'toast',?,?)", (self.n, h, xml, int((time.time() - ha + 11644473600) * 1e7)))

    def conversa_do_antigravity(self, titulo, resposta):
        c = sqlite3.connect(os.path.join(self.d, "conversation_summaries.db"))
        c.execute("create table if not exists conversation_summaries(conversation_id,title,nesting_depth)")
        c.execute("insert into conversation_summaries values('aaaaaaaa-0001',?,0)", (titulo,)); c.commit(); c.close()
        p = os.path.join(self.d, "brain", "aaaaaaaa-0001", ".system_generated", "logs"); os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, "transcript.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "USER_INPUT"}) + "\n" + json.dumps({"type": "PLANNER_RESPONSE", "content": resposta}) + "\n")


class Leitura(Com_banco):
    def test_nao_le_o_que_ja_estava_la_e_le_o_que_chega(self):
        self.chega(CODEX, aviso("Minha conversa", "Antiga.")); self.leitor.olhar(); self.assertEqual(self.lidas, [])
        self.chega(CODEX, aviso("Minha conversa", "Ficou **pronto**.")); self.leitor.olhar(); self.leitor.olhar()
        self.assertEqual(len(self.lidas), 1); m = self.lidas[0]
        self.assertEqual((m["app"], m["sessao"], m["conversa"], m["origem"]), ("codex", "id-1", "Minha conversa", "notificacao"))
        self.assertEqual(m["texto"], "Codex terminou, em meu site. Ficou pronto.")

    def test_antigravity_busca_a_resposta_no_arquivo(self):
        self.leitor.olhar(); self.conversa_do_antigravity("Plano: loja - fase 2", "Fiz o plano.")
        self.chega(ANTI, aviso("Antigravity", "Agent finished: Plano: loja - fase 2")); self.leitor.olhar()
        self.assertEqual(self.lidas[0]["texto"], "Antigravity terminou. Fiz o plano."); self.assertEqual(self.lidas[0]["sessao"], "aaaaaaaa-0001")

    def test_antigravity_sem_arquivo_avisa_que_terminou(self):
        self.leitor.olhar(); self.chega(ANTI, aviso("Antigravity", "Agent finished: Loja")); self.leitor.olhar()
        self.assertEqual(self.lidas[0]["texto"], "Antigravity terminou. Loja.")

    def test_site_do_navegador_so_depois_de_ligado(self):
        zap = lambda t: aviso("Fulano", t, site="web.whatsapp.com")
        self.leitor.olhar(); self.chega("Chrome", zap("oi")); self.leitor.olhar(); self.assertEqual(self.lidas, [])
        self.assertEqual([p[:2] for p in N.programas_vistos()], [("Chrome|web.whatsapp.com", "WhatsApp")])
        fala.ligar_programa("Chrome|web.whatsapp.com", True)
        self.chega("Chrome", zap("chegou?")); self.chega("Chrome", zap("chegou?")); self.chega("Chrome", aviso("Promo", "x", site="loja.com"))
        self.leitor.olhar(); self.assertEqual([m["texto"] for m in self.lidas], ["WhatsApp, Fulano. chegou?"])

    def test_desligar_codex_e_ignorar_claude_antigas_e_estranhas(self):
        self.leitor.olhar(); fala.ligar_programa("codex", False)
        self.chega(CODEX, aviso("a", "b")); self.chega(CLAUDE, aviso("a", "b")); self.leitor.olhar(); self.assertEqual(self.lidas, [])
        fala.ligar_programa("codex", True)
        self.chega(CODEX, aviso("a", "velha"), ha=900); self.chega(CODEX, b"<isto nao e xml"); self.chega(CODEX, aviso("a", "boa")); self.leitor.olhar()
        self.assertEqual([m["texto"] for m in self.lidas], ["Codex terminou. boa."])


    def test_dispensar_avisos_nao_perde_os_proximos(self):
        for i in range(30):
            self.chega(CODEX, aviso("x", f"antiga {i}"))
        self.leitor.olhar()
        self.w.execute("delete from Notification")          # "Limpar tudo" no Windows
        for i in range(5):
            self.n = i                                       # e os números recomeçam
            self.chega(CODEX, aviso("a", f"nova {i}")); self.leitor.olhar()
            self.w.execute("delete from Notification")
        self.assertEqual([m["texto"][-7:] for m in self.lidas], [f"nova {i}." for i in range(5)])

    def test_pedido_do_codex_nao_diz_que_terminou(self):
        self.leitor.olhar(); self.chega(CODEX, aviso("Minha conversa", "Posso rodar isto?", resposta=False)); self.leitor.olhar()
        self.assertEqual((self.lidas[0]["tipo"], self.lidas[0]["texto"]), ("aviso", "Codex avisa, em meu site. Posso rodar isto?"))

    def test_site_com_prefixo(self):
        self.assertEqual(N.abrir_xml(aviso("a", "b", site="via web.whatsapp.com"))[1], "web.whatsapp.com")


class DoisCaminhos(BaseCaixa):
    """A IA avisa direto e o Windows também: entra uma vez só."""

    def par(self, a, b, **k):
        base = {"app": "codex", "sessao": "s", "marca": "pronto", **k}
        self.manda(a, **{**base, "origem": ""}); self.anda(1); self.manda(b, **{**base, "origem": "notificacao"}); self.anda(1)

    def test_uma_vez_so_e_a_resposta_seguinte_igual_tambem_entra(self):
        self.par("um", "um pelo windows"); self.assertEqual([m.texto for m in self.c.msgs], ["um"])
        self.par("dois", "dois pelo windows"); self.assertEqual([m.texto for m in self.c.msgs], ["um", "dois"])

    def test_a_que_traz_a_resposta_ganha_da_que_so_diz_terminou(self):
        fala.definir_sinal("amarelo"); self.anda(2)
        self.manda("terminou", app="antigravity", origem="notificacao"); self.anda(1)
        self.manda("terminou. Fiz.", app="antigravity", marca="fiz", sessao="s", conversa="c-terminou"); self.anda(1)
        self.assertEqual([m.texto for m in self.c.msgs], ["terminou. Fiz."])

    def test_a_resposta_entra_mesmo_se_o_terminou_ja_esta_falando(self):
        self.manda("terminou", app="antigravity", origem="notificacao"); self.anda(1)
        self.assertIsNotNone(self.c.atual)
        self.manda("terminou. Fiz.", app="antigravity", marca="fiz", sessao="s", conversa="c-terminou"); self.anda(1)
        self.assertEqual([m.texto for m in self.c.msgs], ["terminou", "terminou. Fiz."])

    def test_duas_conversas_juntas_nao_se_misturam(self):
        fala.definir_sinal("amarelo"); self.anda(2)
        self.manda("A", app="antigravity", origem="notificacao", sessao="a"); self.anda(1)
        self.manda("B", app="antigravity", marca="fizob", sessao="b"); self.anda(1)
        self.manda("B win", app="antigravity", marca="fizob", sessao="b", origem="notificacao"); self.anda(1)
        self.manda("A resp", app="antigravity", marca="outracoisa", sessao="a"); self.anda(1)
        self.assertEqual([m.texto for m in self.c.msgs], ["B", "A resp"])

    def test_duas_respostas_seguidas_da_mesma_conversa_entram(self):
        self.manda("um", app="codex", marca="primeirarespostacompleta", sessao="s", origem="notificacao"); self.anda(1)
        self.manda("dois", app="codex", marca="agoraoutroassunto", sessao="s"); self.anda(1)
        self.assertEqual(len(self.c.msgs), 2)

    def test_so_avisar_vale_para_o_antigravity(self):
        fala.salvar_config(conteudo="curta"); self.anda(2)
        self.manda("Antigravity terminou. Texto longo", app="antigravity", projeto=""); self.anda()
        self.assertEqual(self.c.msgs[0].texto, "Antigravity terminou.")

    def test_desligar_cala_e_tira_os_avisos_na_hora(self):
        k = {"tipo": "notificacao", "app": "Chrome|web.whatsapp.com", "nome": "WhatsApp"}
        fala.ligar_programa(k["app"], True); self.anda(2)
        self.manda("um", **k); self.manda("dois", **k); self.anda(1); self.assertEqual(self.lidas(), ["um"])
        fala.ligar_programa(k["app"], False); self.anda(2); self.anda(1)
        self.assertEqual((self.lidas(), self.c.msgs, self.c.atual), (["um"], [], None))
        self.assertFalse(os.path.exists(fala._arq("ultima.json")))

    def test_programas_diferentes_nao_se_misturam(self):
        self.manda("um", app="codex", marca="ok"); self.manda("dois", app="antigravity", marca="ok", origem="notificacao"); self.anda()
        self.assertEqual(len(self.c.msgs), 2)


if __name__ == "__main__":
    unittest.main()
