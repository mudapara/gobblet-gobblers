const $ = (sel) => document.querySelector(sel);

const lobby = $('#lobby');
const gameScreen = $('#game');
const waitingRoom = $('#waiting-room');
const lobbyError = $('#lobby-error');
const displayRoomCode = $('#display-room-code');
const boardEl = $('#board');
const supplyEl = $('#supply');
const turnIndicator = $('#turn-indicator');
const supplyLabel = $('#supply-label');
const gameMessage = $('#game-message');
const btnCancelMove = $('#btn-cancel-move');
const btnUndo = $('#btn-undo');
const btnRematch = $('#btn-rematch');
const btnClearPhoto = $('#btn-clear-photo');
const boardPhotoInput = $('#board-photo-input');
const toastEl = $('#toast');
const accidentBanner = $('#accident-banner');
const accidentFx = $('#accident-fx');
const itemsArea = $('#items-area');
const itemsEl = $('#items');

let ws = null;
let myPlayer = null;
let roomCode = null;
let gameState = null;
let roomSettings = {};
let selectedSupplySize = null;
let selectedItem = null;
let reconnectTimer = null;
let timerInterval = null;
let lastAccidentId = null;

let isSolo = false;

const PLAYER_NAMES = { 1: 'ブルー', 2: 'オレンジ' };
const COM_NAME = '🤖 COM';
const PLAYER_COLORS = { 1: 'blue', 2: 'orange' };
const ITEM_LABELS = {
  grow: '🍄 巨大化',
  shrink: '🔨 縮小',
  shield: '🛡️ シールド',
};

const BOARD_PHOTO_KEY = 'gobblet-board-photo';

function loadBoardPhoto() {
  const data = localStorage.getItem(BOARD_PHOTO_KEY);
  if (data) applyBoardPhoto(data);
}

function applyBoardPhoto(dataUrl) {
  boardEl.classList.add('has-photo');
  boardEl.style.backgroundImage = `url(${dataUrl})`;
  btnClearPhoto.classList.remove('hidden');
}

function clearBoardPhoto() {
  localStorage.removeItem(BOARD_PHOTO_KEY);
  boardEl.classList.remove('has-photo');
  boardEl.style.backgroundImage = '';
  btnClearPhoto.classList.add('hidden');
  boardPhotoInput.value = '';
}

function canUndo() {
  if (!gameState || gameState.winner) return false;
  if (gameState.currentPlayer !== myPlayer) return false;
  if (gameState.mustMoveFrom !== null) return false;
  const history = gameState.history || [];
  if (!history.length) return false;
  const opponent = myPlayer === 1 ? 2 : 1;
  return history[history.length - 1].mover === opponent;
}

function connect() {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${protocol}//${location.host}/ws`);

  ws.onopen = () => {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  };

  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    handleMessage(msg);
  };

  ws.onclose = () => {
    showToast('接続が切れました。再接続中…');
    reconnectTimer = setTimeout(connect, 2000);
  };

  ws.onerror = () => {};
}

function send(data) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(data));
  }
}

function getSettings() {
  const firstPlayer = document.querySelector('input[name="firstPlayer"]:checked')?.value || 'random';
  const accidentMode = $('#accident-mode')?.checked || false;
  return { firstPlayer, accidentMode };
}

function getWaitingSettings() {
  const firstPlayer = document.querySelector('input[name="waitFirst"]:checked')?.value || 'random';
  const accidentMode = $('#waiting-accident')?.checked || false;
  return { firstPlayer, accidentMode };
}

function handleMessage(msg) {
  switch (msg.type) {
    case 'roomCreated':
      roomCode = msg.code;
      myPlayer = msg.yourPlayer;
      roomSettings = msg.settings || {};
      showWaitingRoom(msg.code);
      break;

    case 'settingsUpdated':
      roomSettings = msg.settings || {};
      break;

    case 'gameStart':
    case 'gameUpdate':
      myPlayer = msg.yourPlayer;
      gameState = msg.game;
      roomCode = msg.code;
      isSolo = !!msg.solo;
      roomSettings = msg.settings || roomSettings;
      showGame();
      renderGame();
      if (msg.type === 'gameUpdate' && gameState.lastAccident) {
        showAccident(gameState.lastAccident);
      }
      break;

    case 'opponentLeft':
      showToast(msg.message);
      gameMessage.textContent = '相手が退出しました';
      gameMessage.classList.remove('hidden', 'win', 'lose');
      btnRematch.classList.add('hidden');
      stopTimer();
      break;

    case 'leftRoom':
      returnToLobby();
      break;

    case 'error':
      if (lobby.classList.contains('active')) {
        showLobbyError(msg.message);
      } else {
        showToast(msg.message);
      }
      break;
  }
}

