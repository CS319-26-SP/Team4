// ---------------------------------------------------------------------------
// game.js — "Paper or Nah?" daily quiz
// ---------------------------------------------------------------------------
import { apiRequest } from "../services/api.js";

const GAME_DURATION = 90; // seconds per round
const TIME_PER_PAPER = 6000; // ms before auto-miss
const POINTS_CORRECT = 10;
const STREAK_BONUS = 5; // extra per 3-streak tier
const POINTS_WRONG = -5;

const PAPERS = [
  {
    title: "My Cat Co-Authored This Paper and Deserves First Authorship",
    abstract:
      "Mr. Whiskers provided invaluable inspiration by sitting on my keyboard during every writing session. His contributions to noise generation are formally acknowledged.",
    verdict: "reject",
    tag: "🐱 Cat Science",
  },
  {
    title: "Blockchain for Ordering Lab Coffee: A Decentralised Approach",
    abstract:
      "We propose CoffeeCoin, a trustless peer-to-peer protocol enabling PhD students to fund their caffeine dependency without relying on central lab authorities.",
    verdict: "reject",
    tag: "☕ Highly Caffeinated",
  },
  {
    title: "Why My Thesis Will Be Finished Next Week (A 5-Year Longitudinal Study)",
    abstract:
      "This paper examines the recurring hypothesis 'I will finish next week' over 260 consecutive weeks. Preliminary results suggest the deadline is always 7 days away.",
    verdict: "reject",
    tag: "📅 Temporal Delusion",
  },
  {
    title: "Quantum Entanglement in Undergraduate Procrastination Behaviour",
    abstract:
      "We show that two students, regardless of physical distance, can simultaneously decide not to start their assignment until 3 AM the night before submission.",
    verdict: "reject",
    tag: "⚛️ Quantum Nonsense",
  },
  {
    title: "GPT-4 Reviews Its Own Paper and Awards Itself Best Paper",
    abstract:
      "In a groundbreaking self-evaluation study, our model achieved a perfect review score of 10/10 across all criteria, citing its own strengths as 'exceptional and revolutionary'.",
    verdict: "reject",
    tag: "🤖 Self-Congratulatory AI",
  },
  {
    title: "The Eiffel Tower Is a Valid Hash Function: An Analysis",
    abstract:
      "By mapping tourist selfies to GPS coordinates, we achieve O(1) lookup time for locating croissants within 500m. Collision resistance is left as future work.",
    verdict: "reject",
    tag: "🗼 French CS",
  },
  {
    title: "10× Developer Productivity With Motivational Posters",
    abstract:
      "We A/B tested 'Hang In There' cat posters versus plain walls in 3 tech companies. The poster group shipped 2.3× more features, mostly by ignoring code review.",
    verdict: "reject",
    tag: "😸 Management Science",
  },
  {
    title: "A Formal Proof That All Bugs Are Actually Features",
    abstract:
      "Using type theory and a generous interpretation of system requirements, we demonstrate that any unexpected behaviour can be reframed as undocumented functionality.",
    verdict: "reject",
    tag: "🐛 Feature Engineering",
  },
  {
    title: "Why Reviewer 2 Always Asks for More Experiments: A Game-Theoretic Model",
    abstract:
      "We model peer review as a Stackelberg game where Reviewer 2 maximises the author's suffering subject to a constraint of at least one impossible-to-run benchmark.",
    verdict: "reject",
    tag: "😤 Reviewer 2",
  },
  {
    title: "Neural Networks Achieve SOTA by Copying Stack Overflow",
    abstract:
      "We present CopyNet, which achieves 99.8% accuracy on LeetCode benchmarks by fine-tuning on accepted answers filtered by upvote count ≥ 42.",
    verdict: "reject",
    tag: "🏆 Plagiarism SOTA",
  },
  {
    title: "I Asked ChatGPT to Write My Abstract and It's Pretty Good Actually",
    abstract:
      "With sufficient prompt engineering, large language models can produce abstracts indistinguishable from ones written by sleep-deprived PhD students.",
    verdict: "reject",
    tag: "🤖 Abstract Laundering",
  },
  {
    title: "Dark Mode vs Light Mode: A 10-Year Randomised Controlled Trial",
    abstract:
      "Dark mode users reported feeling 40% more like a hacker. Light mode users submitted papers 12% faster but were judged 'too cheerful' by co-authors.",
    verdict: "reject",
    tag: "🌙 UI Wars",
  },
  {
    title: "We Trained a Model on 1 Data Point and It Generalised Just Fine",
    abstract:
      "By carefully selecting which data point to use, we achieve 100% training accuracy with zero overfitting concerns. Dataset available upon request.",
    verdict: "reject",
    tag: "📉 Minimal Data",
  },
  {
    title: "The Number 42 Appears Suspiciously Often in CS Benchmarks",
    abstract:
      "A meta-analysis of 3,000 papers reveals that 42 is the most common answer in AI datasets, supporting the hypothesis that authors are Douglas Adams fans.",
    verdict: "reject",
    tag: "🌌 The Answer",
  },
  {
    title: "Vim vs Emacs: Which Editor Leads to Better Research Outcomes",
    abstract:
      "Vim users publish 0.3 more papers per year but have 40% fewer friends. Emacs users have more friends but spend 60% of their time configuring their editor.",
    verdict: "reject",
    tag: "⌨️ Editor Wars",
  },
  {
    title: "Reproducibility Crisis in ML: A Systematic Study of Missing Random Seeds",
    abstract:
      "78% of ML papers omit random seeds, 45% use undisclosed data splits, and 12% report results only achievable by the original GPU on a Tuesday.",
    verdict: "accept",
    tag: "🔬 Reproducibility",
  },
  {
    title: "The Effect of Deadline Proximity on Academic Paper Quality",
    abstract:
      "We analyse 4,200 submissions and find a statistically significant negative correlation between time-to-deadline and abstract coherence (p < 0.001).",
    verdict: "accept",
    tag: "📊 Peer-Reviewed Irony",
  },
  {
    title: "Sleep Deprivation as a Feature, Not a Bug, in PhD Programs",
    abstract:
      "A cross-institutional survey of 800 doctoral students reveals that 94% consider chronic sleep deprivation a rite of passage rather than a health concern.",
    verdict: "accept",
    tag: "😴 PhD Suffering",
  },
  {
    title: "Do Longer Paper Titles Predict Higher Citation Counts?",
    abstract:
      "Using a dataset of 50,000 CS papers, we find that titles containing colons and at least one question mark receive 23% more citations on average.",
    verdict: "accept",
    tag: "📖 Bibliometrics",
  },
  {
    title: "A Survey of Reasons Reviewers Reject Papers They Haven't Read",
    abstract:
      "Through anonymous reviewer interviews, we catalogue 47 heuristics used to reject submissions based solely on author affiliations and font choices.",
    verdict: "accept",
    tag: "🔍 Review Quality",
  },
  {
    title: "Attention Is All You Need (But So Is Sleep)",
    abstract:
      "We propose a modified transformer architecture incorporating circadian rhythm awareness, reducing training loss and improving researcher wellbeing simultaneously.",
    verdict: "accept",
    tag: "🧠 Transformer++",
  },
  {
    title: "The Academic Social Network: Co-Author Graphs Predict Career Outcomes",
    abstract:
      "Graph neural networks applied to co-authorship networks predict h-index trajectories with RMSE of 1.8, suggesting the importance of who you know.",
    verdict: "accept",
    tag: "🕸️ Social Networks",
  },
  {
    title: "On the Thermodynamics of Running Gradient Descent at 3 AM",
    abstract:
      "We quantify the heat dissipated per training epoch and propose a cooling schedule correlated with ambient lab temperature and coffee consumption rate.",
    verdict: "reject",
    tag: "🌡️ Thermal ML",
  },
  {
    title: "Large Language Models Have Read More Than Your Entire Department",
    abstract:
      "We compute an upper bound on the corpus size of GPT-class models and compare it to the reading lists of 400 computer science PhD programmes worldwide.",
    verdict: "accept",
    tag: "📚 LLM Scale",
  },
  {
    title: "Please Just Let Me Graduate: An Autoethnographic Study of the PhD Experience",
    abstract:
      "Through participant observation of myself over 6 years, I document 847 instances of supervisor feedback, 12 rejected paper drafts, and 1 existential crisis per semester.",
    verdict: "reject",
    tag: "🎓 Autoethnography",
  },
];

