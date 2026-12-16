// CALBOT Web, 2027 preseason page. Reads the season's newest run (data.js) and
// draws: the range, the bets checked against the model, the histogram with the
// reader's own guess, and the season of the day. Nothing here simulates; every
// chance below is a count over the model's published distribution.

import { load, dataBase, pageSeason } from "./data.js";
import { aboutModel } from "./about.js";

const d3 = window.d3;
const HEX = ["#E5564A", "#2BA696", "#957BEA", "#6E9E33", "#3E8FDD"]; // bettor colors, fixed order
const TIE = "#B9B09A";
const INK = "#0F3341";
const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
const word = n => WORDS[n] ?? String(n);
const color = i => (i < 0 ? TIE : HEX[i % HEX.length]);
const pct = p => (p >= 0.995 && p < 1 ? ">99%" : p > 0 && p < 0.005 ? "<1%" : Math.round(p * 100) + "%");
const oneIn = p => `1 in ${Math.max(2, Math.round(1 / p)).toLocaleString("en-US")}`;
const mdate = (s, opts = { month: "short", day: "numeric" }) => new Date(s + "T12:00:00").toLocaleDateString("en-US", opts);
const andList = a => (a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1));

let D, dist, guesses, names;

// The run's final-total distribution as [{t, p}] over every total that came up.
function totals() {
  const h = D.hist[D.through];
  return h.probs.map((p, i) => ({ t: h.start + i, p }));
}

// Indices of the guesses closest to total t (more than one means a split pot).
function closestTo(t, gs) {
  const d = gs.map(g => Math.abs(g - t));
  const m = Math.min(...d);
  return d.flatMap((v, i) => (v === m ? [i] : []));
}

// Expected share of the pot for each guess in gs, over the distribution.
function shares(gs) {
  const s = gs.map(() => 0);
  for (const { t, p } of dist) {
    const w = closestTo(t, gs);
    for (const i of w) s[i] += p / w.length;
  }
  return s;
}

// The totals each guess wins outright: [lo, hi], with null for open ends.
function territory(i) {
  const own = [];
  for (let t = 0; t <= 120; t++) {
    const w = closestTo(t, guesses);
    if (w.length === 1 && w[0] === i) own.push(t);
  }
  if (!own.length) return null;
  const lo = own[0], hi = own.at(-1);
  return { lo: lo === 0 ? null : lo, hi: hi === 120 ? null : hi };
}

function terrText(r) {
  if (!r) return "only in a tie";
  if (r.lo === null) return `${r.hi} or fewer`;
  if (r.hi === null) return `${r.lo} or more`;
  return r.lo === r.hi ? `exactly ${r.lo}` : `${r.lo} to ${r.hi}`;
}

const atLeast = g => dist.reduce((a, d) => a + (d.t >= g ? d.p : 0), 0);
const atMost = g => dist.reduce((a, d) => a + (d.t <= g ? d.p : 0), 0);

function hero() {
  const p = D.pct[D.through];
  const above = guesses.filter(g => g > p.p50).length;
  const below = guesses.filter(g => g < p.p50).length;
  const k = guesses.length;
  $("range").innerHTML = `${p.p5}&ndash;${p.p95}`;
  $("rangeCap").innerHTML = `home runs in ${D.season}, the middle 90% of simulated seasons<span>The median is <b class="hl">${p.p50}</b>.</span>`;
  $("rangeWhy").innerHTML = rangeWhy(p);
  let h = `The model says ${p.p50}.`;
  if (above === k) h += ` All ${word(k)} guesses say more.`;
  else if (above > below) h += ` ${cap(word(above))} of ${word(k)} guesses say more.`;
  else if (below > above) h += ` ${cap(word(below))} of ${word(k)} guesses say fewer.`;
  $("headline").textContent = h;
}

