"""Gobblet Gobblers web server (Python)."""

from __future__ import annotations

import asyncio
import json
import os
import random
import secrets
import socket
import webbrowser
from pathlib import Path

from aiohttp import web

from com_ai import COM_PLAYER, choose_com_action, choose_random_action
from game_logic import (
    cancel_move_selection,
    create_game_state,
    generate_room_code,
    move_from_board,
    place_from_supply,
    resolve_first_player,
    start_move_from_board,
    undo_opponent_move,
    use_item,
)

PORT = int(os.environ.get("PORT", 3000))
PUBLIC_DIR = Path(__file__).parent / "public"

rooms: dict[str, dict] = {}


class Client:
    def __init__(self, ws: web.WebSocketResponse):
        self.ws = ws
        self.id = secrets.token_hex(4)
        self.room_code: str | None = None
        self.player_num: int | None = None

    @property
    def connected(self) -> bool:
        return not self.ws.closed


def get_public_room_state(room: dict, for_player: int) -> dict:
    solo = bool(room.get("solo"))
    return {
        "code": room["code"],
        "status": room["status"],
        "yourPlayer": for_player,
        "solo": solo,
        "opponentConnected": solo or bool(room.get("host") and room.get("guest")),
        "game": room.get("game"),
        "settings": room.get("settings", {}),
        "players": {
            1: {"connected": bool(room.get("host"))},
            2: {"connected": solo or bool(room.get("guest"))},
        },
    }


async def send_json(ws: web.WebSocketResponse, data: dict) -> None:
    if not ws.closed:
        await ws.send_str(json.dumps(data, ensure_ascii=False))


async def broadcast_room(room: dict, msg_type: str, extra: dict | None = None) -> None:
    extra = extra or {}
    for key in ("host", "guest"):
        client: Client | None = room.get(key)
        if client and client.connected:
            payload = {"type": msg_type, **get_public_room_state(room, client.player_num), **extra}
            await send_json(client.ws, payload)


def start_game(room: dict) -> None:
    settings = room.get("settings", {})
    first = resolve_first_player(settings.get("firstPlayer", "random"), host_is_player=1)
    accident = bool(settings.get("accidentMode", False))
    room["game"] = create_game_state(first_player=first, accident_mode=accident)
    room["status"] = "playing"


def handle_game_action(room: dict, player: int, action: dict) -> dict:
    if not room.get("game") or room["status"] != "playing":
        return {"ok": False, "error": "ゲームが開始されていません"}

    kind = action.get("kind")
    if kind == "place":
        result = place_from_supply(room["game"], player, action["size"], action["cell"])
    elif kind == "selectMove":
        result = start_move_from_board(room["game"], player, action["cell"])
    elif kind == "cancelMove":
        result = cancel_move_selection(room["game"], player)
    elif kind == "move":
        result = move_from_board(room["game"], player, action["from"], action["to"])
    elif kind == "useItem":
        result = use_item(room["game"], player, action["item"], action["cell"])
    elif kind == "undo":
        result = undo_opponent_move(room["game"], player)
    else:
        return {"ok": False, "error": "不明な操作です"}

    if result["ok"]:
        room["game"] = result["state"]
        if room["game"]["winner"]:
            room["status"] = "finished"
    return result


async def schedule_com_move(room: dict) -> None:
    if not room.get("solo"):
        return
    game = room.get("game")
    if not game or game.get("winner") or room.get("status") != "playing":
        return
    if game.get("currentPlayer") != COM_PLAYER:
        return

    await asyncio.sleep(0.5 + random.random() * 0.5)

    if room.get("game") is not game or room.get("status") != "playing":
        return
    if game.get("currentPlayer") != COM_PLAYER or game.get("winner"):
        return

    try:
        action = await asyncio.wait_for(
            asyncio.to_thread(choose_com_action, game, COM_PLAYER),
            timeout=2.5,
        )
    except asyncio.TimeoutError:
        action = await asyncio.to_thread(choose_random_action, game, COM_PLAYER)

    if not action:
        return

    result = handle_game_action(room, COM_PLAYER, action)
    if result["ok"]:
        await broadcast_room(room, "gameUpdate")
        await schedule_com_move(room)


async def after_human_action(room: dict) -> None:
    await broadcast_room(room, "gameUpdate")
    await schedule_com_move(room)


async def after_game_start(room: dict) -> None:
    await broadcast_room(room, "gameStart")
    await schedule_com_move(room)