function showLobbyError(msg) {
  lobbyError.textContent = msg;
  lobbyError.classList.remove('hidden');
}

function showWaitingRoom(code) {
  $('#lobby-form').classList.add('hidden');
  waitingRoom.classList.remove('hidden');
  $('#host-settings').classList.remove('hidden');
  displayRoomCode.textContent = code;
  lobbyError.classList.add('hidden');

  const s = roomSettings;
  const fp = s.firstPlayer || 'random';
  const waitRadio = document.querySelector(`input[name="waitFirst"][value="${fp}"]`);
  if (waitRadio) waitRadio.checked = true;
  $('#waiting-accident').checked = !!s.accidentMode;
}

function showGame() {
  lobby.classList.remove('active');
  gameScreen.classList.add('active');
}

function returnToLobby() {
  stopTimer();
  gameState = null;
  roomCode = null;
  isSolo = false;
  myPlayer = null;
  selectedSupplySize = null;
  selectedItem = null;
  lastAccidentId = null;

  gameScreen.classList.remove('active');
  lobby.classList.add('active');
  $('#lobby-form').classList.remove('hidden');
  waitingRoom.classList.add('hidden');
  $('#host-settings').classList.add('hidden');
  lobbyError.classList.add('hidden');
  accidentBanner.classList.add('hidden');
  gameMessage.classList.add('hidden');
}

function showToast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.remove('hidden');
  setTimeout(() => toastEl.classList.add('hidden'), 2500);
}

function formatTime(ms) {
  const totalSec = Math.floor(ms / 1000);
  const min = Math.floor(totalSec / 60);
  const sec = totalSec % 60;
  return `${min}:${sec.toString().padStart(2, '0')}`;
}

function getLivePlayTimes() {
  if (!gameState) return { 1: 0, 2: 0 };
  const times = { ...gameState.playTimeMs };
  if (!gameState.winner && gameState.turnStartedAt) {
    const elapsed = Date.now() - gameState.turnStartedAt;
    times[gameState.currentPlayer] = (times[gameState.currentPlayer] || 0) + Math.max(0, elapsed);
  }
  return times;
}

function startTimer() {
  stopTimer();
  timerInterval = setInterval(() => {
    if (gameState && !gameState.winner) renderTimers();
  }, 1000);
}

function stopTimer() {
  if (timerInterval) {
    clearInterval(timerInterval);
    timerInterval = null;
  }
}

function renderTimers() {
  const times = getLivePlayTimes();
  const opponent = myPlayer === 1 ? 2 : 1;
  const selfEl = $('#self-timer');
  const oppEl = $('#opponent-timer');

  selfEl.textContent = `⏱ ${formatTime(times[myPlayer])}`;
  oppEl.textContent = `⏱ ${formatTime(times[opponent])}`;

  const thinking = gameState.currentPlayer === myPlayer;
  selfEl.classList.toggle('thinking', thinking && !gameState.winner);
  oppEl.classList.toggle('thinking', !thinking && !gameState.winner);

  $('#self-info').classList.toggle('active-turn', thinking && !gameState.winner);
  $('#opponent-info').classList.toggle('active-turn', !thinking && !gameState.winner);
}

function showAccident(accident) {
  const id = JSON.stringify(accident);
  if (id === lastAccidentId) return;
  lastAccidentId = id;

  accidentBanner.textContent = accident.message || 'アクシデント発生！';
  accidentBanner.className = `accident-banner ${accident.type || ''}`;
  accidentBanner.classList.remove('hidden');

  const icons = { rock: '🪨', wind: '💨', gift: '🎁', shield: '🛡️' };
  accidentFx.textContent = icons[accident.type] || '💥';
  accidentFx.className = `accident-fx ${accident.type}-fx`;
  accidentFx.classList.remove('hidden');

  setTimeout(() => {
    accidentFx.classList.add('hidden');
  }, 900);

  setTimeout(() => {
    accidentBanner.classList.add('hidden');
  }, 4000);
}

