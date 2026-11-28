"""In-process HTTP smoke tests without binding a localhost socket."""

import unittest
import asyncio
import selectors
import sys
import time

import httpx

from app.main import app

if sys.platform == "win32":
    # The Windows sandbox blocks the socketpair accept fallback used by asyncio's
    # selector-loop wakeup pipe. These in-process ASGI tests need no signal pipe;
    # poll briefly while the synchronous FastAPI dependency runs in AnyIO's worker.
    class _PollingSelector(selectors.SelectSelector):
        def select(self, timeout=None):
            if not self._map:
                time.sleep(min(timeout or 0, 0.01))
                return []
            return super().select(timeout)

    class _InProcessSelectorLoop(asyncio.SelectorEventLoop):
        def __init__(self):
            super().__init__(selector=_PollingSelector())

        def _make_self_pipe(self):
            self._ssock = self._csock = None

        def _close_self_pipe(self):
            pass

        def _write_to_self(self):
            pass

    class _InProcessLoopPolicy(asyncio.WindowsSelectorEventLoopPolicy):
        def new_event_loop(self):
            return _InProcessSelectorLoop()

    asyncio.set_event_loop_policy(_InProcessLoopPolicy())


class ApiSmokeTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_endpoint_without_external_services(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            health = await asyncio.wait_for(client.get("/health"), timeout=5)
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})

    async def test_root_endpoint(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            root = await asyncio.wait_for(client.get("/"), timeout=5)
        self.assertEqual(root.status_code, 200)
        self.assertEqual(root.json()["name"], "GroceryBrain API")

    async def test_auth_guard_rejects_missing_token_without_supabase_call(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            protected = await asyncio.wait_for(client.get("/api/v1/products"), timeout=5)
        self.assertEqual(protected.status_code, 401)


if __name__ == "__main__":
    unittest.main()