// Why the range is wide, from the run's model block. The width is mostly the model's
// loose playing-time belief, which every hitter gets; the newest season moves the middle.
function rangeWhy(p) {
  const ss = D.model?.seasons ?? [];
  if (ss.length < 2) return "";
  const [nw, old] = ss, rate = x => x.hr / x.pa;
  const share = nw.weight / old.weight === 2 ? "twice as much as" : `${nw.weight}:${old.weight} against`;
  return `That&rsquo;s a wide range, and not only because of his ${nw.season}. ` +
    `The model is unsure about every hitter&rsquo;s playing time, since one injury can wipe out a season, ` +
    `so the low end runs ${p.p5 <= 5 ? "close to zero" : "low"}. ` +
    `His ${nw.season} matters most for the middle: it counts ${share} the ${old.hr}, ` +
    `which pulls the median ${rate(nw) < rate(old) ? "down" : "up"} to ${p.p50}.`;
}

function dek(prev) {
  const m = D.model;
  let s = `The group chat has made its ${D.season} picks for Cal Raleigh&rsquo;s home runs. `;
  if (m) {
    const used = m.seasons.map(x => `<b>${x.season}</b> (${x.hr} in ${x.pa} plate appearances)`);
    const w = m.seasons.map(x => x.weight);
    s += `CALBOT starts from a blend of ${andList(used)}` +
      (w.length > 1 && w[0] !== w[1] ? `, the newer season counting ${w[0] / w[1] === 2 ? "twice as much" : `${w[0]}:${w[1]}`}` : "") +
      `, pulled toward the league average. ` +
      (prev && m.seasons.some(x => x.season === prev.season) ? `So the ${prev.total} counts, but it doesn&rsquo;t get the last word.` : "");
    $("modelNote").textContent = aboutModel(m);
  }
  $("dek").innerHTML = s;
}

// The report card: how the model did on past seasons (backtest.json).
function report(bt) {
  if (!bt) {
    $("report").hidden = true;
    return;
  }
  const A = bt.train, B = bt.test;
  $("reportDek").innerHTML = `Before the model got a vote on ${D.season}, it projected ${A.n + B.n} past seasons of the game&rsquo;s top home run hitters from before Opening Day. ` +
    `Its settings were picked on ${bt.train_seasons[0]} to ${bt.train_seasons.at(-1)}; ${bt.test_seasons[0]} to ${bt.test_seasons.at(-1)} were held back to check it.`;
  const rows = [
    ["90% ranges that caught the real total", pct(A.cover_90), pct(B.cover_90), "about 90%"],
    ["50% ranges that caught it", pct(A.cover_50), pct(B.cover_50), "about 50%"],
    ["Median missed by, on average", A.median_error.toFixed(1), B.median_error.toFixed(1), "as few home runs as possible"],
  ];
  $("reportTable").querySelector("tbody").innerHTML = rows.map(r =>
    `<tr><td>${r[0]}</td><td class="num">${r[1]}</td><td class="num">${r[2]}</td><td class="goal">${r[3]}</td></tr>`).join("");

  const verdict = c => (c > 0.93 ? "a little too cautious" : c < 0.87 ? "a little too sure of itself" : "close to honest");
  $("reportRead").innerHTML = `On the seasons it never saw, the model was ${verdict(B.cover_90)}: its 90% ranges caught ${pct(B.cover_90)} of real totals. ` +
    `On the seasons it was tuned on, ${pct(A.cover_90)}. A range that&rsquo;s too wide is the safer mistake, but it&rsquo;s still a mistake, ` +
    `and most of the width is playing time: about one top hitter in eight plays less than half the next season.`;

  const cal = bt.rows.filter(r => r.id === 663728).sort((a, b) => a.season - b.season);
  if (cal.length) {
    $("calRows").innerHTML = `<b>Cal in the backtest.</b> ` + cal.map(r =>
      `${r.season}: the model said ${r.p5}&ndash;${r.p95}; he hit <b>${r.actual}</b>.`).join(" ");
  }
  $("reportNote").innerHTML = `${esc(cap(bt.selection))}. ${bt.simulations.toLocaleString("en-US")} simulations each; model ${esc(bt.model_version)}.`;
  pitChart(bt);
}

