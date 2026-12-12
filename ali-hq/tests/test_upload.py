import base64, os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__)); from helpers import *
from test_core import mk, worker, HQError

class RemoteDeliverables(unittest.TestCase):
    def _run(self, files):
        hq = mk(); w = worker(hq); p = hq.create_project("p", "Software Development")
        t = hq.create_task(title="t", project_id=p["project_id"], agent="automation-engineer", executor="script", executor_args={"script": "selftest_report"})
        hq.schedule(); c = hq.claim(w); self.assertTrue(c["task"])
        b = lambda x: base64.b64encode(x).decode()
        out = {"ok": True, "deliverables": [{"path": "/remote/x", "rel": r, "content_b64": b(d)} for r, d in files]}
        return hq, t, hq.finish(w, t["task_id"], c["run_id"], out)

    def test_upload_stored_and_review_required(self):
        hq, t, r = self._run([("report.md", b"hello")])
        self.assertEqual(r["status"], "REVIEW_REQUIRED")
        d = hq.deliverables(t["task_id"])[0]; self.assertEqual(open(d["path"], "rb").read(), b"hello")

    def test_upload_path_traversal_rejected(self):
        hq, t, r = self._run([("../../evil.txt", b"x"), ("/etc/evil", b"x")])
        self.assertEqual(hq.deliverables(t["task_id"]), []); self.assertNotEqual(r["status"], "COMPLETED")

if __name__ == "__main__": unittest.main()
