"""CLI regression tests; graph-tool tests run when graph-tool is installed."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import igraph as ig
import jgf.igraph

MAIN = Path(__file__).resolve().parents[1] / "main.py"


class CommunitiesTest(unittest.TestCase):
    def invoke(self, graphs, **options):
        with TemporaryDirectory() as work:
            work = Path(work)
            jgf.igraph.save(graphs, str(work / "input.json.gz"), compressed=True)
            (work / "config.json").write_text(json.dumps({"network": "input.json.gz", **options}))
            result = subprocess.run(
                [sys.executable, str(MAIN), "config.json"], cwd=work, capture_output=True, text=True,
            )
            product = work / "product.json"
            output = work / "output/network.json.gz"
            rows = jgf.igraph.load(str(output), compressed=True) if output.exists() else []
            return result, json.loads(product.read_text()) if product.exists() else {}, rows

    def assert_memberships(self, graphs, **options):
        result, product, output = self.invoke(graphs, **options)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(product["errors"], [])
        self.assertEqual(len(output), len(graphs))
        for original, labelled in zip(graphs, output):
            self.assertEqual(labelled.vcount(), original.vcount())
            self.assertEqual(labelled.get_edgelist(), original.get_edgelist())
            self.assertEqual(labelled.is_directed(), original.is_directed())
            self.assertTrue(all(isinstance(x, int) and x >= 0 for x in labelled.vs["Community"]))

    def test_infomap_unweighted_multiple_graphs(self):
        self.assert_memberships([ig.Graph.Ring(8), ig.Graph.Ring(6, directed=True)], method="infomap")

    def test_unweighted_significance_and_regular_layered_louvain(self):
        unweighted = ig.Graph.Ring(8)
        self.assert_memberships([unweighted], method="louvain", **{"louvain-quality-function": "significance"})
        unweighted.es["layer"] = ["a", "b"] * 4
        self.assert_memberships([unweighted], method="louvain", **{"louvain-quality-function": "significance"})

    def test_signed_louvain_and_infomap_rejection(self):
        graph = ig.Graph.Ring(8)
        graph.es["weight"] = [1, -2] * 4
        self.assert_memberships([graph], method="louvain")
        result, product, _ = self.invoke([graph], method="infomap")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Infomap does not work for negative weights.", product["errors"])

    def test_all_documented_weighted_louvain_quality_functions(self):
        graph = ig.Graph.Ring(8)
        for weights in ([1, 2] * 4, [1, -2] * 4):
            graph.es["weight"] = weights
            for quality in ("modularity", "rbconfiguration", "rber", "cpm", "surprise"):
                with self.subTest(weights=weights[:2], quality=quality):
                    self.assert_memberships([graph], method="louvain", **{"louvain-quality-function": quality})

    def test_weighted_significance_reports_explicit_error(self):
        graph = ig.Graph.Ring(8)
        graph.es["weight"] = [2] * 8
        result, product, _ = self.invoke([graph], method="louvain", **{"louvain-quality-function": "significance"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("Significance quality does not work for weighted networks", product["errors"])

    @unittest.skipUnless(importlib.util.find_spec("graph_tool"), "graph-tool not installed")
    def test_signed_sbm_plain_and_layered(self):
        graph = ig.Graph.Ring(8, directed=True)
        graph.es["weight"] = [2, -2, 1, -3] * 2
        layered = graph.copy()
        layered.es["layer"] = ["a", "a", "b", "b"] * 2
        self.assert_memberships([graph, layered], method="sbm")


if __name__ == "__main__":
    unittest.main()