function pitChart(bt) {
  const el = $("pit");
  el.innerHTML = "";
  const W = el.clientWidth || 480, H = 220, m = { t: 12, r: 8, b: 26, l: 8 };
  const pit = bt.test.pit;
  const x = d3.scaleBand().domain(d3.range(pit.length)).range([m.l, W - m.r]).padding(0.2);
  const y = d3.scaleLinear().domain([0, Math.max(d3.max(pit), 0.12)]).nice().range([H - m.b, m.t]);
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${W} ${H}`).attr("width", "100%").attr("role", "img")
    .attr("aria-label", "Where real totals landed inside the model's projections, by tenth, on the held-out seasons. An honest forecast is flat at 10%.");
  svg.append("g").selectAll("rect").data(pit).join("rect")
    .attr("x", (d, i) => x(i)).attr("width", x.bandwidth()).attr("y", d => y(d)).attr("height", d => y(0) - y(d)).attr("fill", INK)
    .append("title").text((d, i) => `${pct(d)} of real totals in tenth ${i + 1}`);
  svg.append("line").attr("x1", m.l).attr("x2", W - m.r).attr("y1", y(1 / pit.length)).attr("y2", y(1 / pit.length))
    .attr("stroke", "#B0362B").attr("stroke-width", 1.5).attr("stroke-dasharray", "5 4");
  svg.append("text").attr("class", "pit-lab").attr("x", m.l).attr("y", H - 6).text("Real total far below the projection");
  svg.append("text").attr("class", "pit-lab").attr("x", W - m.r).attr("y", H - 6).attr("text-anchor", "end").text("far above");
}

function betcard() {
  const w = D.odds[D.through];
  const fav = w.indexOf(Math.max(...w));
  const p50 = D.pct[D.through].p50;
  const rows = D.bettors.map((b, i) => {
    let read;
    if (b.guess > p50) {
      const r = atLeast(b.guess);
      read = r ? `He gets to ${b.guess} in ${pct(r)} of simulated seasons${r < 0.05 ? ` (${oneIn(r)})` : ""}.` : `Not one simulated season gets to ${b.guess}.`;
    } else if (b.guess < p50) {
      const r = atMost(b.guess);
      read = `He finishes at ${b.guess} or fewer in ${pct(r)} of simulated seasons.`;
    } else {
      read = "Right on the model&rsquo;s median.";
    }
    if (i === fav) read = `<b>The favorite.</b> ${read}`;
    else if (w[i] > 0 && w[i] < 0.05) read += ` Wins about ${oneIn(w[i])} times.`;
    return `<tr class="${i === fav ? "fav" : ""}">
      <td class="c-who"><span class="who"><i style="background:${color(i)}"></i><b>${esc(b.name)}</b><span class="gs">${b.guess}</span></span></td>
      <td class="terr">Wins if he hits ${terrText(territory(i))}</td>
      <td class="c-pc"><span class="pc">${pct(w[i])}</span><span class="bar"><i style="width:${w[i] * 100}%;background:${color(i)}"></i></span></td>
      <td class="read">${read}</td></tr>`;
  });
  $("betcard").querySelector("tbody").innerHTML = rows.join("");
}

function histogram(mine) {
  const el = $("hist");
  el.innerHTML = "";
  const W = el.clientWidth || 520, H = 320, m = { t: 56, r: 14, b: 34, l: 14 };
  const gs = mine == null ? guesses : [...guesses, mine];
  const lo = Math.min(dist[0].t, ...gs) - 1, hi = Math.max(dist.at(-1).t, ...gs) + 1;
  const x = d3.scaleBand().domain(d3.range(lo, hi + 1)).range([m.l, W - m.r]).padding(0.12);
  const y = d3.scaleLinear().domain([0, d3.max(dist, d => d.p)]).nice().range([H - m.b, m.t]);
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${W} ${H}`).attr("width", "100%")
    .attr("role", "img").attr("aria-label", `Simulated ${D.season} final totals from ${dist[0].t} to ${dist.at(-1).t}, colored by whose guess wins there.`);
  svg.append("g").selectAll("rect").data(dist).join("rect")
    .attr("x", d => x(d.t)).attr("width", x.bandwidth()).attr("y", d => y(d.p)).attr("height", d => y(0) - y(d.p))
    .attr("fill", d => { const w = closestTo(d.t, gs); return w.length === 1 ? (w[0] >= guesses.length ? INK : color(w[0])) : TIE; })
    .append("title").text(d => `${d.t} home runs: ${(d.p * 100).toFixed(1)}% of simulations`);
  const every = (hi - lo) / (W / 40) > 5 ? 10 : 5;
  svg.append("g").attr("class", "axis").attr("transform", `translate(0,${H - m.b})`)
    .call(d3.axisBottom(x).tickValues(d3.range(lo, hi + 1).filter(t => t % every === 0)).tickSizeOuter(0));
  // Guess markers. Each label takes the first row (of three) where it clears the
  // labels already placed, so close guesses don't collide.
  const marks = gs.map((g, i) => ({ g, i, mine: i >= guesses.length })).sort((a, b) => a.g - b.g);
  const rowEnds = [-Infinity, -Infinity, -Infinity];
  marks.forEach(d => {
    const cx = x(d.g) + x.bandwidth() / 2;
    const text = d.mine ? `You ${d.g}` : `${names[d.i]} ${d.g}`;
    const half = text.length * 3.6;
    let row = rowEnds.findIndex(end => cx - half > end + 6);
    if (row < 0) row = rowEnds.indexOf(Math.min(...rowEnds));
    rowEnds[row] = cx + half;
    d.text = text;
    const ty = m.t - 6 - row * 16;
    svg.append("line").attr("x1", cx).attr("x2", cx).attr("y1", ty + 4).attr("y2", H - m.b)
      .attr("stroke", d.mine ? INK : color(d.i)).attr("stroke-width", d.mine ? 2.5 : 2).attr("stroke-dasharray", d.mine ? "5 4" : null);
    const anchor = cx - half < 0 ? "start" : cx + half > W ? "end" : "middle";
    svg.append("text").attr("class", "hist-lab" + (d.mine ? " mine" : "")).attr("x", cx).attr("y", ty).attr("text-anchor", anchor)
      .text(d.text);
  });
  $("histCap").textContent = `Simulated final totals for ${D.season}, ${D.simulations.toLocaleString("en-US")} seasons`;
}

