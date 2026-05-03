// ---------------------------------------------------------------------------
// wordle.js — CS Wordle: daily 5-letter computer-science term
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";
import {
  renderAlreadyPlayed,
  loadGlobalLeaderboard,
  getLocalHistory,
  renderLocalHistory,
  saveLocalHistory,
  todayStr,
  userKey,
} from "./game.js";

// ── Word list — 5-letter CS terms ─────────────────────────────────────────
const WORDS = [
  "STACK",
  "QUEUE",
  "ARRAY",
  "CACHE",
  "PIXEL",
  "LINUX",
  "MUTEX",
  "PARSE",
  "FETCH",
  "PATCH",
  "QUERY",
  "CLASS",
  "TOKEN",
  "LEXER",
  "REGEX",
  "DEBUG",
  "PROXY",
  "SHELL",
  "SWIFT",
  "SCRUM",
  "ASYNC",
  "GRAPH",
  "FLOAT",
  "AGILE",
  "YIELD",
  "CLONE",
  "MERGE",
  "BREAK",
  "CONST",
  "SCOPE",
  "SLICE",
  "TUPLE",
  "UNION",
  "ASCII",
  "CHMOD",
  "STDIN",
  "INODE",
  "BLOCK",
  "FLUSH",
  "MACRO",
  "AWAIT",
  "TRAIT",
  "ALIAS",
  "DELTA",
  "INDEX",
  "PIVOT",
  "SPAWN",
  "SHIFT",
  "BUILD",
  "WATCH",
  "BYTES",
  "LOOPS",
  "CRASH",
  "CHUNK",
  "CORGI",
  "FIBER",
  "FRAME",
  "GREPS",
  "HEAPS",
  "HOOKS",
  "INFER",
  "JSONS",
  "KERNE",
  "LINTS",
  "MOCKS",
  "NODES",
  "OVOID",
  "PAGER",
  "ROOTS",
  "SORTS",
  "TRAPS",
  "TYPED",
  "UTEST",
  "VOIDS",
  "WALLS",
  "XENON",
  "YARGS",
  "ZIPFS",
  "ABORT",
  "BATCH",
  "CHECK",
  "DIFFS",
  "ENTER",
  "FLAGS",
];

// Filtered to only clean 5-letter words
const WORD_LIST = [...new Set(WORDS.filter((w) => w.length === 5))];

const MAX_GUESSES = 6;
const KEYBOARD_ROWS = [
  ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P"],
  ["A", "S", "D", "F", "G", "H", "J", "K", "L"],
  ["ENTER", "Z", "X", "C", "V", "B", "N", "M", "⌫"],
];

// ── Daily word: seeded by day index so all users see the same word ─────────
function getDailyWord() {
  const epoch = new Date("2026-01-01").getTime();
  const dayIdx = Math.floor((Date.now() - epoch) / 86400000);
  return WORD_LIST[dayIdx % WORD_LIST.length];
}

// ── State ──────────────────────────────────────────────────────────────────
let wState = null;
let alreadyPlayed = false;
const SAVE_KEY = () => userKey(`wordle_state_${todayStr()}`);

// ── Entry point ────────────────────────────────────────────────────────────
export async function initWordle() {
  const saved = loadSavedState();
  alreadyPlayed = saved?.done || false;

  // Server check
  try {
    const status = await apiRequest("/games/today");
    if (status.wordle_played) alreadyPlayed = true;
  } catch {
    /* offline */
  }

  renderShell(saved);
}

// ── Shell ──────────────────────────────────────────────────────────────────
function renderShell(saved) {
  const el = document.getElementById("wordle-game");
  if (!el) return;

  const word = getDailyWord();
  el.innerHTML = `
    <div class="game-header">
      <div>
        <h3 class="game-title">🟩 CS Wordle</h3>
        <p class="game-subtitle">Guess today's 5-letter Computer Science term in ${MAX_GUESSES} tries.</p>
      </div>
      <div class="game-hiscore-box">
        <span class="game-hs-label">🏆 Wins</span>
        <span class="game-hs-value" id="wordle-wincount">${getWinCount()}</span>
      </div>
    </div>

    <div class="game-how-to-play">
      <strong>How to play:</strong>
      <ul>
        <li>Type a 5-letter CS term and press <strong>ENTER</strong>.</li>
        <li>🟩 <strong>Green</strong> = right letter, right position.</li>
        <li>🟨 <strong>Yellow</strong> = right letter, wrong position.</li>
        <li>⬛ <strong>Gray</strong> = letter not in the word.</li>
        <li>All terms are CS concepts: data structures, languages, commands, paradigms.</li>
        <li>One word per day — same word for everyone! 🌍</li>
      </ul>
    </div>

    <div class="wordle-arena" id="wordle-arena">
      <div class="wordle-grid" id="wordle-grid"></div>
      <div class="wordle-message" id="wordle-message"></div>
      <div class="wordle-keyboard" id="wordle-keyboard"></div>
    </div>

    <div class="game-leaderboard">
      <h4>🏅 Your Wordle History</h4>
      <div id="wordle-leaderboard-list"></div>
    </div>
    <div class="game-leaderboard">
      <h4>🌍 All-Time Wordle Leaderboard</h4>
      <div id="wordle-global-lb"></div>
    </div>
  `;

  if (alreadyPlayed && saved?.done) {
    initGameState(word, saved);
    renderGrid();
    renderKeyboard();
    showDoneMessage(saved.won, word, saved.guesses.length);
  } else if (alreadyPlayed) {
    initGameState(word, null);
    document.getElementById("wordle-message").innerHTML =
      `<div class="wl-msg wl-msg-info">You've already played today. Come back tomorrow! 🗓️</div>`;
    renderGrid();
    renderKeyboard();
  } else {
    initGameState(word, saved);
    renderGrid();
    renderKeyboard();
    attachKeyboard();
  }

  renderLocalHistory("wordle");
  loadGlobalLeaderboard("wordle");
}

