"""Testes da troca de mensagens entre o serviço de escuta e o app.  Rodar:  python -m unittest -v"""
import unittest

from input_service import from_json, to_json
from win_input import DeviceInfo, InputEvent


class ProtocolTest(unittest.TestCase):
    def test_round_trip_hid(self):
        ev = InputEvent("raw_hid", t=123, device=DeviceInfo("A9 Pro (Bluetooth AVRCP)", usage_page=0x0C),
                        handle=42, reports=[b"\x01\xcd\x00", b"\x01\x00\x00"])
        back = from_json(to_json(ev))
        self.assertEqual(ev, back)

    def test_round_trip_hook_without_device(self):
        ev = InputEvent("hook", t=5, key="PLAY_PAUSE", down=True, injected=True, detail="ação ã")
        line = to_json(ev)
        self.assertTrue(line.isascii())  # o canal entre os processos é ASCII
        self.assertEqual(ev, from_json(line))


if __name__ == "__main__":
    unittest.main()
