"""Read-only companion for aniimo-map-helper v0.4.3. No screenshot capture."""
import argparse
import base64
import http.client
import ipaddress
import json
from pathlib import Path
import re
import secrets
import socket
import tempfile
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode

PAGE = Path(__file__).with_name("index.html").read_bytes()
KEY = re.compile(r"[a-zA-Z0-9-]{1,120}")
CONFIRMED = re.compile(
    r"(失落地宫\d+|Sanctum \d+|6钥匙奖励房|6-key reward room) · "
    r"(你的位置|等待角色定位|正在重新定位|保留上次位置|Your position|Locating player|"
    r"Reacquiring position|Last known position)"
)


def read_overlay(port, key):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", "/api/overlay/frame?" + urlencode({"image_key": key}))
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Overlay unavailable")
        return json.loads(response.read(25_000_000))
    finally:
        connection.close()


def phone_frame(frame, previous):
    if not frame.get("enabled"):
        return {"state": "disabled"}
    # v0.4.3 also publishes an unconfirmed preview on startup. Fail closed
    # if a future version changes the title format or the image protocol.
    match = CONFIRMED.fullmatch(frame.get("title", ""))
    key = frame.get("map_key", "")
    if not match or not KEY.fullmatch(key):
        return {"state": "waiting"}
    out = {"state": "map", "name": match[1], "key": key,
           "age": max(0, int(time.time() - frame["updated"]))}
    if not (key == previous and frame.get("image_unchanged")):
        data = frame.get("image")
        if not data or not data.startswith("iVBORw0KGgo"):
            return {"state": "waiting"}
        out["image"] = data
    player = frame.get("player")
    if player and 0 <= player["x"] <= 1 and 0 <= player["y"] <= 1:
        out["player"] = {k: player[k] for k in ("x", "y", "held", "label")}
    return out


class Phone(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src data:; "
                         "script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            return self.reply(200, PAGE, "text/html; charset=utf-8")
        if self.path != "/frame":
            return self.reply(404)
        auth = self.headers.get("Authorization", "").encode()
        if not secrets.compare_digest(auth, self.server.bearer):
            return self.reply(403)
        key = self.headers.get("X-Map-Key", "")
        if key and not KEY.fullmatch(key):
            return self.reply(400)
        try:
            result = phone_frame(read_overlay(self.server.helper_port, key), key)
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError):
            result = {"state": "offline"}
        self.reply(200, json.dumps(result, separators=(",", ":")).encode(), "application/json")


def lan_address():
    # Select the default interface without sending any packets.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect(("192.0.2.1", 80))
        return sock.getsockname()[0]


def pairing_page(url, path):
    try:
        import cv2
        matrix = cv2.QRCodeEncoder_create().encode(url)
        matrix = cv2.copyMakeBorder(matrix, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
        png = cv2.imencode(".png", matrix)[1]
    except (ImportError, AttributeError):
        return False
    qr = base64.b64encode(png).decode()
    path.write_text(f"""<!doctype html><meta charset=utf-8><title>地宫地图配对</title>
    <style>body{{font:18px system-ui;text-align:center;background:#102027;color:#e8fff8;padding:5vh}}
    img{{width:328px;image-rendering:pixelated}}p{{color:#aac9c3}}</style>
    <h1>手机扫码查看地宫</h1><p>连接同一局域网，在手机浏览器中打开</p>
    <img alt="配对二维码" src="data:image/png;base64,{qr}">
    <p>请保留同步窗口和电脑助手网页，勿分享二维码</p>""", encoding="utf-8")
    return True


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--lan", action="store_true")
    group.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18732)
    parser.add_argument("--helper-port", type=int, default=18731)
    args = parser.parse_args()
    address = ipaddress.IPv4Address(lan_address() if args.lan else args.bind)
    private = ("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8")
    if not address.is_loopback and not any(address in ipaddress.ip_network(n) for n in private):
        parser.error("Use --bind with the computer's private Wi-Fi IPv4 address")
    with ThreadingHTTPServer((str(address), args.port), Phone) as server, tempfile.TemporaryDirectory() as tmp:
        token = secrets.token_urlsafe(24)
        server.bearer = ("Bearer " + token).encode()
        server.helper_port = args.helper_port
        url = f"http://{address}:{server.server_port}/#{token}"
        print(f"Private map link (Ctrl+C to stop)\n{url}", flush=True)
        path = Path(tmp) / "pair.html"
        if not address.is_loopback and pairing_page(url, path):
            webbrowser.open(path.as_uri())
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
