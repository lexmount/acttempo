"""Allow a single host-only Tart guest to load public macOSWorld resources over TLS."""

import ipaddress
import select
import socket
import socketserver
import subprocess
import threading
from contextlib import contextmanager

HOSTS = frozenset(
    {
        "img.shields.io",
        "support.apple.com",
        "help.apple.com",
        "www.apple.com",
        "neurips.cc",
        "github.com",
        "github.githubassets.com",
        "avatars.githubusercontent.com",
        "www.google.com",
        "www.gstatic.com",
        "www.bing.com",
        "duckduckgo.com",
    }
)


FEEDS = frozenset(
    {
        "stocks-data-service.apple.com",
        "stocks-sparkline.apple.com",
        "stocks.apple.com",
        "stocks-edge.apple.com",
        "bag.itunes.apple.com",
        "dispatcher.is.autonavi.com",
        "gspe35-ssl.ls.apple.com",
        "gsp64-ssl.ls.apple.com",
        "api.smoot.apple.cn",
        "weather-data.apple.com",
        "weatherkit.apple.com",
        "weather-map.apple.com",
    }
)


def destination(line, hosts=HOSTS):
    method, target, protocol = line.decode("ascii").split()
    host, port = target.split(":")
    if (
        method != "CONNECT"
        or protocol not in ("HTTP/1.0", "HTTP/1.1")
        or host not in hosts
        or port != "443"
    ):
        raise ValueError("Outside the benchmark")
    ip = ipaddress.IPv4Address(socket.gethostbyname(host))
    if not ip.is_global or ip.is_multicast:
        raise ValueError("Non-public destination")
    return str(ip), 443


class Tunnel(socketserver.StreamRequestHandler):
    timeout = 12
    rbufsize = 0

    def handle(self):
        if self.client_address[0] != self.server.guest:
            return
        try:
            addr = destination(self.rfile.readline(512), self.server.hosts)
            for _ in range(40):
                if self.rfile.readline(2048) == b"\r\n":
                    break
            else:
                return
            with socket.create_connection(addr, timeout=12) as remote:
                self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                while True:
                    ready = select.select([remote, self.request], [], [], 30)[0]
                    if not ready:
                        return
                    for src in ready:
                        data = src.recv(65536)
                        if not data:
                            return
                        (self.request if src is remote else remote).sendall(data)
        except (ValueError, OSError):
            return


@contextmanager
def access(ip, ssh, env, *, feeds=False, handoff=None):
    guest = ipaddress.IPv4Address(ip)
    if guest not in ipaddress.IPv4Network("192.168.128.0/17") or guest.packed[-1] != 2:
        raise ValueError("Unexpected host-only address")
    host = str(guest - 1)
    with socketserver.ThreadingTCPServer((host, 0), Tunnel) as server:
        server.guest = ip
        server.hosts = FEEDS if feeds else HOSTS
        if handoff is not None:
            server.hosts = {
                "beec16": {"neurips.cc", "www.neurips.cc"},
                "dd6491": {"openreview.net", "api.openreview.net", "api2.openreview.net"},
                "252f44": {"tgftp.nws.noaa.gov", "aviationweather.gov"},
                "ab24c2": {
                    "bag.itunes.apple.com",
                    "init.itunes.apple.com",
                    "amp-api.music.apple.com",
                    "music.apple.com",
                    "is1-ssl.mzstatic.com",
                    "s.mzstatic.com",
                },
            }[handoff]
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            subprocess.run(
                [
                    "/bin/sh",
                    ssh,
                    f"""set -e
test -d ~/.livestage-new-guest
test "$(sysctl -n hw.model)" = VirtualMac2,1
test "$(echo "$SSH_CONNECTION"|cut -d' ' -f1,3)" = "{host} {ip}"
sudo -n networksetup -setsecurewebproxy Ethernet {host} {port}
networksetup -getsecurewebproxy Ethernet | grep -q 'Enabled: Yes'""",
                ],
                env=env,
                check=True,
                timeout=15,
            )
            yield f"{host}:{port}"
        finally:
            server.shutdown()
            thread.join()
