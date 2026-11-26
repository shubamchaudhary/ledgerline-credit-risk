"""Persist one decision per account through Upstash's Redis REST API."""

import json
import os
from urllib.request import Request, urlopen

from fastapi import HTTPException

HASH = "ledgerline:reviews:v1"


def command(*args):
    url = os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL")
    token = os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.getenv("KV_REST_API_TOKEN")
    if not url or not token:
        raise HTTPException(
            503, "Connect the Redis review store in the Vercel project settings."
        )
    request = Request(
        url,
        data=json.dumps(args).encode(),
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=8) as response:
            return json.load(response)["result"]
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(
            503, "The review store is unavailable. Please retry."
        ) from exc


def decisions():
    pairs = iter(command("HGETALL", HASH))
    return dict(zip(pairs, pairs, strict=True))


def save(account_id, decision):
    command("HSET", HASH, account_id, decision)
