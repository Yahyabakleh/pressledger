import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from app import create_app


class LedgerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name + "/test.db"
        self.client = TestClient(create_app(self.path))

    def send(self, key, copies=40):
        return self.client.post("/runs", headers={"Idempotency-Key": key},
                                json={"edition": "orchid", "copies": copies})

    def test_concurrent_retries(self):
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(self.send, ["same"] * 12))
        self.assertEqual(sorted(r.status_code for r in results), [200] * 11 + [201])
        self.assertEqual(len({r.json()["id"] for r in results}), 1)
        self.assertEqual(self.send("same", 90).status_code, 409)

    def test_restart_and_parallel_workers(self):
        for i in range(8):
            self.send(str(i))
        client = TestClient(create_app(self.path))
        with ThreadPoolExecutor(4) as pool:
            counts = list(pool.map(lambda _: client.post("/process?limit=3").json()["processed"], range(4)))
        self.assertEqual(sorted(counts), [0, 2, 3, 3])
        self.assertEqual(client.get("/report").json(), {"copies": {"orchid": 320}, "pending": 0})

    def test_bad_input(self):
        self.assertEqual(self.send("bad", -1).status_code, 422)
        self.assertEqual(self.client.get("/report").json()["pending"], 0)
