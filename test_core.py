"""Testes do núcleo portável.  Rodar:  python -m unittest -v test_core"""
import unittest

from core import DEFAULT_MAPPING, Gesture, GestureEngine, RuleSet, fill, parse_actions


def run(script) -> str:
    got = []
    e = GestureEngine(lambda g: got.append(g.name + (f"({g.vol_delta:.2f})" if g.vol_delta else "")))
    script(e)
    return ",".join(got)


class GestureEngineTest(unittest.TestCase):
    def test_single(self):
        self.assertEqual("PLAY_PAUSE.x1", run(lambda e: (e.feed("PLAY_PAUSE", True, 0), e.feed("PLAY_PAUSE", False, 80),
                                                         e.tick(300), e.tick(600))))

    def test_double(self):
        self.assertEqual("PLAY_PAUSE.x2", run(lambda e: (e.feed("PLAY_PAUSE", True, 0), e.feed("PLAY_PAUSE", False, 80),
                                                         e.tick(150), e.feed("PLAY_PAUSE", True, 200),
                                                         e.feed("PLAY_PAUSE", False, 280), e.tick(500), e.tick(800))))

    def test_triple(self):
        def s(e):
            for i in range(3):
                e.feed("NEXT", True, i * 200)
                e.feed("NEXT", False, i * 200 + 60)
                e.tick(i * 200 + 100)
            e.tick(1200)
        self.assertEqual("NEXT.x3", run(s))

    def test_hold_fires_once(self):
        self.assertEqual("PLAY_PAUSE.hold", run(lambda e: (e.feed("PLAY_PAUSE", True, 0), e.tick(500), e.tick(800),
                                                           e.feed("PLAY_PAUSE", False, 1500), e.tick(2500))))

    def test_tap_then_hold(self):
        self.assertEqual("PLAY_PAUSE.x1+hold", run(lambda e: (e.feed("PLAY_PAUSE", True, 0), e.feed("PLAY_PAUSE", False, 80),
                                                              e.feed("PLAY_PAUSE", True, 200), e.tick(1000),
                                                              e.feed("PLAY_PAUSE", False, 1200), e.tick(2000))))

    def test_autorepeat_ignored(self):
        self.assertEqual("VOL_UP.x1", run(lambda e: (e.feed("VOL_UP", True, 0), e.feed("VOL_UP", True, 30),
                                                     e.feed("VOL_UP", True, 60), e.feed("VOL_UP", False, 90), e.tick(600))))

    def test_absolute_volume_steps(self):
        self.assertEqual("VOLABS_UP.x3(0.06)", run(lambda e: (e.tap("VOLABS_UP", 0, 0.02), e.tap("VOLABS_UP", 150, 0.02),
                                                              e.tap("VOLABS_UP", 300, 0.02), e.tick(500), e.tick(800))))

    def test_volume_echo_is_one_tap(self):
        # o M10 dispara 2 notificações (~30-90 ms) para cada toque duplo
        self.assertEqual("VOLABS_UP.x1(0.06)", run(lambda e: (e.tap("VOLABS_UP", 0, 0.06), e.extend("VOLABS_UP", 40, 0.0),
                                                              e.tick(500))))

    def test_extend_after_emit_is_new_tap(self):
        self.assertEqual("VOLABS_UP.x1(0.06),VOLABS_UP.x1(0.06)",
                         run(lambda e: (e.tap("VOLABS_UP", 0, 0.06), e.tick(500), e.extend("VOLABS_UP", 600, 0.06),
                                        e.tick(1100))))

    def test_keys_independent(self):
        self.assertEqual("NEXT.x1,PREV.x1", run(lambda e: (e.feed("NEXT", True, 0), e.feed("NEXT", False, 50),
                                                           e.feed("PREV", True, 100), e.feed("PREV", False, 150), e.tick(1000))))

    def test_stuck_key_recovers(self):
        def s(e):
            e.feed("STOP", True, 0)
            e.tick(800)       # hold
            e.tick(9000)      # "up" perdido -> reseta
            e.feed("STOP", True, 9100)
            e.feed("STOP", False, 9150)
            e.tick(9700)
        self.assertEqual("STOP.hold,STOP.x1", run(s))


class RuleSetTest(unittest.TestCase):
    def setUp(self):
        self.rs = RuleSet.parse(DEFAULT_MAPPING.splitlines() + ["[A9 Pro] PLAY_PAUSE.x2 = beep", "linha ruim"])

    def test_generic(self):
        self.assertEqual("say: toque duplo", self.rs.find("PLAY_PAUSE.x2", "M10 (Bluetooth AVRCP)").action)

    def test_regra_por_programa_em_foco(self):
        rs = RuleSet.parse(["PLAY_PAUSE.x1 = pass", "{claude} PLAY_PAUSE.x1 = ditado",
                            "[M10] PLAY_PAUSE.x1 = beep", "[M10] {code} PLAY_PAUSE.x1 = block", "{x} = errado", "{y"])
        self.assertEqual("ditado", rs.find("PLAY_PAUSE.x1", "M10", "claude.exe").action)
        self.assertEqual("ditado", rs.find("PLAY_PAUSE.x1", None, "Claude.exe").action)
        self.assertEqual("block", rs.find("PLAY_PAUSE.x1", "M10", "code.exe").action)
        self.assertEqual("beep", rs.find("PLAY_PAUSE.x1", "M10", "chrome.exe").action)
        self.assertEqual("pass", rs.find("PLAY_PAUSE.x1", "outro", "chrome.exe").action)
        self.assertEqual("pass", rs.find("PLAY_PAUSE.x1", "outro").action)
        self.assertEqual(2, len(rs.errors))

    def test_device_specific_wins(self):
        self.assertEqual("beep", self.rs.find("play_pause.x2", "A9 Pro (Bluetooth AVRCP)").action)

    def test_missing(self):
        self.assertIsNone(self.rs.find("STOP.x1", "x"))

    def test_syntax_errors(self):
        self.assertEqual(1, len(self.rs.errors))

    def test_actions(self):
        self.assertEqual([("pass", ""), ("say", "próxima")], parse_actions("pass && say: próxima"))
        self.assertEqual([("post", "http://x:1/a | {}")], parse_actions("post: http://x:1/a | {}"))

    def test_fill_json_escapes(self):
        g = Gesture("NEXT", "x1", 1, 0, 0)
        self.assertEqual('{"d":"a\\"b"}', fill('{"d":"{device}"}', g, 'a"b', as_json=True))


if __name__ == "__main__":
    unittest.main()
