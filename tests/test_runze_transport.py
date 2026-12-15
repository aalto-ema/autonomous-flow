"""Runze packet and transport tests using fixed bytes and an in-memory serial port."""

import unittest
from unittest.mock import patch
from runze.bus import RunzeBus, RunzeCommunicationError
from runze.protocol import build_common_command, parse_common_reply, split_u16_le

PACKET = bytes.fromhex("CC 01 3E 34 12 DD 2E 02")


class ProtocolTests(unittest.TestCase):
    def test_wire_order_and_checksum(self):
        self.assertEqual(build_common_command(1, 0x3E, *split_u16_le(0x1234)), PACKET)
        self.assertEqual(parse_common_reply(PACKET).value_u16, 0x1234)
        for invalid in (-1, 65536):
            with self.assertRaises(ValueError):
                split_u16_le(invalid)
        for offset in range(8):
            damaged = bytearray(PACKET)
            damaged[offset] ^= 1
            with self.assertRaises(ValueError):
                parse_common_reply(bytes(damaged))

    @patch("runze.bus.time.sleep")
    @patch("runze.bus.serial.Serial")
    def test_bad_reply_prevents_replay(self, serial, _sleep):
        for reply in [b"", PACKET[:5], PACKET[:-1] + b"!", build_common_command(2, 0)]:
            with self.subTest(reply=reply), RunzeBus("fake") as bus:
                device = serial.return_value
                device.reset_mock()
                device.read.return_value = reply
                with self.assertRaises(RunzeCommunicationError):
                    bus.send_command(PACKET)
                with self.assertRaisesRegex(RunzeCommunicationError, "uncertain"):
                    bus.send_command(PACKET)
                device.write.assert_called_once_with(PACKET)

    @patch("runze.bus.time.sleep")
    @patch("runze.bus.serial.Serial")
    def test_valid_reply(self, serial, _sleep):
        serial.return_value.read.return_value = PACKET
        with RunzeBus("fake") as bus:
            self.assertEqual(bus.send_command(PACKET).address, 1)
        serial.return_value.close.assert_called_once()