// ── State ──────────────────────────────────────────────────────────────────
let gameState = null;
let timerInterval = null;
let paperTimeout = null;
let alreadyPlayed = false;

// ── Entry point ────────────────────────────────────────────────────────────
export async function initQuiz() {
  const todayKey = userKey(`quiz_played_${todayStr()}`);
  const localPlayed = localStorage.getItem(todayKey);
  alreadyPlayed = !!localPlayed;

  // Also check server
  try {
    const status = await apiRequest("/games/today");
    if (status.quiz_played) alreadyPlayed = true;
  } catch {
    /* offline — rely on localStorage */
  }

  renderShell();
  bindButtons();
}

// ── Shell ──────────────────────────────────────────────────────────────────
function renderShell() {
  const el = document.getElementById("quiz-game");
  if (!el) return;

  el.innerHTML = `
    <div class="game-header">
      <div>
        <h3 class="game-title">📄 Paper or Nah?</h3>
        <p class="game-subtitle">You have <strong>${GAME_DURATION}s</strong> and <strong>6s per paper</strong> to accept or reject each submission before it slips into the reject pile.</p>
      </div>
      <div class="game-hiscore-box">
        <span class="game-hs-label">🏆 Best</span>
        <span class="game-hs-value" id="quiz-hiscore">${getHiScore()}</span>
      </div>
    </div>

    <div class="game-how-to-play">
      <strong>How to play:</strong>
      <ul>
        <li>A paper title and abstract appear — judge it fast.</li>
        <li>✅ <strong>Accept</strong> if it sounds like real research. ❌ <strong>Reject</strong> if it's nonsense.</li>
        <li>Correct = <strong>+10 pts</strong>. Streak of 3+ = bonus points. Wrong = <strong>−5 pts</strong>.</li>
        <li>The timer bar shows how long you have for each paper. Miss it and it auto-counts as wrong.</li>
        <li>One game per day — make it count! 🎯</li>
      </ul>
    </div>

    <div class="game-scoreboard" id="quiz-scoreboard">
      <div class="game-score-item"><span class="game-score-label">Score</span><span class="game-score-val" id="quiz-score">0</span></div>
      <div class="game-score-item"><span class="game-score-label">Streak 🔥</span><span class="game-score-val" id="quiz-streak">0</span></div>
      <div class="game-score-item"><span class="game-score-label">Time ⏱️</span><span class="game-score-val" id="quiz-timer">${GAME_DURATION}s</span></div>
      <div class="game-score-item"><span class="game-score-label">Correct ✅</span><span class="game-score-val" id="quiz-correct">0</span></div>
    </div>

    <div class="game-arena" id="quiz-arena">
      ${
        alreadyPlayed
          ? renderAlreadyPlayed("quiz")
          : `
        <div class="game-start-screen" id="quiz-start-screen">
          <div class="game-start-emoji">🔬</div>
          <h4>Ready to peer-review?</h4>
          <p>Science depends on you. Don't let Mr. Whiskers through.</p>
          <button class="btn btn-primary game-btn-start" id="quiz-start-btn">Start Reviewing →</button>
        </div>
      `
      }
      <div class="game-paper-card hidden" id="quiz-paper-card">
        <div class="game-paper-tag" id="quiz-paper-tag"></div>
        <div class="game-timer-bar-wrap"><div class="game-timer-bar" id="quiz-timer-bar"></div></div>
        <h4 class="game-paper-title" id="quiz-paper-title"></h4>
        <p class="game-paper-abstract" id="quiz-paper-abstract"></p>
        <div class="game-verdict-btns">
          <button class="game-btn-reject" id="quiz-reject-btn">❌ Reject</button>
          <button class="game-btn-accept" id="quiz-accept-btn">✅ Accept</button>
        </div>
      </div>
      <div class="game-feedback hidden" id="quiz-feedback"></div>
      <div class="game-over-screen hidden" id="quiz-over-screen"></div>
    </div>

    <div class="game-leaderboard">
      <h4>🏅 Your Quiz History</h4>
      <div id="quiz-leaderboard-list"></div>
    </div>
    <div class="game-leaderboard" id="quiz-lb-section" style="margin-top:0">
      <h4>🌍 All-Time Leaderboard</h4>
      <div id="quiz-global-lb"></div>
    </div>
  `;

  renderLocalHistory("quiz");
  loadGlobalLeaderboard("quiz");
}