function whereRead() {
  const p = D.pct[D.through];
  const top = dist.reduce((a, d) => (d.p > a.p ? d : a));
  $("whereRead").innerHTML = `The single most common finish is ${top.t}, in ${pct(top.p)} of seasons. ` +
    `Half of all simulated seasons end between ${dist.find(d => atMost(d.t) >= 0.25).t} and ${dist.find(d => atMost(d.t) >= 0.75).t}.` +
    (p.p95 < Math.max(...guesses) ? ` The highest guess, ${Math.max(...guesses)}, is past where 95% of seasons stop.` : "");
}

function yourGuess(g) {
  const base = shares(guesses);
  const withYou = shares([...guesses, g]);
  const you = withYou.at(-1);
  const drops = base.map((s, i) => ({ i, d: s - withYou[i] })).sort((a, b) => b.d - a.d);
  let out = `Guessing <b>${g}</b> would win the pot in <b>${pct(you)}</b> of simulated seasons`;
  if (guesses.includes(g)) out += `, splitting it with ${andList(guesses.flatMap((x, i) => (x === g ? [esc(names[i])] : [])))} every time`;
  else if (drops[0].d > 0.005) out += `, most of it taken from ${esc(names[drops[0].i])} (down ${Math.round(drops[0].d * 100)} points)`;
  $("yoursOut").innerHTML = out + ".";
  histogram(g);
}

function setupGuess() {
  const form = $("yours"), input = $("guess"), err = $("yoursErr");
  const submit = raw => {
    const g = Number(raw);
    if (raw === "" || !Number.isInteger(g) || g < 0 || g > 80) {
      err.textContent = "Enter a whole number from 0 to 80.";
      return;
    }
    err.textContent = "";
    const u = new URL(location.href);
    u.searchParams.set("guess", g);
    history.replaceState(null, "", u);
    yourGuess(g);
  };
  form.addEventListener("submit", ev => { ev.preventDefault(); submit(input.value.trim()); });
  input.addEventListener("input", () => (err.textContent = ""));
  const q = new URLSearchParams(location.search).get("guess");
  if (q !== null) { input.value = q; submit(q.trim()); }
}

