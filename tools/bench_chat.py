"""Measure an isolated ASGI app. No external network, user data, or production load."""
import asyncio
import json
import os
import tempfile
from collections import Counter
from math import ceil
from time import perf_counter

import httpx

QUERIES = ("200gr ức gà có bao nhiêu đạm?", "100 g táo tây bao nhiêu đường?", "Chất xơ là gì?",
           "150 g ức gà có bao nhiêu đạm và đường?", "Tính tổng calo 100g cơm trắng và 150g ức gà",
           "100 g cá hồi hun khói có bao nhiêu đạm?", "200mg ức gà", "Nutri-Score là gì?")


async def scenario(app, concurrency):
    latency, retrieval = [], []
    status = Counter()

    async def guest(i):
        transport = httpx.ASGITransport(app=app, client=(f"guest-{concurrency}-{i}", 4000 + i))
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            for j in range(len(QUERIES)):
                pos = (i + j) % len(QUERIES)
                start = perf_counter()
                r = await client.post("/api/chat/stream", json={"question": QUERIES[pos]})
                latency.append(1000 * (perf_counter() - start))
                status[r.status_code] += 1
                r.raise_for_status()
                result = r.json()
                assert result["abstained"] == (pos in {5, 6}) and result["partial"] == (pos == 3)
                retrieval.append(result["retrieval_ms"])

    await asyncio.gather(*(guest(i) for i in range(concurrency)))

    def p95(series):
        return round(sorted(series)[ceil(len(series) * 0.95) - 1], 2)

    return {"concurrency": concurrency, "http": status, "p95_ms": p95(latency), "retrieval_p95_ms": p95(retrieval)}


async def main(folder):
    os.environ["NUTRILENS_DATABASE_URL"] = f"sqlite+aiosqlite:///{folder}/bench.db"
    from app.main import app

    async with app.router.lifespan_context(app):
        await app.state.schema_task
        assert app.state.schema_ready
        print(json.dumps([await scenario(app, n) for n in (10, 25)], indent=2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(main(folder))