function renderAlreadyPlayed(type) {
  return `
    <div class="game-start-screen">
      <div class="game-start-emoji">✅</div>
      <h4>Already played today!</h4>
      <p>You've completed today's ${type === "quiz" ? "Paper Quiz" : "Wordle"}. Come back tomorrow for a fresh challenge.</p>
    </div>
  `;
}

// ── Buttons ────────────────────────────────────────────────────────────────
function bindButtons() {
  document.getElementById("quiz-game")?.addEventListener("click", (e) => {
    if (e.target.id === "quiz-start-btn") startGame();
    if (e.target.id === "quiz-accept-btn") handleVerdict("accept");
    if (e.target.id === "quiz-reject-btn") handleVerdict("reject");
    if (e.target.id === "quiz-restart-btn") window.location.reload();
  });
}

// ── Game loop ──────────────────────────────────────────────────────────────
function startGame() {
  clearTimers();
  hide("quiz-start-screen");

  gameState = {
    score: 0,
    streak: 0,
    bestStreak: 0,
    correct: 0,
    total: 0,
    timeLeft: GAME_DURATION,
    queue: shuffle([...PAPERS]),
    idx: 0,
    running: true,
  };

  show("quiz-paper-card");
  updateScoreboard();
  timerInterval = setInterval(() => {
    if (!gameState?.running) return;
    gameState.timeLeft--;
    setText("quiz-timer", `${gameState.timeLeft}s`);
    if (gameState.timeLeft <= 0) endGame();
  }, 1000);
  nextPaper();
}

