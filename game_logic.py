"""Gobblet Gobblers game rules."""

from __future__ import annotations

import copy
import random
import time
from typing import Any

WIN_LINES = [
    [0, 1, 2], [3, 4, 5], [6, 7, 8],
    [0, 3, 6], [1, 4, 7], [2, 5, 8],
    [0, 4, 8], [2, 4, 6],
]

NEIGHBORS = {
    0: [1, 3], 1: [0, 2, 4], 2: [1, 5],
    3: [0, 4, 6], 4: [1, 3, 5, 7], 5: [2, 4, 8],
    6: [3, 7], 7: [6, 4, 8], 8: [5, 7],
}

SLOW_TURN_MS = 18_000
ITEM_GIFT_MS = 50_000


def create_empty_board() -> list[list[dict[str, int]]]:
    return [[] for _ in range(9)]


def create_supply() -> dict[int, int]:
    return {1: 2, 2: 2, 3: 2}


def resolve_first_player(setting: str | int, host_is_player: int = 1) -> int:
    if setting == "random":
        return random.choice([1, 2])
    if setting in (1, 2, "1", "2"):
        return int(setting)
    if setting == "host":
        return host_is_player
    if setting == "guest":
        return 2 if host_is_player == 1 else 1
    return random.choice([1, 2])


def create_game_state(
    first_player: int = 1,
    accident_mode: bool = False,
) -> dict[str, Any]:
    now = int(time.time() * 1000)
    return {
        "board": create_empty_board(),
        "supplies": {1: create_supply(), 2: create_supply()},
        "currentPlayer": first_player,
        "winner": None,
        "winLine": None,
        "mustMoveFrom": None,
        "lastMove": None,
        "accidentMode": accident_mode,
        "playTimeMs": {1: 0, 2: 0},
        "turnStartedAt": now,
        "items": {1: [], 2: []},
        "blockedCells": [],
        "lastAccident": None,
        "lastTurnMs": 0,
        "history": [],
    }


def deep_clone_board(board: list[list[dict[str, int]]]) -> list[list[dict[str, int]]]:
    return [[{"player": p["player"], "size": p["size"]} for p in cell] for cell in board]


def get_top_piece(cell: list[dict[str, int]]) -> dict[str, int] | None:
    return cell[-1] if cell else None


def can_place_on(cell: list[dict[str, int]], size: int) -> bool:
    if not cell:
        return True
    top = get_top_piece(cell)
    assert top is not None
    return top["size"] < size


def check_winner(board: list[list[dict[str, int]]]) -> tuple[int | None, list[int] | None]:
    for line in WIN_LINES:
        tops = [get_top_piece(board[i]) for i in line]
        if all(tops) and all(t["player"] == tops[0]["player"] for t in tops):
            return tops[0]["player"], line
    return None, None


def clone_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "board": deep_clone_board(state["board"]),
        "supplies": {1: dict(state["supplies"][1]), 2: dict(state["supplies"][2])},
        "currentPlayer": state["currentPlayer"],
        "winner": state["winner"],
        "winLine": list(state["winLine"]) if state["winLine"] else None,
        "mustMoveFrom": state["mustMoveFrom"],
        "lastMove": dict(state["lastMove"]) if state["lastMove"] else None,
        "accidentMode": state.get("accidentMode", False),
        "playTimeMs": dict(state.get("playTimeMs", {1: 0, 2: 0})),
        "turnStartedAt": state.get("turnStartedAt", int(time.time() * 1000)),
        "items": {1: list(state.get("items", {1: [], 2: []})[1]),
                  2: list(state.get("items", {1: [], 2: []})[2])},
        "blockedCells": list(state.get("blockedCells", [])),
        "lastAccident": dict(state["lastAccident"]) if state.get("lastAccident") else None,
        "lastTurnMs": state.get("lastTurnMs", 0),
        "history": [dict(entry) for entry in state.get("history", [])],
    }


def push_history(state: dict[str, Any], before: dict[str, Any], mover: int) -> None:
    history = state.setdefault("history", [])
    history.append({"snapshot": clone_state(before), "mover": mover})


def undo_opponent_move(state: dict[str, Any], player: int) -> dict[str, Any]:
    if state["winner"]:
        return {"ok": False, "error": "ゲームは終了しています"}
    if state["currentPlayer"] != player:
        return {"ok": False, "error": "あなたの番でのみ使えます"}
    if state["mustMoveFrom"] is not None:
        return {"ok": False, "error": "コマ選択をやめてから使ってください"}

    history = state.get("history", [])
    if not history:
        return {"ok": False, "error": "戻せる手がありません"}

    last = history[-1]
    opponent = 2 if player == 1 else 1
    if last["mover"] != opponent:
        return {"ok": False, "error": "相手の直前の手のみ戻せます"}

    restored = clone_state(last["snapshot"])
    restored["turnStartedAt"] = int(time.time() * 1000)
    restored["lastAccident"] = None
    restored["lastMove"] = None
    restored["mustMoveFrom"] = None
    return {"ok": True, "state": restored}


