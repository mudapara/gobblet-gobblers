"""COM opponent AI for Gobblet Gobblers (fast heuristic)."""

from __future__ import annotations

import random
from typing import Any

from game_logic import (
    WIN_LINES,
    get_top_piece,
    move_from_board,
    place_from_supply,
    start_move_from_board,
)

COM_PLAYER = 2

CELL_WEIGHT = {0: 28, 1: 12, 2: 28, 3: 14, 4: 55, 5: 14, 6: 28, 7: 12, 8: 28}


def _line_pressure(board: list, player: int) -> int:
    score = 0
    opponent = 2 if player == 1 else 1
    for line in WIN_LINES:
        tops = [get_top_piece(board[i]) for i in line]
        mine = sum(1 for t in tops if t and t["player"] == player)
        theirs = sum(1 for t in tops if t and t["player"] == opponent)
        if mine == 2 and theirs == 0:
            score += 140
        elif mine == 1 and theirs == 0:
            score += 30
        if theirs == 2 and mine == 0:
            score -= 180
        if mine == 1 and theirs == 1:
            score -= 20
    return score


def _gobbled_opponent(before: dict, after: dict, cell: int, player: int) -> bool:
    opponent = 2 if player == 1 else 1
    b_top = get_top_piece(before["board"][cell])
    a_top = get_top_piece(after["board"][cell])
    return bool(b_top and b_top["player"] == opponent and a_top and a_top["player"] == player)


def _fast_score(before: dict, after: dict, player: int, target_cell: int, size: int) -> float:
    opponent = 2 if player == 1 else 1
    if after.get("winner") == player:
        return 100_000
    if after.get("winner") == opponent:
        return -100_000

    score = _line_pressure(after["board"], player)
    score -= _line_pressure(after["board"], opponent) * 1.3
    if _gobbled_opponent(before, after, target_cell, player):
        score += 400
    score += CELL_WEIGHT.get(target_cell, 0)
    score += size * 20
    return score


def _collect_candidates(state: dict[str, Any], player: int) -> list[tuple[float, dict[str, Any]]]:
    candidates: list[tuple[float, dict[str, Any]]] = []
    blocked = state.get("blockedCells", [])

    for size in [3, 2, 1]:
        if state["supplies"][player][size] <= 0:
            continue
        for cell in range(9):
            if cell in blocked:
                continue
            result = place_from_supply(state, player, size, cell)
            if not result["ok"]:
                continue
            action = {"kind": "place", "size": size, "cell": cell}
            if result["state"].get("winner") == player:
                return [(100_000, action)]
            sc = _fast_score(state, result["state"], player, cell, size)
            candidates.append((sc, action))

    for from_i in range(9):
        stack = state["board"][from_i]
        if not stack or stack[-1]["player"] != player:
            continue
        piece_size = stack[-1]["size"]
        sel = start_move_from_board(state, player, from_i)
        if not sel["ok"]:
            continue
        for to_i in range(9):
            if from_i == to_i or to_i in blocked:
                continue
            mv = move_from_board(sel["state"], player, from_i, to_i)
            if not mv["ok"]:
                continue
            action = {"kind": "move", "from": from_i, "to": to_i}
            if mv["state"].get("winner") == player:
                return [(100_000, action)]
            sc = _fast_score(state, mv["state"], player, to_i, piece_size)
            candidates.append((sc, action))

    return candidates


def choose_com_action(state: dict[str, Any], player: int = COM_PLAYER) -> dict[str, Any] | None:
    candidates = _collect_candidates(state, player)
    if not candidates:
        return None

    candidates.sort(key=lambda x: -x[0])
    best = candidates[0][0]
    top = [c for c in candidates if c[0] >= best - 60]
    return random.choice(top)[1]


def choose_random_action(state: dict[str, Any], player: int = COM_PLAYER) -> dict[str, Any] | None:
    candidates = _collect_candidates(state, player)
    if not candidates:
        return None
    return random.choice(candidates)[1]
