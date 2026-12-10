"""Drives the real Pinecone SDK against a local fake, to check call shapes without an account."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import make_settings
from app.adapters.retriever import PineconeRetriever

pinecone = pytest.importorskip("pinecone")
SEEN: list[tuple[str, dict]] = []


class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, body))
        reply = json.dumps({"matches": [{"_id": "IT-WIFI@2.0#2", "_score": 0.9}], "namespace": "n", "usage": {"read_units": 1}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, *args):
        pass


def test_dense_and_sparse_search_requests(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        retriever = object.__new__(PineconeRetriever)  # skip the control-plane lookup
        retriever.settings = make_settings(tmp_path)
        retriever.index = pinecone.Pinecone(api_key="fake").index(host=f"http://127.0.0.1:{server.server_port}")
        assert retriever.dense("windows wifi", "it_wifi") == ["IT-WIFI@2.0#2"]
        assert retriever.sparse("windows wifi", "it_wifi") == ["IT-WIFI@2.0#2"]
    finally:
        server.shutdown()
    assert [b["score_by"][0]["type"] for _, b in SEEN] == ["embed", "sparse_embed"]
    assert SEEN[0][1]["filter"] == {"category": {"$eq": "it_wifi"}}
    assert SEEN[0][0].endswith("/documents/search")