function renderGame() {
  if (!gameState) return;

  const isMyTurn = gameState.currentPlayer === myPlayer;
  const mustMove = gameState.mustMoveFrom !== null;

  renderBoard(isMyTurn, mustMove);
  renderSupply(isMyTurn, mustMove);
  renderItems(isMyTurn);
  renderHeader(isMyTurn);
  renderTimers();
  renderMessages(isMyTurn, mustMove);
  startTimer();
}

function getOpponentName(opponent) {
  if (isSolo && opponent === 2) return COM_NAME;
  return PLAYER_NAMES[opponent];
}

function renderHeader(isMyTurn) {
  const opponent = myPlayer === 1 ? 2 : 1;
  $('#opponent-info .player-color').textContent = getOpponentName(opponent);
  $('#opponent-info .player-color').className = `player-color ${PLAYER_COLORS[opponent]}`;
  $('#self-info .player-color').textContent = PLAYER_NAMES[myPlayer];
  $('#self-info .player-color').className = `player-color ${PLAYER_COLORS[myPlayer]}`;

  turnIndicator.className = 'turn-indicator ' + (isMyTurn ? 'my-turn' : 'opponent-turn');
  if (gameState.winner) {
    turnIndicator.textContent = 'ゲーム終了';
  } else if (selectedItem) {
    turnIndicator.textContent = 'アイテムの対象をタップ';
  } else if (isMyTurn) {
    turnIndicator.textContent = mustMove ? 'コマを動かして' : 'あなたの番';
  } else {
    turnIndicator.textContent = isSolo ? 'COMが考え中…' : '相手の番…';
  }
}

function renderMessages(isMyTurn, mustMove) {
  gameMessage.classList.add('hidden');
  btnRematch.classList.add('hidden');
  btnCancelMove.classList.add('hidden');
  btnUndo.classList.add('hidden');

  if (gameState.winner) {
    gameMessage.classList.remove('hidden');
    if (gameState.winner === myPlayer) {
      gameMessage.textContent = '🎉 あなたの勝ち！';
      gameMessage.classList.add('win');
    } else {
      gameMessage.textContent = '残念… 相手の勝ち';
      gameMessage.classList.add('lose');
    }
    btnRematch.classList.remove('hidden');
    stopTimer();
    return;
  }

  if (mustMove && isMyTurn) {
    btnCancelMove.classList.remove('hidden');
    supplyLabel.textContent = '選んだコマを動かすか、やめるをタップ';
  } else if (canUndo()) {
    btnUndo.classList.remove('hidden');
  } else if (selectedItem) {
    supplyLabel.textContent = 'アイテムを使うコマをタップ';
  } else if (isMyTurn) {
    supplyLabel.textContent = selectedSupplySize
      ? '置くマスをタップ'
      : 'コマを置くか、盤上の自分のコマをタップ';
  } else {
    supplyLabel.textContent = isSolo ? 'COMの手番です…' : '相手の手番です';
    selectedSupplySize = null;
    selectedItem = null;
  }
}

function getValidTargets() {
  if (!gameState || gameState.currentPlayer !== myPlayer || gameState.winner) return [];
  const blocked = gameState.blockedCells || [];

  if (gameState.mustMoveFrom !== null) {
    const fromCell = gameState.board[gameState.mustMoveFrom];
    const top = fromCell[fromCell.length - 1];
    const targets = [];
    for (let i = 0; i < 9; i++) {
      if (i === gameState.mustMoveFrom || blocked.includes(i)) continue;
      const cell = gameState.board[i];
      if (!cell.length || cell[cell.length - 1].size < top.size) targets.push(i);
    }
    return targets;
  }

  if (selectedSupplySize) {
    const targets = [];
    for (let i = 0; i < 9; i++) {
      if (blocked.includes(i)) continue;
      const cell = gameState.board[i];
      if (!cell.length || cell[cell.length - 1].size < selectedSupplySize) targets.push(i);
    }
    return targets;
  }

  return [];
}

