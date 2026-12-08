"""Background WebSocket client linking the Tk panel to Middle Y."""
from __future__ import annotations

import asyncio
import json
import threading

from websockets.asyncio.client import connect

from tools.panel import state_model as sm


class YLink(threading.Thread):
    """Background dashboard client: one connection at a time, auto-reconnect.

    Frames are parsed on the socket thread and pushed as ``panel_model``
    dictionaries into a ``queue.Queue`` the Tk thread polls, so no Tk call ever
    happens off the main thread.
    """

    def __init__(self, uri, inbox):
        super().__init__(daemon=True)
        self.uri = uri
        self.inbox = inbox
        self._stop = threading.Event()
        self._loop = asyncio.new_event_loop()
        self._out = None
        self._ws = None
        self._ready = threading.Event()

    def run(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._main())
        self._loop.close()

    async def _main(self):
        self._out = asyncio.Queue()
        self._ready.set()
        while not self._stop.is_set():
            try:
                async with connect(self.uri, max_size=8 << 20,
                                   compression=None) as ws:
                    self._ws = ws
                    self.inbox.put({"kind": "link", "connected": True,
                                    "detail": self.uri})
                    await ws.send(json.dumps(sm.hello_payload()))
                    tasks = {asyncio.create_task(self._read(ws)),
                             asyncio.create_task(self._write(ws))}
                    done, pending = await asyncio.wait(
                        tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in pending:
                        task.cancel()
                    for task in done:
                        try:
                            task.result()
                        except (asyncio.CancelledError, Exception):
                            pass
            except Exception as exc:
                self.inbox.put({"kind": "link", "connected": False,
                                "detail": f"{type(exc).__name__}: {exc}"})
            finally:
                self._ws = None
            if self._stop.is_set():
                break
            await asyncio.sleep(2.0)
        self.inbox.put({"kind": "link", "connected": False, "detail": "closed"})

    async def _read(self, ws):
        async for raw in ws:
            item = sm.parse_message(raw)
            if item is not None:
                self.inbox.put(item)

    async def _write(self, ws):
        while not self._stop.is_set():
            payload = await self._out.get()
            if payload is None:
                return
            await ws.send(json.dumps(payload))

    def send(self, payload):
        if not self._ready.wait(1.0) or self._out is None:
            return False
        self._loop.call_soon_threadsafe(self._out.put_nowait, dict(payload))
        return True

    def close(self):
        self._stop.set()
        if self._out is not None:
            try:
                self._loop.call_soon_threadsafe(self._out.put_nowait, None)
            except RuntimeError:
                pass
        ws = self._ws
        if ws is not None:
            try:
                self._loop.call_soon_threadsafe(
                    lambda: asyncio.ensure_future(ws.close()))
            except RuntimeError:
                pass
