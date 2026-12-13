"""Exercise the same HTTP requests as the Harbor workflow in a disposable case store."""
from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import workbench as w


@contextmanager
def running():
    with w.ThreadingHTTPServer(("127.0.0.1", 0), w.Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


class HarborHTTP(unittest.TestCase):
    def request(self, port, action, case=None, **payload):
        headers = {"Origin": f"http://127.0.0.1:{port}", "X-Workbench": "1",
                   "Content-Type": "application/json"}
        if case:
            headers["X-Case"] = case
        conn = HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            if action == "health":
                conn.request("GET", "/api/health", headers=headers)
            else:
                conn.request("POST", "/api/" + action, json.dumps(payload), headers)
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, 200, body)
            return json.loads(body)
        finally:
            conn.close()

    def test_harbor_survives_server_restart(self):
        practice = w.HERE / "practice"
        with TemporaryDirectory() as tmp, patch.object(w, "ROOT", Path(tmp)):
            with running() as port:
                self.assertEqual(self.request(port, "state")["case"], "Harbor")
                case = self.request(port, "case", "Harbor", name="Harbor")
                self.assertEqual(case["case"], "Harbor")
                self.assertEqual(Path(case["folder"]), practice)
                self.request(port, "folder", "Harbor", folder=str(practice))
                scan = self.request(port, "scan", "Harbor")
                file = next(row for row in scan if row["name"] == "activity.csv")
                self.assertEqual(file["status"], "new")
                report = self.request(port, "import", "Harbor", files=[
                    {"name": file["name"], "hash": file["hash"]}])
                self.assertEqual(report["errors"], [])
                self.assertEqual(report["imported"][0]["records"], 9)
            with running() as port:
                self.request(port, "health")
                self.assertEqual(self.request(port, "state")["case"], "Harbor")
                reopened = self.request(port, "case", "Harbor", name="Harbor")
                self.assertEqual(reopened["path"], case["path"])
                self.assertEqual(Path(reopened["folder"]), practice)
                self.assertEqual(self.request(port, "run", "Harbor", spec={})["matched"], 9)
                self.assertEqual(self.request(port, "case", name="Separate")["sources"], [])

    def test_harbor_columns_survive_restart_and_stay_case_specific(self):
        with TemporaryDirectory() as tmp, patch.object(w, "ROOT", Path(tmp) / "cases"):
            source = Path(tmp) / "inputs"
            source.mkdir()
            shutil.copy2(w.HERE / "practice" / "activity.csv", source)
            shutil.copy2(w.HERE / "follow_up" / "change.jsonl", source)
            columns = ["ts", "actor", "extra.ticket", "extra.note"]
            with running() as port:
                harbor = self.request(port, "case", name="Harbor")
                self.assertIsNone(harbor["columns"])
                self.request(port, "folder", "Harbor", folder=str(source))
                scanned = self.request(port, "scan", "Harbor")
                imported = self.request(port, "import", "Harbor", files=scanned)
                self.assertFalse(imported["errors"])
                view = self.request(port, "run", "Harbor", spec={})
                self.assertEqual(view["matched"], 10)
                self.assertTrue(set(columns).issubset(view["fields"]))
                approval = next(row for row in view["rows"] if row["action"] == "approve test")
                self.assertEqual(json.loads(approval["fields"])["ticket"], "LAB-27")
                self.assertIn("10:00 to 10:30 UTC", json.loads(approval["fields"])["note"])
                self.assertEqual(self.request(port, "columns", "Harbor", columns=columns)["columns"], columns)
                self.assertIsNone(self.request(port, "case", "Harbor", name="Separate")["columns"])
            with running() as port:
                self.assertEqual(self.request(port, "state", "Harbor")["columns"], columns)
                restored = self.request(port, "columns", "Harbor", columns=None)
                self.assertIsNone(restored["columns"])
                self.assertIsNone(self.request(port, "state", "Harbor")["columns"])

    def test_rowan_original_fields_and_saved_layout(self):
        with TemporaryDirectory() as tmp, patch.object(w, "ROOT", Path(tmp)):
            with running() as port:
                case = self.request(port, "case", name="Rowan")
                self.assertEqual(Path(case["folder"]), w.HERE / "examples" / "rowan" / "logs")
                scan = self.request(port, "scan", "Rowan")
                imported = self.request(port, "import", "Rowan", files=scan)
                self.assertEqual(imported["errors"], [])
                ids = {source["name"]: source["id"] for source in imported["imported"]}
                self.assertEqual(len(ids), 7)
                self.assertEqual(self.request(port, "run", "Rowan", spec={})["matched"], 31)
                iis = ids["02.log"]
                original = self.request(port, "sourceFields", "Rowan", source=iis)
                self.assertEqual(original["fields"][:4], ["date", "time", "s-ip", "cs-method"])
                self.assertIn("x-request-id", original["fields"])
                self.assertIsNone(original["columns"])
                columns = ["extra.sc-status", "extra.x-request-id"]
                self.request(port, "columns", "Rowan", source=iis, columns=columns)
                self.assertIsNone(self.request(port, "state", "Rowan")["columns"])
                view = self.request(port, "run", "Rowan", spec={"sources": [iis], "group": columns[0]})
                self.assertEqual({row["value"]: row["count"] for row in view["rows"]}, {"200": 3, "202": 2})
                dns = self.request(port, "run", "Rowan", spec={"sources": [ids["06.jsonl"]]})
                self.assertTrue(all(row["ts"].startswith("2026-12-03T") for row in dns["rows"]))
                self.assertIn("extra.answers[0]", dns["fields"])
            with running() as port:
                self.assertEqual(self.request(port, "sourceFields", "Rowan", source=iis)["columns"], columns)
                self.assertIsNone(self.request(port, "sourceFields", "Rowan", source=ids["03.jsonl"])["columns"])


if __name__ == "__main__":
    unittest.main()