function nextPaper() {
  if (!gameState?.running) return;
  clearTimeout(paperTimeout);
  if (gameState.idx >= gameState.queue.length) {
    gameState.queue = shuffle([...PAPERS]);
    gameState.idx = 0;
  }
  const p = gameState.queue[gameState.idx];
  setText("quiz-paper-title", p.title);
  setText("quiz-paper-abstract", p.abstract);
  setText("quiz-paper-tag", p.tag);

  const bar = document.getElementById("quiz-timer-bar");
  if (bar) {
    bar.style.transition = "none";
    bar.style.width = "100%";
    void bar.offsetWidth;
    bar.style.transition = `width ${TIME_PER_PAPER}ms linear`;
    bar.style.width = "0%";
  }
  paperTimeout = setTimeout(() => {
    if (gameState?.running) showFeedback("miss", p);
  }, TIME_PER_PAPER);
}

function handleVerdict(verdict) {
  if (!gameState?.running) return;
  clearTimeout(paperTimeout);
  const p = gameState.queue[gameState.idx];
  const correct = verdict === p.verdict;
  gameState.total++;
  if (correct) {
    const bonus = Math.floor(gameState.streak / 3) * STREAK_BONUS;
    const earned = POINTS_CORRECT + bonus;
    gameState.score += earned;
    gameState.streak++;
    gameState.correct++;
    if (gameState.streak > gameState.bestStreak) gameState.bestStreak = gameState.streak;
    showFeedback("correct", p, earned);
  } else {
    gameState.score = Math.max(0, gameState.score + POINTS_WRONG);
    gameState.streak = 0;
    showFeedback("wrong", p);
  }
  gameState.idx++;
  updateScoreboard();
}

