"""Prepare a loopback-only OSWorld web stack from the pinned upstream Compose project."""

import argparse
import json
import os
import subprocess
from pathlib import Path

PROJECT = "acttempo21"
WEB_PORT = 32768
REVISION = "60c89fe6a8ed934668619d8d26132848239eb8ee"


def render(root):
    repo = root / "v21-web"
    commit = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
    modules = subprocess.check_output(["git", "-C", repo, "submodule", "status"], text=True)
    if commit != REVISION or any(line.startswith(("-", "+", "U")) for line in modules.splitlines()):
        raise ValueError("Expected the OSWorld v2.1 web checkout with all pinned submodules")
    config = json.loads(
        subprocess.check_output(
            [
                "docker",
                "compose",
                "-p",
                PROJECT,
                "-f",
                repo / "docker-compose.yml",
                "config",
                "--format",
                "json",
            ],
            env=dict(os.environ, HOST_SUFFIX="127.0.0.1.nip.io", CADDY_SCHEME="http://"),
        )
    )
    services = config["services"]
    # The stock proxy mounts the Docker socket. Generate its static routes instead.
    services["caddy"] = dict(
        image="caddy:2-alpine",
        networks=["web"],
        ports=[f"127.0.0.1:{WEB_PORT}:80"],
        volumes=[f"{root}/Caddyfile:/etc/caddy/Caddyfile:ro"],
    )
    # Overleaf emails absolute activation URLs. They must use the guest relay port.
    for name in ("overleaf_web_admin_bootstrap", "overleaf_web_app"):
        services[name]["environment"]["OVERLEAF_SITE_URL"] = (
            f"http://overleaf.127.0.0.1.nip.io:{WEB_PORT}"
        )
    routes = []
    for name, service in sorted(services.items()):
        if name != "caddy" and service.get("ports"):
            raise ValueError(f"Unexpected exposed port in {name}")
        if service.pop("build", None):
            service["image"] = f"{PROJECT}-{name}"
        labels = service.get("labels", {})
        if "caddy" not in labels:
            continue
        host = labels["caddy"]
        if not host.startswith("http://") or not host.endswith(".127.0.0.1.nip.io"):
            raise ValueError("Expected loopback site")
        routes.append(host + " {")
        routes.extend(
            " reverse_proxy " + v for k, v in sorted(labels.items()) if k.endswith("reverse_proxy")
        )
        routes.append("}")
    return config, "\n".join(routes) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    config, routes = render(root)
    compose = root / "web-local.json"
    caddy = root / "Caddyfile"
    if args.check:
        if json.loads(compose.read_bytes()) != config or caddy.read_text() != routes:
            raise ValueError("Installed web configuration differs from the release")
    else:
        os.umask(0o077)
        compose.write_text(json.dumps(config, indent=2))
        caddy.write_text(routes)
    print(len(config["services"]), "services", routes.count("http://"), "routes")


if __name__ == "__main__":
    main()
