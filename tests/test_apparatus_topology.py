"""The diagram must depict the retained hardware command topology."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from config.runze_setup import RUNZE_PLUMBING
from ui.qt.connections import commanded_route, default_connections, load_connections


class ApparatusTopologyTests(unittest.TestCase):
    def setUp(self):
        self.edges = default_connections(RUNZE_PLUMBING)
        self.nodes = {e[k] for e in self.edges for k in ("source", "target")}

    def path(self, action, route, detail="", status="running"):
        steps = commanded_route(
            self.edges,
            RUNZE_PLUMBING,
            SimpleNamespace(action=action, route=route, detail=detail, status=status),
        )
        return [
            (self.edges[int(i)]["source"], self.edges[int(i)]["target"])
            if direction
            else (self.edges[int(i)]["target"], self.edges[int(i)]["source"])
            for i, direction in steps
        ]

    def test_every_configured_port_is_a_selector_branch(self):
        for port in RUNZE_PLUMBING.selector_ports:
            self.assertIn(
                dict(source="selector", target=port.key, kind="liquid"), self.edges
            )
        self.assertNotIn(
            dict(source="mixing", target="pump_valve", kind="liquid"), self.edges
        )
        self.assertIn("outlet_waste", self.nodes)
        self.assertIn("cell_waste", self.nodes)

    def test_strokes_start_or_end_at_syringe(self):
        self.assertEqual(
            self.path("aspirate", "Water"),
            [("water", "selector"), ("selector", "pump_valve"), ("pump_valve", "pump")],
        )
        self.assertEqual(
            self.path("dispense", "Water → Mixing vessel"),
            [
                ("pump", "pump_valve"),
                ("pump_valve", "selector"),
                ("selector", "mixing"),
            ],
        )
        self.assertEqual(
            self.path("drain", "Water → syringe outlet / waste"),
            [("pump", "pump_valve"), ("pump_valve", "outlet_waste")],
        )
        self.assertEqual(
            self.path("flow", "Mixing vessel → Flow cell")[-2:],
            [("selector", "flow_cell"), ("flow_cell", "cell_waste")],
        )
        self.assertEqual(self.path("aspirate", "Water", status="completed"), [])
        self.assertEqual(self.path("measure", "Flow cell"), [])

    def test_old_map_uses_corrected_defaults_without_deleting_original(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            original = json.dumps(
                {
                    "version": 1,
                    "connections": [
                        dict(source="mixing", target="pump_valve", kind="liquid")
                    ],
                }
            )
            path.write_text(original)
            self.assertEqual(
                load_connections(path, RUNZE_PLUMBING, self.nodes), self.edges
            )
            self.assertEqual(path.read_text(), original)

    def test_current_custom_map_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connections.json"
            path.write_text(
                json.dumps(
                    {
                        "version": 2,
                        "nodes": list(self.nodes),
                        "connections": self.edges[:-1],
                    }
                )
            )
            self.assertEqual(
                load_connections(path, RUNZE_PLUMBING, self.nodes), self.edges[:-1]
            )