function showFeedback(type, paper, earned) {
  const fb = document.getElementById("quiz-feedback");
  if (!fb) return;
  hide("quiz-paper-card");
  show("quiz-feedback");
  fb.className = `game-feedback feedback-${type}`;
  const msgs = {
    correct: ["✅ Correct!", "🎯 Nice call!", "🔥 You're on fire!", "💡 Scholarly instincts!"],
    wrong: ["❌ Wrong call!", "😬 Oops!", "📉 The lab's reputation...", "🤦 Reviewer 2 called..."],
    miss: ["⏰ Too slow!", "😴 Fell asleep reviewing?", "🐢 Papers don't wait!"],
  };
  const msg = msgs[type][Math.floor(Math.random() * msgs[type].length)];
  const extra =
    type === "correct" && gameState.streak > 2
      ? `<div class="fb-streak">🔥 ${gameState.streak} streak! +${earned} pts</div>`
      : type === "correct"
        ? `<div class="fb-pts">+${earned} pts</div>`
        : "";
  fb.innerHTML = `
    <div class="fb-msg">${msg}</div>${extra}
    <div class="fb-paper">"${paper.title}"</div>
    <div class="fb-verdict">Correct answer: <strong>${paper.verdict.toUpperCase()}</strong></div>
  `;
  setTimeout(() => {
    if (!gameState?.running) return;
    hide("quiz-feedback");
    show("quiz-paper-card");
    nextPaper();
  }, 1000);
}

async function endGame() {
  if (!gameState) return;
  gameState.running = false;
  clearTimers();
  hide("quiz-paper-card");
  hide("quiz-feedback");

  const accuracy =
    gameState.total > 0 ? Math.round((gameState.correct / gameState.total) * 100) : 0;
  const rank = getRank(gameState.score);
  const over = document.getElementById("quiz-over-screen");
  if (over) {
    over.classList.remove("hidden");
    over.innerHTML = `
      <div class="game-over-emoji">${rank.emoji}</div>
      <h3 id="quiz-over-title">${rank.title}</h3>
      <div class="game-over-stats">
        <div class="game-over-stat"><span class="game-over-stat-label">Final Score</span><span class="game-over-stat-val">${gameState.score}</span></div>
        <div class="game-over-stat"><span class="game-over-stat-label">Correct</span><span class="game-over-stat-val">${gameState.correct}/${gameState.total}</span></div>
        <div class="game-over-stat"><span class="game-over-stat-label">Best Streak</span><span class="game-over-stat-val">${gameState.bestStreak}</span></div>
        <div class="game-over-stat"><span class="game-over-stat-label">Accuracy</span><span class="game-over-stat-val">${accuracy}%</span></div>
      </div>
      <p class="game-over-rank">${rank.desc}</p>
      <p class="game-daily-note">🗓️ That's your one game for today. See you tomorrow!</p>
    `;
  }

  // Save to localStorage
  localStorage.setItem(userKey(`quiz_played_${todayStr()}`), "1");
  saveLocalHistory("quiz", {
    score: gameState.score,
    correct: gameState.correct,
    total: gameState.total,
    bestStreak: gameState.bestStreak,
    accuracy,
  });
  setText("quiz-hiscore", getHiScore());

  // Save to backend
  try {
    await apiRequest("/games/scores", {
      method: "POST",
      body: JSON.stringify({
        game_type: "quiz",
        score: gameState.score,
        correct: gameState.correct,
        total: gameState.total,
        best_streak: gameState.bestStreak,
        won: gameState.score > 0 ? 1 : 0,
      }),
    });
    await loadGlobalLeaderboard("quiz");
  } catch {
    /* already played server-side or offline */
  }

  renderLocalHistory("quiz");
}

// ── Ranks ──────────────────────────────────────────────────────────────────
function getRank(score) {
  if (score >= 350)
    return {
      emoji: "🏆",
      title: "Chief Editor",
      desc: "You could run Nature. Or at least its spam filter.",
    };
  if (score >= 250) return { emoji: "🎓", title: "Senior Reviewer", desc: "Reviewer 2 fears you." };
  if (score >= 150)
    return { emoji: "🔬", title: "Associate Reviewer", desc: "Solid science. The lab is proud." };
  if (score >= 80)
    return { emoji: "📖", title: "Junior Reviewer", desc: "Still learning, but showing promise." };
  if (score >= 30)
    return { emoji: "🤔", title: "Confused Grad Student", desc: "Maybe read more papers first?" };
  return { emoji: "🐱", title: "Mr. Whiskers", desc: "Even the cat does better. No offense." };
}