def add_turn_time(state: dict[str, Any], player: int) -> int:
    now = int(time.time() * 1000)
    elapsed = max(0, now - state.get("turnStartedAt", now))
    state["playTimeMs"][player] = state["playTimeMs"].get(player, 0) + elapsed
    state["lastTurnMs"] = elapsed
    state["turnStartedAt"] = now
    return elapsed


def finish_turn(state: dict[str, Any], player: int) -> dict[str, Any]:
    add_turn_time(state, player)
    state["blockedCells"] = []
    winner, win_line = check_winner(state["board"])
    state["winner"] = winner
    state["winLine"] = win_line
    if not winner:
        state["currentPlayer"] = 2 if player == 1 else 1
        state["mustMoveFrom"] = None
    return state


def place_from_supply(state: dict[str, Any], player: int, size: int, cell_index: int) -> dict[str, Any]:
    if state["winner"]:
        return {"ok": False, "error": "ゲームは終了しています"}
    if state["currentPlayer"] != player:
        return {"ok": False, "error": "あなたの番ではありません"}
    if state["mustMoveFrom"] is not None:
        return {"ok": False, "error": "ボード上のコマを動かすか、キャンセルしてください"}
    if cell_index in state.get("blockedCells", []):
        return {"ok": False, "error": "岩で塞がれています"}
    if state["supplies"][player][size] <= 0:
        return {"ok": False, "error": "そのサイズのコマはありません"}
    if not can_place_on(state["board"][cell_index], size):
        return {"ok": False, "error": "ここには置けません"}

    before = clone_state(state)
    next_state = clone_state(state)
    next_state["board"][cell_index].append({"player": player, "size": size})
    next_state["supplies"][player][size] -= 1
    next_state["lastMove"] = {"type": "place", "player": player, "size": size, "from": None, "to": cell_index}
    finish_turn(next_state, player)
    if next_state.get("accidentMode") and not next_state["winner"]:
        maybe_trigger_accident(next_state, player)
    push_history(next_state, before, player)
    return {"ok": True, "state": next_state}


def start_move_from_board(state: dict[str, Any], player: int, cell_index: int) -> dict[str, Any]:
    if state["winner"]:
        return {"ok": False, "error": "ゲームは終了しています"}
    if state["currentPlayer"] != player:
        return {"ok": False, "error": "あなたの番ではありません"}
    if cell_index in state.get("blockedCells", []):
        return {"ok": False, "error": "岩で塞がれています"}

    cell = state["board"][cell_index]
    if not cell:
        return {"ok": False, "error": "コマがありません"}

    top = cell[-1]
    if top["player"] != player:
        return {"ok": False, "error": "相手のコマは動かせません"}

    next_state = clone_state(state)
    next_state["mustMoveFrom"] = cell_index
    return {"ok": True, "state": next_state}


def cancel_move_selection(state: dict[str, Any], player: int) -> dict[str, Any]:
    if state["currentPlayer"] != player:
        return {"ok": False, "error": "あなたの番ではありません"}
    if state["mustMoveFrom"] is None:
        return {"ok": True, "state": state}

    next_state = clone_state(state)
    next_state["mustMoveFrom"] = None
    return {"ok": True, "state": next_state}


def move_from_board(state: dict[str, Any], player: int, from_index: int, to_index: int) -> dict[str, Any]:
    if state["winner"]:
        return {"ok": False, "error": "ゲームは終了しています"}
    if state["currentPlayer"] != player:
        return {"ok": False, "error": "あなたの番ではありません"}
    if state["mustMoveFrom"] is None:
        return {"ok": False, "error": "先に動かすコマを選んでください"}
    if state["mustMoveFrom"] != from_index:
        return {"ok": False, "error": "選んだコマを動かしてください"}
    if from_index == to_index:
        return {"ok": False, "error": "別のマスに動かしてください"}
    if to_index in state.get("blockedCells", []):
        return {"ok": False, "error": "岩で塞がれています"}

    from_cell = state["board"][from_index]
    piece = from_cell[-1]
    if piece["player"] != player:
        return {"ok": False, "error": "自分のコマを動かしてください"}
    if not can_place_on(state["board"][to_index], piece["size"]):
        return {"ok": False, "error": "ここには置けません"}

    before = clone_state(state)
    next_state = clone_state(state)
    next_state["board"][from_index].pop()
    next_state["board"][to_index].append(piece)
    next_state["mustMoveFrom"] = None
    next_state["lastMove"] = {
        "type": "move", "player": player, "size": piece["size"],
        "from": from_index, "to": to_index,
    }
    finish_turn(next_state, player)
    if next_state.get("accidentMode") and not next_state["winner"]:
        maybe_trigger_accident(next_state, player)
    push_history(next_state, before, player)
    return {"ok": True, "state": next_state}


