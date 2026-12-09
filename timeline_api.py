"""LAN Agent access to open browser timelines. No task submission."""
import asyncio
import json
from itertools import count
import time
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web, WSMsgType
import folder_paths
from server import PromptServer

from . import segments, timeline

routes = PromptServer.instance.routes
live = {}
editor_numbers = count(1)
# A browser starts at revision 0 on every reload. Give each observed change a
# process-wide version so an old patch cannot land on a newly opened tab.
versions = count(time.time_ns() // 1000)
BASE = "/tela_bridge/timeline"


def inputs():
    return Path(folder_paths.get_input_directory()).resolve()


def files():
    root = inputs()
    items = {k: [] for k in segments.EXT}
    for p in root.rglob("*"):
        for kind, ext in segments.EXT.items():
            if p.suffix.lower() in ext:
                name = p.relative_to(root).as_posix()
                try:
                    segments.resolve(root, name, kind)
                except (OSError, ValueError):
                    continue
                items[kind].append(name)
    for values in items.values():
        values.sort(key=str.casefold)
    return items


@routes.get(BASE + "/files")
async def library(request):
    return web.json_response(await asyncio.to_thread(files))


def edit(d, changes):
    d = segments.parse(json.dumps(d, ensure_ascii=False, allow_nan=False))
    if not isinstance(d.get("scenes"), list) or not all(isinstance(r,dict) for r in d["scenes"]):
        raise ValueError("分段数据无效")
    updated = segments.patch(d, changes)
    p = segments.inspect_data(updated, inputs())
    return {"data":updated, "timing":p}


def error(message, status=400):
    return web.json_response({"error":str(message)}, status=status, headers={"Cache-Control":"no-store"})


@routes.post(BASE + "/preview")
async def preview_timing(request):
    try:
        return web.json_response(timeline.layout(await request.json()))
    except (ValueError, TypeError) as exc:
        return error(exc)


@routes.post(BASE + "/edit")
async def offline(request):
    try:
        body = await request.json()
        if not isinstance(body, dict) or set(body)-{"data","patch"}:
            return error("需要 data 和可选的 patch")
        return web.json_response(await asyncio.to_thread(edit,body.get("data"),body.get("patch",{})))
    except (ValueError, TypeError, OSError, RecursionError) as e:
        return error(e)


class Editor:
    def __init__(self, ws):
        self.ws = ws
        self.lock = asyncio.Lock()
        self.pending = {}
        self.ids = count(1)
        self.browser_revision = None

    def version(self, revision):
        if type(revision) is not int:
            raise ValueError("浏览器返回了无效版本")
        if self.browser_revision != revision:
            self.browser_revision = revision
            self.revision = next(versions)
        return self.revision

    async def ask(self, op, **fields):
        key = str(next(self.ids))
        future = self.pending[key] = asyncio.get_running_loop().create_future()
        try:
            await self.ws.send_json(dict(id=key, op=op, **fields))
            return await asyncio.wait_for(future, timeout=6)
        finally:
            self.pending.pop(key,None)


@routes.get(BASE + "/connect")
async def connect(request):
    origin = urlsplit(request.headers.get("Origin",""))
    if origin.scheme not in ("http","https") or origin.netloc.lower() != request.host.lower():
        return error("请从当前 ComfyUI 界面开启连接",403)
    if len(live) >= 32:
        return error("活动编辑器过多",429)
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=16<<20)
    await ws.prepare(request)
    number = next(editor_numbers)
    client = live[number] = Editor(ws)
    try:
        await ws.send_json({"editor":number})
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                break
            result = msg.json()
            if not isinstance(result,dict) or not isinstance(result.get("id"),str):
                break
            future = client.pending.get(result["id"])
            if future and not future.done():
                future.set_result(result)
    except (ValueError, ConnectionError):
        pass
    finally:
        live.pop(number,None)
        for future in client.pending.values():
            if not future.done():
                future.set_exception(ConnectionError())
        await ws.close()
    return ws


def cross_site_page(request):
    """No peer IP or credentials required. Keep unrelated web pages out."""
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        return True
    origin = request.headers.get("Origin")
    return origin is not None and origin.lower() != f"{request.scheme}://{request.host}".lower()


@routes.get(BASE + "/editors")
async def editors(request):
    if cross_site_page(request):
        return error("请使用 Agent 客户端或同源 ComfyUI 页面", 403)
    return web.json_response({"editors": list(live)}, headers={"Cache-Control":"no-store"})


@routes.get(BASE + "/live")
@routes.patch(BASE + "/live")
async def current(request):
    if cross_site_page(request):
        return error("请使用 Agent 客户端或同源 ComfyUI 页面", 403)
    selected = request.query.get("editor")
    if selected is not None:
        if not selected.isascii() or not selected.isdecimal() or len(selected) > 12:
            return error("editor 应为时间轴上显示的编号")
        number = int(selected)
    elif len(live) > 1:
        return error(f"检测到多个时间轴 {list(live)}，请用 --editor 指定目标编号", 409)
    else:
        number = next(iter(live), None)
    client = live.get(number)
    if not client:
        return error("目标时间轴未连接，请在 ComfyUI 打开 Tela-H3 并检查 Agent 状态", 404)
    try:
        body = await request.json() if request.method=="PATCH" else None
        async with client.lock:
            snap = await client.ask("read")
            if snap.get("error"):
                return error(snap["error"],409)
            result = dict(editor=number, node=snap["node"], revision=client.version(snap["revision"]), data=snap["data"])
            if request.method=="PATCH":
                if not isinstance(body,dict) or set(body)!={"revision","patch"} or type(body["revision"]) is not int:
                    return error("PATCH 需要 revision 和 patch")
                if body["revision"] != result["revision"]:
                    return error("内容已改变，请重新读取",409)
                updated = await asyncio.to_thread(edit,snap["data"],body["patch"])
                ack = await client.ask("apply", revision=snap["revision"], data=updated["data"])
                if ack.get("error"):
                    return error(ack["error"],409)
                result.update(updated, revision=client.version(ack["revision"]))
            return web.json_response(result,headers={"Cache-Control":"no-store"})
    except (ConnectionError, asyncio.TimeoutError):
        return error("浏览器已断开或未响应，请重新读取确认状态",504)
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as e:
        return error(e)