// ── Leaderboard ────────────────────────────────────────────────────────────
async function loadGlobalLeaderboard(gameType) {
  const el = document.getElementById(`${gameType === "quiz" ? "quiz" : "wordle"}-global-lb`);
  if (!el) return;
  try {
    const entries = await apiRequest(`/games/leaderboard?game_type=${gameType}`);
    if (!entries.length) {
      el.innerHTML = '<p class="game-lb-empty">No scores yet — be the first!</p>';
      return;
    }
    el.innerHTML = entries
      .map(
        (e) => `
      <div class="game-lb-row">
        <span class="game-lb-rank">#${e.rank}</span>
        <span class="game-lb-name">${escHtml(e.user_name)}</span>
        <span class="game-lb-score">${e.score} pts</span>
        <span class="game-lb-detail">✅${e.correct}/${e.total} · 🔥${e.best_streak}</span>
        <span class="game-lb-date">${new Date(e.played_at).toLocaleDateString()}</span>
      </div>
    `
      )
      .join("");
  } catch {
    el.innerHTML = '<p class="game-lb-empty">Leaderboard unavailable.</p>';
  }
}

function renderLocalHistory(prefix) {
  const el = document.getElementById(`${prefix}-leaderboard-list`);
  if (!el) return;
  const hist = getLocalHistory(prefix);
  if (!hist.length) {
    el.innerHTML = '<p class="game-lb-empty">No games played yet.</p>';
    return;
  }
  el.innerHTML = hist
    .map(
      (h, i) => `
    <div class="game-lb-row">
      <span class="game-lb-rank">#${i + 1}</span>
      <span class="game-lb-score">${h.score} pts</span>
      <span class="game-lb-detail">${h.correct}/${h.total} · 🔥${h.bestStreak} · ${h.accuracy}%</span>
      <span class="game-lb-date">${h.date}</span>
    </div>
  `
    )
    .join("");
}

// ── Storage helpers ────────────────────────────────────────────────────────
function todayStr() {
  return new Date().toISOString().slice(0, 10);
}
// Scope every game-related localStorage key to the current user so that
// logging out and signing in as someone else gives a fresh slate.
function userScope() {
  return localStorage.getItem("r2r_user_id") || "anon";
}
function userKey(suffix) {
  return `${suffix}__${userScope()}`;
}
function getHiScore() {
  return parseInt(localStorage.getItem(userKey("quiz_hiscore")) || "0", 10);
}
function getLocalHistory(prefix) {
  try {
    return JSON.parse(localStorage.getItem(userKey(`${prefix}_history`)) || "[]");
  } catch {
    return [];
  }
}
function saveLocalHistory(prefix, entry) {
  const h = getLocalHistory(prefix);
  h.unshift({ ...entry, date: new Date().toLocaleDateString() });
  localStorage.setItem(userKey(`${prefix}_history`), JSON.stringify(h.slice(0, 7)));
  if (prefix === "quiz" && entry.score > getHiScore())
    localStorage.setItem(userKey("quiz_hiscore"), entry.score);
}

// ── Utilities ──────────────────────────────────────────────────────────────
function shuffle(arr) {
  return arr.sort(() => Math.random() - 0.5);
}
function updateScoreboard() {
  if (!gameState) return;
  setText("quiz-score", gameState.score);
  setText("quiz-streak", gameState.streak > 0 ? `${gameState.streak} 🔥` : "0");
  setText("quiz-correct", gameState.correct);
}
function clearTimers() {
  clearInterval(timerInterval);
  clearTimeout(paperTimeout);
  timerInterval = null;
  paperTimeout = null;
}
function show(id) {
  document.getElementById(id)?.classList.remove("hidden");
}
function hide(id) {
  document.getElementById(id)?.classList.add("hidden");
}
function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}
function escHtml(s) {
  const d = document.createElement("div");
  d.textContent = s || "";
  return d.innerHTML;
}

export {
  renderAlreadyPlayed,
  loadGlobalLeaderboard,
  getLocalHistory,
  renderLocalHistory,
  saveLocalHistory,
  todayStr,
  userKey,
};
