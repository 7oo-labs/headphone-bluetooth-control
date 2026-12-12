import json
import os
import tempfile
import unittest

from respostas import limpar_para_fala, mensagem_do_gancho, nome_do_projeto, ultima_resposta_do_transcript
from sons import gerar_wav


class Limpeza(unittest.TestCase):
    def test_markdown_vira_frases(self):
        t = limpar_para_fala("## Resultado\n\n- **Testes** passaram\n- Enviado ao `GitHub`")
        self.assertEqual("Resultado. Testes passaram. Enviado ao GitHub.", t)

    def test_codigo_e_links(self):
        t = limpar_para_fala("Veja [o app](app.py:10) e https://x.com/a\n```python\nprint(1)\n```\nFim")
        self.assertEqual("Veja o app e um link. (tem um trecho de código na tela). Fim.", t)

    def test_caminho_vira_nome_do_arquivo(self):
        self.assertEqual("Abra iniciar.cmd.", limpar_para_fala(r"Abra C:\Users\x\proj\iniciar.cmd"))

    def test_tabela(self):
        t = limpar_para_fala("| Gesto | Ação |\n|---|---|\n| x1 | play |")
        self.assertEqual("Gesto, Ação. x1, play.", t)

    def test_limite(self):
        t = limpar_para_fala("Frase curta. " * 300, limite=200)
        self.assertTrue(t.endswith("A resposta continua na tela."))
        self.assertLess(len(t), 260)

    def test_nome_do_projeto(self):
        self.assertEqual("headphone bluetooth control", nome_do_projeto(r"C:\a\headphone-bluetooth-control"))
        self.assertEqual("O agente", nome_do_projeto(None))


class Gancho(unittest.TestCase):
    def test_stop_com_texto(self):
        m = mensagem_do_gancho({"hook_event_name": "Stop", "cwd": r"C:\p\meu_app", "last_assistant_message": "Pronto!"})
        self.assertEqual({"tipo": "fim", "projeto": "meu app", "texto": "meu app terminou. Pronto!",
                          "conversa": None, "sessao": None}, m)

    def test_resposta_longa_e_lida_inteira_com_aviso_de_tempo(self):
        longa = "Esta é uma frase com várias palavras. " * 200  # ~1400 palavras ≈ 9 min
        m = mensagem_do_gancho({"hook_event_name": "Stop", "cwd": r"C:\p\app", "last_assistant_message": longa})
        self.assertIn("Resposta longa, cerca de 9 minutos.", m["texto"])
        self.assertNotIn("continua na tela", m["texto"])
        self.assertGreater(len(m["texto"]), len(longa) - 50)
        curta = mensagem_do_gancho({"hook_event_name": "Stop", "cwd": "x", "last_assistant_message": "Ok."})
        self.assertNotIn("Resposta longa", curta["texto"])

    def test_titulo_da_conversa(self):
        linhas = [{"type": "user", "message": {"role": "user", "content": "oi"}},
                  {"type": "ai-title", "aiTitle": "Primeiro nome", "sessionId": "s"},
                  {"type": "custom-title", "customTitle": "Nome novo", "sessionId": "s"}]
        with tempfile.TemporaryDirectory() as d:
            caminho = os.path.join(d, "s.jsonl")
            with open(caminho, "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(x) for x in linhas))
            m = mensagem_do_gancho({"hook_event_name": "Stop", "cwd": "x", "transcript_path": caminho,
                                    "session_id": "s", "last_assistant_message": "Feito."})
        self.assertEqual("Nome novo", m["conversa"])
        self.assertEqual("s", m["sessao"])

    def test_stop_lendo_transcricao(self):
        linhas = [
            {"type": "user", "message": {"role": "user", "content": "faça"}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Vou ver."},
                                                          {"type": "tool_use", "name": "Read"}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Feito."}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Tudo certo."}]}},
        ]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.jsonl")
            with open(p, "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(x) for x in linhas))
            self.assertEqual("Feito.\nTudo certo.", ultima_resposta_do_transcript(p))
            m = mensagem_do_gancho({"hook_event_name": "Stop", "cwd": d, "transcript_path": p}, tentativas=1)
            self.assertTrue(m["texto"].endswith("terminou. Feito. Tudo certo."))

    def test_avisos(self):
        m = mensagem_do_gancho({"hook_event_name": "Notification", "cwd": r"C:\x\api",
                                "notification_type": "permission_prompt", "message": "Claude needs permission"})
        self.assertEqual("api está pedindo sua permissão.", m["texto"])
        self.assertIsNone(mensagem_do_gancho({"hook_event_name": "Notification", "notification_type": "idle_prompt"}))

    def test_codex(self):
        m = mensagem_do_gancho({"type": "agent-turn-complete", "cwd": r"C:\x\site", "last-assistant-message": "Ok"})
        self.assertEqual("site terminou. Ok.", m["texto"])

    def test_evento_desconhecido(self):
        self.assertIsNone(mensagem_do_gancho({"hook_event_name": "PreToolUse"}))


class Vozes(unittest.TestCase):
    def test_dividir_primeiro_pedaco_curto(self):
        from vozes import dividir
        p = dividir("Primeira frase. " + "Outra frase longa aqui. " * 40)
        self.assertEqual("Primeira frase. Outra frase longa aqui. Outra frase longa aqui. Outra frase longa aqui. "
                         "Outra frase longa aqui. Outra frase longa aqui. Outra frase longa aqui.", p[0])
        self.assertTrue(all(len(x) <= 450 for x in p))
        self.assertEqual(" ".join(p), ("Primeira frase. " + "Outra frase longa aqui. " * 40).strip())

    def test_catalogo_sem_repetir(self):
        from vozes import CATALOGO
        ids = [v[0] for v in CATALOGO]
        self.assertEqual(len(ids), len(set(ids)))


class Sons(unittest.TestCase):
    def test_wav_valido(self):
        for nome in ("fim", "aviso", "ouvindo", "enviado"):
            self.assertTrue(gerar_wav(nome).startswith(b"RIFF"))


if __name__ == "__main__":
    unittest.main()