function seasonOfTheDay(past) {
  const s = D.sotd;
  if (!s) {
    $("sotd").hidden = true;
    return;
  }
  const who = s.closest.map(esc);
  $("sotdDate").textContent = mdate(s.date, { month: "long", day: "numeric", year: "numeric" });
  $("sotdTitle").textContent = `Cal hits ${s.total} and ${andList(s.closest)} ${s.closest.length > 1 ? "split" : "wins"} the pot`;
  let sub = `${mdate(s.date)} draw from the ${s.season} projection. ` +
    (s.rarity.within_2 > 0 ? `About ${oneIn(s.rarity.within_2)} simulated seasons end within two of this.` : "No other simulated season ends within two of this.");
  const above = 1 - s.rarity.at_or_below;
  if (s.rarity.at_or_below <= 0.05) sub += ` A ${oneIn(s.rarity.at_or_below)} slump: that few seasons end this low.`;
  else if (above <= 0.05) sub += above > 0 ? ` A ${oneIn(above)} heater: that few seasons end higher.` : " No simulated season ends higher.";
  $("sotdSub").innerHTML = sub;

  $("months").querySelector("tbody").innerHTML = s.months.map(m => {
    const name = new Date(m.month + "-15T12:00:00").toLocaleDateString("en-US", { month: "long" });
    const label = m.month.endsWith("-04") && s.games.some(g => g.date.slice(5, 7) === "03") ? "March and April" : name;
    const sits = m.played < m.games ? [`Sits ${m.games - m.played} of ${m.games} games.`] : [];
    const notes = [...m.notes, ...sits].map(n => `<p>${esc(n)}</p>`).join("");
    return `<tr><td>${label}</td><td class="num">${m.hr}</td><td class="num">${m.cum_hr}</td><td class="note">${notes}</td></tr>`;
  }).join("");

  pathChart(s);
  $("sotdMeta").innerHTML = `Seed <code>${s.seed}</code> (from the date), model ${esc(s.model_version)}, data snapshot <code>${s.data_hash.slice(0, 12)}</code>, run <code>${esc(s.run_id)}</code>. ` +
    `Same date, version and data always give this season.`;

  const days = (past?.days || []).filter(d => d.season === s.season).slice().reverse();
  if (days.length > 1) {
    $("pastList").innerHTML = days.map(d => `<li>${mdate(d.date)}: <b>${d.total}</b>, ${esc(andList(d.closest))}</li>`).join("");
  } else {
    $("sotdPast").hidden = true;
  }
}

