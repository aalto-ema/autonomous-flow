"""Exercise SDK-process failures without loading the SDK or contacting a device."""

import threading
import unittest
from unittest.mock import Mock

from adapters.palmsens_worker import PalmSensWorker


class PalmSensWorkerFailureTests(unittest.TestCase):
    def worker(self):
        worker = object.__new__(PalmSensWorker)
        worker._connected = True
        worker._active = False
        worker.faulted = False
        worker._abort_timed_out = False
        worker._lock = threading.Lock()
        worker._control_lock = threading.Lock()
        worker._process = Mock()
        worker._process.is_alive.return_value = True
        worker._normal = Mock()
        worker._control = Mock()
        return worker

    def test_idle_worker_exit_invalidates_connection(self):
        worker = self.worker()
        worker._process.is_alive.return_value = False
        self.assertFalse(worker.connected)
        self.assertTrue(worker.faulted)
        with self.assertRaisesRegex(RuntimeError, "recover"):
            worker.connect()
        worker._normal.send.assert_not_called()

    def test_dead_worker_is_rejected_before_command_dispatch(self):
        worker = self.worker()
        worker._process.is_alive.return_value = False
        with self.assertRaisesRegex(RuntimeError, "worker exited"):
            worker._call("connect")
        self.assertTrue(worker.faulted)
        self.assertFalse(worker._lock.locked())
        worker._normal.send.assert_not_called()

    def test_worker_exit_while_waiting_requires_recovery(self):
        worker = self.worker()
        worker._process.is_alive.side_effect = [True, False]
        worker._normal.poll.return_value = False
        with self.assertRaisesRegex(RuntimeError, "worker exited"):
            worker._call("connect")
        self.assertTrue(worker.faulted)
        self.assertFalse(worker._lock.locked())
        worker._normal.send.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, "recover"):
            worker._call("connect")
        worker._normal.send.assert_called_once()

    def test_failed_abort_replies_require_recovery(self):
        for failure in ("dead", "send", "receive", "rejected", "timeout"):
            with self.subTest(failure=failure):
                worker = self.worker()
                if failure == "dead":
                    worker._process.is_alive.return_value = False
                elif failure == "send":
                    worker._control.send.side_effect = BrokenPipeError()
                elif failure == "receive":
                    worker._control.poll.return_value = True
                    worker._control.recv.side_effect = EOFError()
                elif failure == "rejected":
                    worker._control.recv.return_value = ("error", "Abort failed")
                else:
                    worker._control.poll.return_value = False
                with self.assertRaises((RuntimeError, TimeoutError)):
                    worker.abort_measurement()
                self.assertTrue(worker.faulted)
                self.assertFalse(worker.connected)
                with self.assertRaisesRegex(RuntimeError, "recover"):
                    worker.connect()
                worker._normal.send.assert_not_called()

    def test_successful_abort_and_ordinary_sdk_errors_do_not_fault_worker(self):
        worker = self.worker()
        worker._control.recv.return_value = ("result", True)
        self.assertTrue(worker.abort_measurement())
        self.assertFalse(worker.faulted)
        worker._normal.recv.return_value = ("error", "Missing runtime")
        with self.assertRaisesRegex(RuntimeError, "Missing runtime"):
            worker._call("connect")
        self.assertFalse(worker.faulted)