def use_item(state: dict[str, Any], player: int, item_type: str, cell_index: int) -> dict[str, Any]:
    if state["winner"]:
        return {"ok": False, "error": "ゲームは終了しています"}
    if state["currentPlayer"] != player:
        return {"ok": False, "error": "あなたの番ではありません"}
    if item_type not in state["items"][player]:
        return {"ok": False, "error": "アイテムを持っていません"}

    cell = state["board"][cell_index]
    if not cell:
        return {"ok": False, "error": "コマがありません"}

    next_state = clone_state(state)
    cell = next_state["board"][cell_index]
    top = cell[-1]

    if item_type == "grow":
        if top["player"] != player:
            return {"ok": False, "error": "自分のコマに使ってください"}
        if top["size"] >= 3:
            return {"ok": False, "error": "これ以上大きくできません"}
        top["size"] += 1
    elif item_type == "shrink":
        if top["player"] == player:
            return {"ok": False, "error": "相手のコマに使ってください"}
        if top["size"] <= 1:
            return {"ok": False, "error": "これ以上小さくできません"}
        top["size"] -= 1
    elif item_type == "shield":
        return {"ok": False, "error": "シールドは自動で発動します"}
    else:
        return {"ok": False, "error": "不明なアイテムです"}

    next_state["items"][player].remove(item_type)
    next_state["lastMove"] = {"type": "item", "player": player, "item": item_type, "cell": cell_index}
    winner, win_line = check_winner(next_state["board"])
    next_state["winner"] = winner
    next_state["winLine"] = win_line
    return {"ok": True, "state": next_state}


def maybe_trigger_accident(state: dict[str, Any], player: int) -> None:
    elapsed = state.get("lastTurnMs", 0)
    if "shield" in state["items"][player]:
        state["items"][player].remove("shield")
        state["lastAccident"] = {
            "type": "shield",
            "message": "シールドでアクシデントを防いだ！",
            "player": player,
        }
        return

    if elapsed >= SLOW_TURN_MS:
        accidents = ["rock", "wind", "gift"]
        weights = [3, 2, 2]
        if elapsed >= SLOW_TURN_MS * 2:
            weights = [4, 3, 3]
        accident = random.choices(accidents, weights=weights, k=1)[0]
        _apply_accident(state, player, accident)
        return

    times = state["playTimeMs"]
    slower = 1 if times.get(1, 0) > times.get(2, 0) else 2
    diff = abs(times.get(1, 0) - times.get(2, 0))
    if diff >= ITEM_GIFT_MS and random.random() < 0.35:
        gift = random.choice(["grow", "shrink", "shield"])
        state["items"][slower].append(gift)
        names = {"grow": "巨大化のきのこ", "shrink": "ちっちゃいハンマー", "shield": "バリアの盾"}
        state["lastAccident"] = {
            "type": "gift",
            "message": f"時間差ボーナス！{names[gift]}をゲット！",
            "player": slower,
            "item": gift,
        }


def _apply_accident(state: dict[str, Any], player: int, accident: str) -> None:
    if accident == "rock":
        occupied = [i for i in range(9) if state["board"][i]]
        if occupied:
            cell = random.choice(occupied)
            removed = state["board"][cell].pop()
            state["blockedCells"] = [cell]
            state["lastAccident"] = {
                "type": "rock",
                "cell": cell,
                "message": "岩が降ってきた！コマが吹き飛んだ！",
                "player": player,
                "removed": removed,
            }
        else:
            cell = random.randint(0, 8)
            state["blockedCells"] = [cell]
            state["lastAccident"] = {
                "type": "rock",
                "cell": cell,
                "message": "岩がマスを塞いだ！",
                "player": player,
            }
    elif accident == "wind":
        movable = [i for i in range(9) if state["board"][i]]
        if movable:
            src = random.choice(movable)
            piece = state["board"][src][-1]
            neighbors = [n for n in NEIGHBORS[src]
                         if can_place_on(state["board"][n], piece["size"])
                         and n not in state.get("blockedCells", [])]
            if neighbors:
                dst = random.choice(neighbors)
                state["board"][src].pop()
                state["board"][dst].append(piece)
                state["lastAccident"] = {
                    "type": "wind",
                    "from": src,
                    "to": dst,
                    "message": "突風でコマが吹き飛ばされた！",
                    "player": player,
                }
                winner, win_line = check_winner(state["board"])
                state["winner"] = winner
                state["winLine"] = win_line
    elif accident == "gift":
        gift = random.choice(["grow", "shrink", "shield"])
        state["items"][player].append(gift)
        names = {"grow": "巨大化のきのこ", "shrink": "ちっちゃいハンマー", "shield": "バリアの盾"}
        state["lastAccident"] = {
            "type": "gift",
            "message": f"長考ボーナス？ {names[gift]}をゲット！",
            "player": player,
            "item": gift,
        }


def generate_room_code(existing: set[str]) -> str:
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        code = "".join(random.choice(chars) for _ in range(6))
        if code not in existing:
            return code