async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    client = Client(ws)

    async for raw in ws:
        if raw.type != web.WSMsgType.TEXT:
            continue
        try:
            msg = json.loads(raw.data)
        except json.JSONDecodeError:
            await send_json(ws, {"type": "error", "message": "不正なメッセージです"})
            continue

        msg_type = msg.get("type")

        if msg_type == "createRoom":
            if client.room_code:
                continue
            settings = msg.get("settings", {})
            code = generate_room_code(set(rooms.keys()))
            room = {
                "code": code,
                "host": client,
                "guest": None,
                "solo": False,
                "game": None,
                "status": "waiting",
                "settings": {
                    "firstPlayer": settings.get("firstPlayer", "random"),
                    "accidentMode": bool(settings.get("accidentMode", False)),
                },
            }
            rooms[code] = room
            client.room_code = code
            client.player_num = 1
            await send_json(ws, {"type": "roomCreated", **get_public_room_state(room, 1)})

        elif msg_type == "startSolo":
            if client.room_code:
                await send_json(ws, {"type": "error", "message": "一度ページを再読み込みしてください"})
                continue
            settings = msg.get("settings", {})
            code = generate_room_code(set(rooms.keys()))
            room = {
                "code": code,
                "host": client,
                "guest": None,
                "solo": True,
                "game": None,
                "status": "waiting",
                "settings": {
                    "firstPlayer": settings.get("firstPlayer", "random"),
                    "accidentMode": bool(settings.get("accidentMode", False)),
                },
            }
            rooms[code] = room
            client.room_code = code
            client.player_num = 1
            start_game(room)
            await after_game_start(room)

        elif msg_type == "updateSettings":
            room = rooms.get(client.room_code or "")
            if not room or room.get("host") is not client or room["status"] != "waiting":
                continue
            settings = msg.get("settings", {})
            room["settings"]["firstPlayer"] = settings.get("firstPlayer", room["settings"]["firstPlayer"])
            room["settings"]["accidentMode"] = bool(settings.get("accidentMode", room["settings"]["accidentMode"]))
            await send_json(ws, {"type": "settingsUpdated", **get_public_room_state(room, 1)})

        elif msg_type == "joinRoom":
            code = (msg.get("code") or "").upper().strip()
            room = rooms.get(code)
            if not room:
                await send_json(ws, {"type": "error", "message": "ルームが見つかりません"})
                continue
            if room.get("guest") or room.get("solo"):
                await send_json(ws, {"type": "error", "message": "ルームは満員です"})
                continue
            room["guest"] = client
            client.room_code = code
            client.player_num = 2
            start_game(room)
            await broadcast_room(room, "gameStart")

        elif msg_type == "gameAction":
            room = rooms.get(client.room_code or "")
            if not room:
                await send_json(ws, {"type": "error", "message": "ルームが見つかりません"})
                continue
            result = handle_game_action(room, client.player_num, msg.get("action", {}))
            if result["ok"]:
                if room.get("solo"):
                    await after_human_action(room)
                else:
                    await broadcast_room(room, "gameUpdate")
            else:
                await send_json(ws, {"type": "error", "message": result["error"]})

        elif msg_type == "rematch":
            room = rooms.get(client.room_code or "")
            if room and room["status"] == "finished":
                start_game(room)
                if room.get("solo"):
                    await after_game_start(room)
                else:
                    await broadcast_room(room, "gameStart")

        elif msg_type == "leaveRoom":
            code = client.room_code
            if not code:
                continue
            room = rooms.get(code)
            if room:
                if room.get("host") is client:
                    room["host"] = None
                if room.get("guest") is client:
                    room["guest"] = None
                if room.get("solo") or (not room.get("host") and not room.get("guest")):
                    rooms.pop(code, None)
            client.room_code = None
            client.player_num = None
            await send_json(ws, {"type": "leftRoom"})

        else:
            await send_json(ws, {"type": "error", "message": "不明なリクエストです"})

    if client.room_code:
        room = rooms.get(client.room_code)
        if room:
            if room.get("host") is client:
                room["host"] = None
            if room.get("guest") is client:
                room["guest"] = None
            if not room.get("solo"):
                other = None
                for key in ("host", "guest"):
                    c = room.get(key)
                    if c and c.connected:
                        other = c
                        break
                if other:
                    await send_json(other.ws, {"type": "opponentLeft", "message": "相手が切断しました"})
            if not room.get("host") and not room.get("guest"):
                rooms.pop(client.room_code, None)

    return ws


def create_app() -> web.Application:
    app = web.Application()

    async def index(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(PUBLIC_DIR / "index.html")

    app.router.add_get("/ws", websocket_handler)
    app.router.add_get("/", index)
    app.router.add_static("/", PUBLIC_DIR, show_index=False)
    return app


def get_lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return None


def main() -> None:
    lan_ip = get_lan_ip()
    public_url = os.environ.get("RENDER_EXTERNAL_URL", "")

    print("ゴブレットゴブラーズ サーバー起動中...")
    if public_url:
        print(f"公開URL:        {public_url}")
    else:
        print(f"このPCから:     http://localhost:{PORT}")
        if lan_ip:
            print(f"同じWi-Fi内:    http://{lan_ip}:{PORT}")
    print("終了するには Ctrl+C を押してください")

    if not public_url and PORT == 3000:
        webbrowser.open(f"http://localhost:{PORT}")

    web.run_app(create_app(), host="0.0.0.0", port=PORT, print=None)


if __name__ == "__main__":
    main()