function pathChart(s) {
  const el = $("path");
  el.innerHTML = "";
  const W = el.clientWidth || 520, H = 280, m = { t: 12, r: 92, b: 30, l: 30 };
  const top = Math.max(s.total, ...guesses) + 2;
  const x = d3.scaleLinear().domain([0, s.games.length]).range([m.l, W - m.r]);
  const y = d3.scaleLinear().domain([0, top]).nice().range([H - m.b, m.t]);
  const svg = d3.select(el).append("svg").attr("viewBox", `0 0 ${W} ${H}`).attr("width", "100%")
    .attr("role", "img").attr("aria-label", `Today's simulated season: ${s.total} home runs, game by game, with each guess as a dashed line.`);
  svg.append("g").attr("class", "grid").selectAll("line").data(y.ticks(5)).join("line")
    .attr("x1", m.l).attr("x2", W - m.r).attr("y1", d => y(d)).attr("y2", d => y(d));
  svg.append("g").attr("class", "axis").attr("transform", `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(0)).call(g => g.select(".domain").remove());
  // Month ticks along the bottom (March folds into April, as in the table).
  const starts = [];
  s.games.forEach((g, i) => {
    const mo = g.date.slice(5, 7) === "03" ? "04" : g.date.slice(5, 7);
    if (!starts.length || starts.at(-1).mo !== mo) starts.push({ mo, i });
  });
  svg.append("g").attr("class", "axis").selectAll("text").data(starts).join("text")
    .attr("x", (d, k) => x(((starts[k + 1]?.i ?? s.games.length) + d.i) / 2)).attr("y", H - 8).attr("text-anchor", "middle")
    .text(d => new Date(`2027-${d.mo}-15T12:00:00`).toLocaleDateString("en-US", { month: "short" }));
  // The guesses, ruled in.
  const labs = guesses.map((g, i) => ({ g, i, y: y(g) })).sort((a, b) => a.y - b.y);
  for (let k = 1; k < labs.length; k++) labs[k].y = Math.max(labs[k].y, labs[k - 1].y + 15);
  labs.forEach(d => {
    svg.append("line").attr("class", "path-guess").attr("x1", m.l).attr("x2", W - m.r).attr("y1", y(d.g)).attr("y2", y(d.g)).attr("stroke", color(d.i));
    svg.append("text").attr("class", "path-lab").attr("x", W - m.r + 6).attr("y", d.y + 4).text(`${names[d.i]} ${d.g}`);
  });
  const pts = [{ i: 0, c: 0 }, ...s.games.map((g, i) => ({ i: i + 1, c: g.cum_hr }))];
  svg.append("path").attr("class", "path-line").attr("d", d3.line().curve(d3.curveStepAfter).x(d => x(d.i)).y(d => y(d.c))(pts));
  svg.append("circle").attr("cx", x(s.games.length)).attr("cy", y(s.total)).attr("r", 5).attr("fill", INK);
}

function showAlert(text, items) {
  const a = document.createElement("div");
  a.className = "alert";
  a.setAttribute("role", "status");
  a.innerHTML = `<b>${esc(text)}</b>` + (items?.length ? `<ul>${items.map(i => `<li>${esc(i)}</li>`).join("")}</ul>` : "");
  $("alerts").append(a);
}

async function main() {
  const season = pageSeason();
  let past = null, prev = null;
  try {
    D = await load();
  } catch (e) {
    console.error(e);
    showAlert("The model's outputs didn't load.", [String(e.message || e), `Looked in ${dataBase()}`]);
    $("dek").textContent = "";
    return;
  }
  // Optional extras: the daily history, and last completed season's total for the dek.
  const base = dataBase();
  const getOptional = f => fetch(base + f, { cache: "no-cache" }).then(r => (r.ok ? r.json() : null)).then(d => (d?.schema === 1 ? d : null)).catch(() => null);
  const prevSeasonFor = D.model?.seasons?.[0]?.season ? D.model.seasons[0].season - 1 : null;
  let bt;
  [past, prev, bt] = await Promise.all([
    getOptional("seasons_of_the_day.json"),
    prevSeasonFor ? load(base, prevSeasonFor).then(P => (P.complete ? { season: P.season, total: P.finalTotal } : null)).catch(() => null) : null,
    getOptional("backtest.json"),
  ]);
  if (D.problems.length) {
    console.error("data checks failed", D.problems);
    showAlert("These numbers failed the page's checks, so treat them with suspicion:", D.problems);
  }
  window.CALBOT = D;
  dist = totals();
  guesses = D.bettors.map(b => b.guess);
  names = D.bettors.map(b => b.name);
  document.querySelectorAll('[data-f="season"]').forEach(el => (el.textContent = season ?? D.season));
  document.querySelectorAll('[data-f="sims"]').forEach(el => (el.textContent = D.simulations.toLocaleString("en-US")));
  hero();
  dek(prev);
  betcard();
  whereRead();
  histogram(null);
  setupGuess();
  seasonOfTheDay(past);
  window.CALBOT_BT = bt;
  report(bt);
  $("meta").innerHTML = `Model run <code>${esc(D.runId)}</code>, CALBOT model ${esc(D.meta.model_version)}, ` +
    `${D.simulations.toLocaleString("en-US")} simulations, data snapshot <code>${D.meta.data_hash.slice(0, 12)}</code>.`;
  let t;
  window.addEventListener("resize", () => {
    clearTimeout(t);
    t = setTimeout(() => {
      const g = new URLSearchParams(location.search).get("guess");
      histogram(g === null ? null : Number(g));
      if (D.sotd) pathChart(D.sotd);
      if (document.getElementById("pit").firstChild && window.CALBOT_BT) pitChart(window.CALBOT_BT);
    }, 150);
  });
}

main();