// ── State init ─────────────────────────────────────────────────────────────
function initGameState(word, saved) {
  wState = {
    word,
    guesses: saved?.guesses || [],
    currentGuess: "",
    done: saved?.done || false,
    won: saved?.won || false,
    letterStates: saved?.letterStates || {},
  };
}

// ── Grid rendering ─────────────────────────────────────────────────────────
function renderGrid() {
  const grid = document.getElementById("wordle-grid");
  if (!grid) return;

  grid.innerHTML = "";
  for (let row = 0; row < MAX_GUESSES; row++) {
    const rowEl = document.createElement("div");
    rowEl.className = "wordle-row";
    rowEl.id = `wordle-row-${row}`;
    for (let col = 0; col < 5; col++) {
      const cell = document.createElement("div");
      cell.className = "wordle-cell";
      cell.id = `wordle-cell-${row}-${col}`;
      rowEl.appendChild(cell);
    }
    grid.appendChild(rowEl);
  }

  // Fill past guesses
  wState.guesses.forEach((guess, row) => {
    const result = evaluateGuess(guess, wState.word);
    result.forEach(({ letter, state }, col) => {
      const cell = document.getElementById(`wordle-cell-${row}-${col}`);
      if (cell) {
        cell.textContent = letter;
        cell.className = `wordle-cell wordle-${state}`;
      }
    });
  });

  // Fill current typed letters in next row
  if (!wState.done) {
    const row = wState.guesses.length;
    [...wState.currentGuess].forEach((ch, col) => {
      const cell = document.getElementById(`wordle-cell-${row}-${col}`);
      if (cell) {
        cell.textContent = ch;
        cell.className = "wordle-cell wordle-typing";
      }
    });
  }
}

// ── Keyboard rendering ─────────────────────────────────────────────────────
function renderKeyboard() {
  const kb = document.getElementById("wordle-keyboard");
  if (!kb) return;
  kb.innerHTML = KEYBOARD_ROWS.map(
    (row) => `
    <div class="wl-kb-row">
      ${row
        .map((key) => {
          const state = wState.letterStates[key] || "";
          const wide = key === "ENTER" || key === "⌫" ? " wl-kb-wide" : "";
          return `<button class="wl-kb-key${wide} ${state ? "wl-kb-" + state : ""}" data-key="${key}">${key}</button>`;
        })
        .join("")}
    </div>
  `
  ).join("");
}

// ── Keyboard input ─────────────────────────────────────────────────────────
let physicalKbAttached = false;

function attachKeyboard() {
  // On-screen keyboard clicks
  document.getElementById("wordle-keyboard")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-key]");
    if (!btn) return;
    handleKey(btn.dataset.key);
  });

  // Physical keyboard — attach once, check visibility inline
  if (!physicalKbAttached) {
    physicalKbAttached = true;
    document.addEventListener("keydown", (e) => {
      if (!wState || wState.done) return;
      // Only handle when wordle panel is visible
      const section = document.getElementById("section-game");
      const panel = document.getElementById("game-panel-wordle");
      if (!section || section.classList.contains("hidden")) return;
      if (!panel || panel.classList.contains("hidden")) return;

      if (e.key === "Enter") {
        e.preventDefault();
        handleKey("ENTER");
      } else if (e.key === "Backspace") handleKey("⌫");
      else if (/^[a-zA-Z]$/.test(e.key)) handleKey(e.key.toUpperCase());
    });
  }
}

function handleKey(key) {
  if (!wState || wState.done) return;
  const msg = document.getElementById("wordle-message");

  if (key === "⌫") {
    wState.currentGuess = wState.currentGuess.slice(0, -1);
    renderGrid();
    return;
  }
  if (key === "ENTER") {
    if (wState.currentGuess.length < 5) {
      showMsg("Not enough letters!", "warning");
      shakRow(wState.guesses.length);
      return;
    }
    submitGuess();
    return;
  }
  if (wState.currentGuess.length < 5) {
    wState.currentGuess += key;
    renderGrid();
  }
}

