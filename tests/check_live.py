"""Verify the deployed app and the real Groq path. Uses two inference calls."""

import argparse
import json
from urllib.request import Request, urlopen


def check(base):
    def get(path, payload=None):
        data = json.dumps(payload).encode() if payload else None
        req = Request(
            base.rstrip("/") + path,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=90) as res:
            return json.load(res)

    if not get("/api/settings")["ask_enabled"]:
        raise RuntimeError("The hosted server has no Groq key configured.")
    data = get("/api/portfolio?dimension=loan_type")
    top = max(data["segments"], key=lambda r: r["rate"])
    reply = get(
        "/api/ask", {"question": "Which loan type has the highest default rate?"}
    )
    expected = (top["label"], top["defaults"], top["accounts"])
    actual = [(r["segment"], r["defaults"], r["accounts"]) for r in reply["rows"]]
    if actual != [expected] or "loan_accounts.csv" not in reply["source"]:
        raise RuntimeError("The live answer does not match the portfolio breakdown.")
    refusal = get(
        "/api/ask",
        {"question": "What will the central bank interest rate be next year?"},
    )
    if refusal["rows"] or "goes beyond" not in refusal["answer"]:
        raise RuntimeError("The assistant failed to decline an unsupported forecast.")
    print(
        f"Verified the live answer ({expected}), its source, and the forecast refusal."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Direct dashboard URL")
    check(parser.parse_args().url)
