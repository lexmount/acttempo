"""Run the pinned evaluation backend locally. No key is sent over SSH."""

import base64
import json
import sys
import tempfile
from pathlib import Path


def evaluate(request, backend):
    options = request.get("options") or {}
    if options.keys() - {
        "temperature",
        "max_tokens",
        "max_output_tokens",
        "model",
        "image_detail",
        "reasoning_effort",
        "retry_attempts",
    }:
        raise ValueError("Unsupported evaluator options")
    retries = options.get("retry_attempts", 1)
    if type(retries) is not int or not 1 <= retries <= 3:
        raise ValueError("Invalid evaluator retry count")
    model = options.get("model", request.get("default_model", "gpt-4o"))
    if model not in {"gpt-4o", "gpt-5.2", "gpt-5.4", "gpt-4.1"}:
        raise ValueError("Unexpected evaluation model")
    if request["kind"] == "chat":
        return backend.generate_chat(request["messages"], options=options)
    if request["kind"] != "text":
        raise ValueError("Unknown evaluation call")
    with tempfile.TemporaryDirectory() as folder:
        images = []
        for i, (suffix, data) in enumerate(request["images"]):
            if suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
                raise ValueError("Invalid image format")
            path = Path(folder) / f"{i}{suffix}"
            path.write_bytes(base64.b64decode(data, validate=True))
            images.append(str(path))
        return backend.generate_text(
            request["prompt"],
            image_paths=images or None,
            options=options,
            system=request.get("system"),
            default_model=model,
            default_max_tokens=request.get("default_max_tokens", 512),
        )


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    from desktop_env.evaluators import model_client

    print(json.dumps(evaluate(json.load(sys.stdin), model_client)))
