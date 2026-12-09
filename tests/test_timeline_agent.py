"""Exercise real timeline routes without starting ComfyUI or a GPU."""
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

from aiohttp import web, ClientSession, TCPConnector
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("bridge_test")
package.__path__ = [str(ROOT)]
spec = importlib.util.spec_from_file_location("bridge_test.timeline_api", ROOT / "timeline_api.py")
api = importlib.util.module_from_spec(spec)
server = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=types.SimpleNamespace(routes=web.RouteTableDef())))
with patch.dict(sys.modules, {"bridge_test": package, "server": server,
                              "folder_paths": types.SimpleNamespace(get_input_directory=lambda: str(ROOT))}):
    spec.loader.exec_module(api)


class TimelineAgent(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = web.Application()
        app.add_routes(api.routes)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.live = api.BASE + "/live"
        self.editors = api.BASE + "/editors"

    async def asyncTearDown(self):
        await self.client.close()

    async def test_lan_agent_lists_reads_and_patches(self):
        client = api.Editor(None)
        data = json.loads(api.segments.DEFAULT)
        data["scenes"] = [{"prompt":"举杯","images":[]}, {"prompt":"放杯","images":[]}]
        client.ask = AsyncMock(side_effect=[dict(node=19,revision=7,data=data),
                                           dict(node=19,revision=7,data=data), dict(revision=8)])
        def remote(method, path):
            req = make_mocked_request(method, path, headers={"Host":"192.0.2.12:8188"})
            req.transport.get_extra_info.side_effect = {
                "peername": ("192.0.2.13", 56020), "sockname": ("192.0.2.12", 8188)}.get
            return req
        with patch.dict(api.live, {21:client}):
            listing = await api.editors(remote("GET",self.editors))
            self.assertEqual(listing.status,200)
            self.assertEqual(json.loads(listing.text)["editors"],[21])
            snap = await api.current(remote("GET",self.live))
            self.assertEqual(snap.status,200)
            version = json.loads(snap.text)["revision"]
            req = remote("PATCH",self.live+"?editor=21")
            req.json = AsyncMock(return_value={"revision":version,"patch":{"common_prompt":"暖光"}})
            result = await api.current(req)
            self.assertEqual(result.status,200,result.text)
            self.assertEqual(json.loads(result.text)["data"]["common_prompt"], "暖光")
            self.assertEqual(client.ask.await_args.kwargs["revision"],7)

    async def test_separate_tcp_addresses_end_to_end(self):
        import asyncio
        origin = str(self.client.make_url("/")).rstrip("/")
        ws = await self.client.ws_connect(api.BASE+"/connect", origin=origin)
        number = (await ws.receive_json())["editor"]
        data = json.loads(api.segments.DEFAULT)
        data["scenes"] = [{"prompt":"第一段","images":[]},{"prompt":"第二段","images":[]}]
        async def browser():
            revision = 0
            async for msg in ws:
                op = msg.json()
                if op["op"] == "apply":
                    self.assertEqual(op["revision"], revision)
                    data.update(op["data"])
                    revision += 1
                await ws.send_json(dict(id=op["id"], node=19, revision=revision, data=data))
        task = asyncio.create_task(browser())
        try:
            async with ClientSession(connector=TCPConnector(local_addr=("127.0.0.2",0))) as agent:
                listing = await agent.get(origin+self.editors)
                self.assertEqual((await listing.json())["editors"],[number])
                first = await (await agent.get(origin+self.live)).json()
                change = {"revision":first["revision"], "patch":{"scenes":{"2":{"prompt":"接住上一段动作"}}}}
                result = await agent.patch(origin+self.live,json=change)
                self.assertEqual(result.status,200)
                second = await (await agent.get(origin+self.live)).json()
                self.assertEqual(second["data"]["scenes"][1]["prompt"],"接住上一段动作")
                self.assertNotEqual(first["revision"],second["revision"])
                self.assertEqual((await agent.patch(origin+self.live,json=change)).status,409)
        finally:
            await ws.close()
            await task

    async def test_cross_site_web_pages_rejected(self):
        for headers in [{"Origin": "https://other.invalid"}, {"Origin":"null"}, {"Sec-Fetch-Site":"cross-site"}]:
            for method, endpoint in [("GET",self.live), ("PATCH",self.live), ("GET",self.editors)]:
                response = await self.client.request(method, endpoint, headers=headers)
                self.assertEqual(response.status, 403)
        response = await self.client.get(api.BASE + "/connect", headers={"Origin":"https://other.invalid"})
        self.assertEqual(response.status, 403)

    async def test_no_editor_never_falls_back_to_saved_graph(self):
        self.assertEqual((await self.client.get(self.live)).status, 404)
        self.assertEqual((await (await self.client.get(self.editors)).json())["editors"], [])

    async def test_changes_are_bound_to_editor_even_with_identical_browser_revision(self):
        import asyncio
        origin = str(self.client.make_url("/")).rstrip("/")
        async def open_tab():
            ws = await self.client.ws_connect(api.BASE + "/connect", origin=origin)
            info = await ws.receive_json()
            self.assertEqual(set(info), {"editor"})
            async def browser():
                async for msg in ws:
                    op = msg.json()
                    self.assertEqual(op["op"],"read")
                    await ws.send_json(dict(id=op["id"], node=19, revision=0, data={"count":2}))
            task = asyncio.create_task(browser())
            return ws, info["editor"], task

        first, a, t1 = await open_tab()
        snap = await (await self.client.get(self.live)).json()
        self.assertEqual(snap["editor"], a)
        self.assertEqual(snap, await (await self.client.get(self.live)).json())
        second, b, t2 = await open_tab()
        self.assertNotEqual(a,b)
        self.assertEqual((await self.client.get(self.live)).status,409)
        self.assertEqual((await self.client.patch(self.live,json={})).status,409)
        self.assertEqual((await (await self.client.get(self.editors)).json())["editors"], [a,b])
        other = await (await self.client.get(self.live+"?editor="+str(b))).json()
        self.assertNotEqual(other["revision"],snap["revision"])
        self.assertEqual((await self.client.patch(self.live+"?editor="+str(b),
                         json={"revision":snap["revision"],"patch":{}})).status,409)
        await first.close()
        await t1
        self.assertEqual((await self.client.get(self.live+"?editor="+str(a))).status,404)
        self.assertEqual((await self.client.patch(self.live,
                         json={"revision":snap["revision"],"patch":{}})).status,409)
        await second.close()
        await t2