function getItemTargets() {
  if (!selectedItem || !gameState) return [];
  const targets = [];
  for (let i = 0; i < 9; i++) {
    const cell = gameState.board[i];
    if (!cell.length) continue;
    const top = cell[cell.length - 1];
    if (selectedItem === 'grow' && top.player === myPlayer) targets.push(i);
    if (selectedItem === 'shrink' && top.player !== myPlayer) targets.push(i);
  }
  return targets;
}

function renderBoard(isMyTurn, mustMove) {
  boardEl.innerHTML = '';
  const validTargets = selectedItem ? getItemTargets() : getValidTargets();
  const winLine = gameState.winLine || [];
  const blocked = gameState.blockedCells || [];

  for (let i = 0; i < 9; i++) {
    const cell = document.createElement('div');
    cell.className = 'cell';
    cell.dataset.index = i;

    if (blocked.includes(i)) cell.classList.add('blocked');
    if (winLine.includes(i)) cell.classList.add('win-cell');
    if (validTargets.includes(i)) cell.classList.add(selectedItem ? 'item-target' : 'valid-target');
    if (gameState.mustMoveFrom === i) cell.classList.add('selected-source');

    const stack = gameState.board[i];
    if (stack.length > 0) {
      const top = stack[stack.length - 1];
      const el = document.createElement('div');
      const animDelay = ((i * 0.37 + top.size * 0.21) % 2.5).toFixed(2);
      el.className = `piece ${PLAYER_COLORS[top.player]} size-${top.size}`;
      el.style.animationDelay = `${animDelay}s`;
      el.innerHTML = '<span class="eyes"></span>';
      cell.appendChild(el);
    }

    const canInteract = isMyTurn && !gameState.winner && !blocked.includes(i);
    if (!canInteract) {
      cell.classList.add('disabled');
    } else {
      cell.addEventListener('click', () => onCellClick(i));
    }

    boardEl.appendChild(cell);
  }
}

function renderSupply(isMyTurn, mustMove) {
  supplyEl.innerHTML = '';
  const myColor = PLAYER_COLORS[myPlayer];
  const supply = gameState.supplies[myPlayer];

  for (const size of [3, 2, 1]) {
    const count = supply[size];
    const stack = document.createElement('div');
    stack.className = 'supply-stack';
    if (count <= 0) stack.classList.add('empty');
    if (!isMyTurn || mustMove || gameState.winner || selectedItem) stack.classList.add('disabled');
    if (selectedSupplySize === size) stack.classList.add('selected');

    const piece = document.createElement('div');
    piece.className = `supply-piece ${myColor} s${size}`;
    piece.innerHTML = '<span class="eyes"></span>';
    stack.appendChild(piece);

    const countEl = document.createElement('span');
    countEl.className = 'supply-count';
    countEl.textContent = `×${count}`;
    stack.appendChild(countEl);

    if (count > 0 && isMyTurn && !mustMove && !gameState.winner && !selectedItem) {
      stack.addEventListener('click', () => onSupplyClick(size));
    }

    supplyEl.appendChild(stack);
  }
}

function renderItems(isMyTurn) {
  const items = gameState.items?.[myPlayer] || [];
  if (!items.length || gameState.winner) {
    itemsArea.classList.add('hidden');
    return;
  }

  itemsArea.classList.remove('hidden');
  itemsEl.innerHTML = '';

  const counts = {};
  items.forEach((it) => { counts[it] = (counts[it] || 0) + 1; });

  for (const [type, count] of Object.entries(counts)) {
    const btn = document.createElement('button');
    btn.className = `item-btn ${type}`;
    if (selectedItem === type) btn.classList.add('selected');
    btn.textContent = `${ITEM_LABELS[type] || type} ×${count}`;
    if (isMyTurn && !gameState.mustMoveFrom) {
      btn.addEventListener('click', () => {
        selectedItem = selectedItem === type ? null : type;
        selectedSupplySize = null;
        renderGame();
      });
    } else {
      btn.disabled = true;
    }
    itemsEl.appendChild(btn);
  }
}

