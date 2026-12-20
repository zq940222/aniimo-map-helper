import http.client
import json
import threading
import time
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer

import bridge


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.frame = dict(enabled=True, title="失落地宫35 · 你的位置", updated=time.time(),
                          map_key="session-map-2", image="iVBORw0KGgo=", hotkeys={},
                          player=dict(x=.4, y=.6, held=False, label="你", polygon=[]))

    def test_preview_reset_and_unknown_title(self):
        for title in ("失落地宫31 · 地图预览 · 尚未确认", "Sanctum 31 · Map preview · Unconfirmed",
                      "等待识别地宫", "失落地宫35 · 未知状态"):
            self.assertEqual(bridge.phone_frame(dict(self.frame, title=title), ""), {"state": "waiting"})
        self.assertEqual(bridge.phone_frame(dict(self.frame, enabled=False), ""), {"state": "disabled"})

    def test_map_changes_and_position_only(self):
        first = bridge.phone_frame(self.frame, "")
        self.assertEqual(first["name"], "失落地宫35")
        self.assertIn("image", first)
        self.assertNotIn("hotkeys", first)
        self.assertNotIn("polygon", first["player"])
        self.frame.pop("image")
        self.frame.update(image_unchanged=True, title="Sanctum 35 · Last known position")
        self.frame["player"].update(x=.7, held=True)
        update = bridge.phone_frame(self.frame, first["key"])
        self.assertNotIn("image", update)
        self.assertTrue(update["player"]["held"])
        self.assertEqual(update["player"]["x"], .7)
        self.assertEqual(bridge.phone_frame(self.frame, "different")["state"], "waiting")

    def test_read_only_http(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), bridge.Phone) as server:
            server.bearer = b"Bearer test"
            server.helper_port = 18731
            threading.Thread(target=server.serve_forever, daemon=True).start()
            def get(path, token="", key=""):
                client = http.client.HTTPConnection(*server.server_address, timeout=2)
                try:
                    client.request("GET", path, headers={"Authorization": token, "X-Map-Key": key})
                    response = client.getresponse()
                    return response.status, response.read()
                finally:
                    client.close()
            try:
                with patch("bridge.read_overlay", return_value=self.frame) as read:
                    self.assertEqual(get("/frame")[0], 403)
                    self.assertEqual(get("/frame", "Bearer test", "../bad")[0], 400)
                    self.assertEqual(get("/api/native", "Bearer test")[0], 404)
                    read.assert_not_called()
                    self.assertEqual(json.loads(get("/frame", "Bearer test")[1])["state"], "map")
                    read.assert_called_once_with(18731, "")
                    read.side_effect = ConnectionRefusedError
                    self.assertEqual(json.loads(get("/frame", "Bearer test")[1])["state"], "offline")
            finally:
                server.shutdown()


if __name__ == "__main__":
    unittest.main()