function submitGuess() {
  const guess = wState.currentGuess;
  const result = evaluateGuess(guess, wState.word);
  const row = wState.guesses.length;

  // Animate cells
  result.forEach(({ letter, state }, col) => {
    const cell = document.getElementById(`wordle-cell-${row}-${col}`);
    if (!cell) return;
    setTimeout(() => {
      cell.className = `wordle-cell wordle-${state} wordle-flip`;
      cell.textContent = letter;
    }, col * 80);
  });

  // Update letter states (green > yellow > gray priority)
  result.forEach(({ letter, state }) => {
    const prev = wState.letterStates[letter];
    if (prev === "correct") return;
    if (prev === "present" && state !== "correct") return;
    wState.letterStates[letter] = state;
  });

  wState.guesses.push(guess);
  wState.currentGuess = "";

  const won = guess === wState.word;
  const lost = !won && wState.guesses.length >= MAX_GUESSES;

  if (won || lost) {
    wState.done = true;
    wState.won = won;
    setTimeout(
      () => {
        showDoneMessage(won, wState.word, wState.guesses.length);
        saveAndSubmit(won);
      },
      5 * 80 + 200
    );
  }

  setTimeout(() => renderKeyboard(), 5 * 80 + 100);
  persistState();
}

// ── Evaluate a guess ───────────────────────────────────────────────────────
function evaluateGuess(guess, word) {
  const result = Array(5)
    .fill(null)
    .map((_, i) => ({ letter: guess[i], state: "absent" }));
  const wordArr = [...word];
  const used = Array(5).fill(false);

  // First pass: correct positions
  for (let i = 0; i < 5; i++) {
    if (guess[i] === word[i]) {
      result[i].state = "correct";
      used[i] = true;
    }
  }
  // Second pass: present but wrong position
  for (let i = 0; i < 5; i++) {
    if (result[i].state === "correct") continue;
    for (let j = 0; j < 5; j++) {
      if (!used[j] && guess[i] === word[j] && result[j]?.state !== "correct") {
        result[i].state = "present";
        used[j] = true;
        break;
      }
    }
  }
  return result;
}

// ── Done message ───────────────────────────────────────────────────────────
function showDoneMessage(won, word, guessCount) {
  const msgs = {
    1: "🤯 Genius! First try!",
    2: "💎 Magnificent!",
    3: "🎯 Impressive!",
    4: "✅ Nice!",
    5: "😅 Phew!",
    6: "😰 Close call!",
  };
  const msg = document.getElementById("wordle-message");
  if (!msg) return;
  msg.innerHTML = won
    ? `<div class="wl-msg wl-msg-win">${msgs[guessCount] || "🎉 Got it!"} The word was <strong>${word}</strong>. ${guessCount}/${MAX_GUESSES} 🗓️ Come back tomorrow!</div>`
    : `<div class="wl-msg wl-msg-lose">💀 The word was <strong>${word}</strong>. Better luck tomorrow! 🗓️</div>`;
}

function showMsg(text, type = "info") {
  const msg = document.getElementById("wordle-message");
  if (!msg) return;
  msg.innerHTML = `<div class="wl-msg wl-msg-${type}">${text}</div>`;
  setTimeout(() => {
    if (msg.innerHTML.includes(text)) msg.innerHTML = "";
  }, 1500);
}

function shakRow(rowIdx) {
  const row = document.getElementById(`wordle-row-${rowIdx}`);
  if (!row) return;
  row.classList.add("wordle-shake");
  setTimeout(() => row.classList.remove("wordle-shake"), 500);
}

// ── Save & submit ──────────────────────────────────────────────────────────
async function saveAndSubmit(won) {
  // Mark played locally
  localStorage.setItem(userKey(`wordle_played_${todayStr()}`), "1");
  const score = won ? (MAX_GUESSES - wState.guesses.length + 1) * 20 : 0;
  saveLocalHistory("wordle", {
    score,
    correct: won ? 1 : 0,
    total: 1,
    bestStreak: 1,
    accuracy: won ? 100 : 0,
    won,
    guesses: wState.guesses.length,
    word: wState.word,
  });
  setText("wordle-wincount", getWinCount());
  renderLocalHistory("wordle");

  // Submit to backend
  try {
    await apiRequest("/games/scores", {
      method: "POST",
      body: JSON.stringify({
        game_type: "wordle",
        score,
        correct: won ? 1 : 0,
        total: 1,
        best_streak: wState.guesses.length,
        won: won ? 1 : 0,
        extra: { guesses: wState.guesses.length, word: wState.word },
      }),
    });
    await loadGlobalLeaderboard("wordle");
  } catch {
    /* already played or offline */
  }
}

// ── Persistence ────────────────────────────────────────────────────────────
function persistState() {
  localStorage.setItem(
    SAVE_KEY(),
    JSON.stringify({
      guesses: wState.guesses,
      letterStates: wState.letterStates,
      done: wState.done,
      won: wState.won,
    })
  );
}

function loadSavedState() {
  try {
    return JSON.parse(localStorage.getItem(SAVE_KEY()) || "null");
  } catch {
    return null;
  }
}

// ── Stats ──────────────────────────────────────────────────────────────────
function getWinCount() {
  return getLocalHistory("wordle").filter((h) => h.won).length;
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}
