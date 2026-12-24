"""Check desktop control and the private test sites from a disposable OSWorld VM."""

import json
import re
import selectors
import socket
import socketserver
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path


def check(cid, port, web_port, caddy):
    bridge = json.loads(subprocess.check_output(["docker", "inspect", cid]))[0]["NetworkSettings"]
    guest = bridge["Networks"]["bridge"]
    sites = re.findall(r"http://([a-z0-9.-]+)", Path(caddy).read_text())
    if not sites or not all(h.endswith(".127.0.0.1.nip.io") for h in sites):
        raise ValueError("Expected loopback test sites")

    class Forward(socketserver.BaseRequestHandler):
        def handle(self):
            if self.client_address[0] != guest["IPAddress"]:
                return
            with socket.create_connection(("127.0.0.1", int(web_port)), 10) as upstream:
                with selectors.DefaultSelector() as poll:
                    poll.register(self.request, selectors.EVENT_READ, upstream)
                    poll.register(upstream, selectors.EVENT_READ, self.request)
                    while events := poll.select(15):
                        for key, _ in events:
                            data = key.fileobj.recv(65536)
                            if not data:
                                return
                            key.data.sendall(data)

    with socketserver.ThreadingTCPServer((guest["Gateway"], 0), Forward) as proxy:
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        command = f"""
import concurrent.futures, requests, pyautogui
pyautogui.moveTo(151, 145)
assert tuple(pyautogui.position()) == (151,145)
def probe(site):
    response = requests.get('http://{guest["Gateway"]}:{proxy.server_address[1]}/',
                            headers={{'Host':site}}, timeout=8, allow_redirects=False)
    return response.status_code
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    print(list(pool.map(probe, {sites!r})))
"""
        request = urllib.request.Request(
            "http://" + port + "/execute",
            data=json.dumps({"command": ["python", "-c", command], "shell": False}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            request, timeout=90
        ) as r:
            result = json.load(r)
        proxy.shutdown()
        if result.get("returncode") != 0:
            raise RuntimeError(str(result)[:700])
        statuses = json.loads(result["output"])
        print(
            "Guest pointer verified. HTTP status by website:",
            dict(zip(sites, statuses, strict=True)),
        )
        if any(code < 200 or code >= 400 for code in statuses):
            raise RuntimeError("Test website unreachable")


if __name__ == "__main__":
    check(*sys.argv[1:])