function onSupplyClick(size) {
  if (gameState.currentPlayer !== myPlayer || gameState.mustMoveFrom !== null) return;
  selectedSupplySize = selectedSupplySize === size ? null : size;
  selectedItem = null;
  renderGame();
}

function onCellClick(index) {
  if (gameState.currentPlayer !== myPlayer || gameState.winner) return;
  if ((gameState.blockedCells || []).includes(index)) return;

  if (selectedItem) {
    const valid = getItemTargets();
    if (!valid.includes(index)) {
      showToast('このコマには使えません');
      return;
    }
    send({
      type: 'gameAction',
      action: { kind: 'useItem', item: selectedItem, cell: index },
    });
    selectedItem = null;
    return;
  }

  if (gameState.mustMoveFrom !== null) {
    if (index === gameState.mustMoveFrom) return;
    const valid = getValidTargets();
    if (!valid.includes(index)) {
      showToast('ここには置けません');
      return;
    }
    send({
      type: 'gameAction',
      action: { kind: 'move', from: gameState.mustMoveFrom, to: index },
    });
    selectedSupplySize = null;
    return;
  }

  const cell = gameState.board[index];
  if (cell.length > 0) {
    const top = cell[cell.length - 1];
    if (top.player === myPlayer) {
      send({ type: 'gameAction', action: { kind: 'selectMove', cell: index } });
      selectedSupplySize = null;
      return;
    }
  }

  if (selectedSupplySize) {
    const valid = getValidTargets();
    if (!valid.includes(index)) {
      showToast('ここには置けません');
      return;
    }
    send({
      type: 'gameAction',
      action: { kind: 'place', size: selectedSupplySize, cell: index },
    });
    selectedSupplySize = null;
    return;
  }

  if (cell.length > 0 && cell[cell.length - 1].player === myPlayer) {
    send({ type: 'gameAction', action: { kind: 'selectMove', cell: index } });
  }
}

$('#btn-create').addEventListener('click', () => {
  lobbyError.classList.add('hidden');
  send({ type: 'createRoom', settings: getSettings() });
});

$('#btn-solo').addEventListener('click', () => {
  lobbyError.classList.add('hidden');
  send({ type: 'startSolo', settings: getSettings() });
});

$('#btn-leave').addEventListener('click', () => {
  if (confirm('ゲームを中断してタイトルに戻りますか？')) {
    send({ type: 'leaveRoom' });
    returnToLobby();
  }
});

$('#btn-join').addEventListener('click', () => {
  const code = $('#room-code-input').value.trim().toUpperCase();
  if (code.length !== 6) {
    showLobbyError('6文字のルームコードを入力してください');
    return;
  }
  lobbyError.classList.add('hidden');
  send({ type: 'joinRoom', code });
});

$('#room-code-input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') $('#btn-join').click();
});

$('#btn-copy-code').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(roomCode);
    showToast('コピーしました！');
  } catch {
    showToast(roomCode);
  }
});

document.querySelectorAll('#waiting-first-player input, #waiting-accident').forEach((el) => {
  el.addEventListener('change', () => {
    send({ type: 'updateSettings', settings: getWaitingSettings() });
  });
});

btnCancelMove.addEventListener('click', () => {
  send({ type: 'gameAction', action: { kind: 'cancelMove' } });
});

btnUndo.addEventListener('click', () => {
  send({ type: 'gameAction', action: { kind: 'undo' } });
  selectedSupplySize = null;
  selectedItem = null;
  showToast('相手の一手を戻しました');
});

boardPhotoInput.addEventListener('change', (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const dataUrl = reader.result;
    try {
      localStorage.setItem(BOARD_PHOTO_KEY, dataUrl);
    } catch {
      showToast('写真は大きすぎるため保存できません（この回のみ表示）');
    }
    applyBoardPhoto(dataUrl);
    showToast('盤面の写真を設定しました');
  };
  reader.readAsDataURL(file);
});

btnClearPhoto.addEventListener('click', () => {
  clearBoardPhoto();
  showToast('盤面の写真を消しました');
});

btnRematch.addEventListener('click', () => {
  send({ type: 'rematch' });
  selectedSupplySize = null;
  selectedItem = null;
  lastAccidentId = null;
});

connect();
loadBoardPhoto();
