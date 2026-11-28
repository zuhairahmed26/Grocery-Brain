"""In-process HTTP smoke tests without binding a localhost socket."""

import unittest
import asyncio
import sys

import httpx

from app.main import app

if sys.platform == "win32":
    # The Proactor loop creates a socketpair that this sandbox does not permit.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


class ApiSmokeTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_root_and_auth_guard(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            root = await asyncio.wait_for(client.get("/"), timeout=5)
            health = await asyncio.wait_for(client.get("/health"), timeout=5)
            protected = await asyncio.wait_for(client.get("/api/v1/products"), timeout=5)
        self.assertEqual(root.status_code, 200)
        self.assertEqual(health.status_code, 200)
        self.assertEqual(protected.status_code, 401)


if __name__ == "__main__":
    unittest.main()
