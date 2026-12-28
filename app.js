"use strict";
const OUTCOMES = ["fall_back", "re-peek", "hold", "rotate", "die"];
const LABELS = { fall_back: "Reposition", "re-peek": "Re-peek", hold: "Hold",
  rotate: "Rotate", die: "Die", unknown: "Unknown" };
let pack = null;
const MAPS = {
  haven: { name: "Haven", pack: "public/haven_pack.json",
           image: "public/haven.png" },
  ascent: { name: "Ascent", pack: "public/ascent_pack.json",
            image: "public/ascent.png" },
};
let currentMap = "haven";
const agentName = a => a.charAt(0).toUpperCase() + a.slice(1);
let tilted = false;
let clockT = 8;
let anchorIdx = 0;
let playTimer = null;
const minimap = new Image();
minimap.src = MAPS.haven.image;

function currentProfile() {
  const slice = document.getElementById("slice").value;
  const player = document.getElementById("player").value;
  if (slice === "player") return [player, pack.players[player]];
  if (slice === "baseline") return [`${pack.map} baseline`, pack.baseline];
  const [kind, name] = slice.split(/-(.+)/);
  if (kind === "agent")
    return [`Agent: ${agentName(name)}`, pack.by_agent[name]];
  const source = kind === "side" ? pack.by_side
    : kind === "circuit" ? pack.by_circuit : pack.by_armor;
  return [`${name} baseline`, source[name]];
}


const CALLOUT_SHORT = {
  "Attacker Side Spawn": "Attacker Spawn",
  "Defender Side Spawn": "Defender Spawn",
};
const LABEL_SIDE = {
  "A Garden": "right", "A Lobby": "left", "A Sewer": "left",
  "Attacker Side Spawn": "left", "C Cubby": "right",
  "C Lobby": "right", "Mid Courtyard": "lower-left", "Mid Window": "upper-right",
  "Mid Doors": "right",
  // Ascent close pairs: A Window/A Garden, Mid Pizza/Mid Market,
  // Mid Courtyard/Mid Bottom, B Main/B Site.
  "A Wine": "left", "A Window": "left", "A Garden": "right",
  "Mid Pizza": "upper-left", "Mid Market": "lower-left",
  "Mid Bottom": "right", "B Site": "lower-left", "B Main": "right",
  "B Boat House": "right",
};

function drawCalloutLabels(ctx, points, W, H) {
  // Place each label on the side with the least collision, so close
  // callouts (Mid Courtyard / Mid Window) never write over each other.
  const placed = [];
  const ordered = [...points].sort((a, b) =>
    (b.hot - a.hot) || (b.is_site - a.is_site));
  for (const c of ordered) {
    const text = CALLOUT_SHORT[c.callout] || c.callout;
    ctx.font = c.hot ? "700 15px system-ui" : "600 13px system-ui";
    const w = ctx.measureText(text).width, h = c.hot ? 19 : 17;
    const gap = 9 + (c.clearance || 0);
    const spots = {
      right: [c.x + gap, c.y - h / 2],
      left: [c.x - gap - w, c.y - h / 2],
      above: [c.x - w / 2, c.y - gap - h],
      below: [c.x - w / 2, c.y + gap],
      "upper-right": [c.x + gap, c.y - gap - h],
      "lower-right": [c.x + gap, c.y + gap],
      "upper-left": [c.x - gap - w, c.y - gap - h],
      "lower-left": [c.x - gap - w, c.y + gap],
    };
    const preferred = LABEL_SIDE[c.callout] || "right";
    // Branch destinations keep their preferred side: the endpoint dot
    // and arrow land on the callout centre, so flipping sides for a
    // small label overlap puts the text under the branch (B Site).
    const names = c.clearance > 0 && c.callout !== undefined && preferred
      ? [preferred]
      : [preferred, ...Object.keys(spots).filter(n => n !== preferred)];
    let best = null;
    for (const name of names) {
      let [x, y] = spots[name];
      x = Math.max(4, Math.min(x, W - w - 4));
      y = Math.max(4, Math.min(y, H - h - 4));
      let score = name === preferred ? 0 : 40;
      for (const b of placed) {
        const ox = Math.min(x + w, b.x + b.w) - Math.max(x, b.x);
        const oy = Math.min(y + h, b.y + b.h) - Math.max(y, b.y);
        if (ox > 0 && oy > 0) score += ox * oy;
      }
      if (!best || score < best.score) best = { x, y, score };
      if (score === 0) break;
    }
    const { x, y } = best;
    placed.push({ x, y, w, h });
    // Every label gets a dark pill: grey text on the grey minimap
    // was too faint to read in the flat calibrated view.
    ctx.fillStyle = c.hot ? "rgba(0,0,0,.82)" : "rgba(0,0,0,.66)";
    ctx.beginPath();
    ctx.roundRect(x - 5, y - 2, w + 10, h + 3, 6);
    ctx.fill();
    if (c.is_site) { ctx.fillStyle = "#ff4655"; ctx.fillRect(x - 5, y - 2, 3, h + 3); }
    ctx.fillStyle = "#fff";
    ctx.fillText(text, x, y + h - 4);
  }
}

function drawCanvas(profile) {
  const canvas = document.getElementById("haven-canvas");
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height;
  ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);
  if (minimap.complete && minimap.naturalWidth > 0) ctx.drawImage(minimap, 0, 0, W, H);
  ctx.fillStyle = "rgba(5,8,14,.20)"; ctx.fillRect(0, 0, W, H);
  drawSectorTint(ctx, W, H);
  const vig = ctx.createRadialGradient(W/2, H/2, W*.32, W/2, H/2, W*.72);
  vig.addColorStop(0, "rgba(0,0,0,0)"); vig.addColorStop(1, "rgba(0,0,0,.38)");
  ctx.fillStyle = vig; ctx.fillRect(0, 0, W, H);
  const byCallout = {};
  for (const c of pack.callouts) byCallout[c.callout] = c;
  drawBranches(ctx, W, H, profile);
  const active = new Set();
  for (const [label] of profile.top_transitions || [])
    label.split(" -> ").forEach(x => active.add(x));
  for (const [callout] of profile.same_zone_holds || []) active.add(callout);
  const labelPoints = [];
  for (const c of pack.callouts) {
    const x = c.u * W, y = c.v * H;
    const hot = c.is_site || active.has(c.callout);
    ctx.fillStyle = c.is_site ? "#ff4655" : "#e8ecf3";
    ctx.globalAlpha = hot ? 1 : 0.45;
    ctx.beginPath(); ctx.arc(x, y, c.is_site ? 6 : 4, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 1;
    const rep = currentReplay(profile);
    // Clear the anchor rings and any branch destination badge, so a
    // site label (Ascent B Site) is never written under a count badge.
    const isDest = rep && clockT >= 0 && rep.branches.some(
      b => !b.same_zone && b.to_callout === c.callout);
    const clearance = rep && c.callout === rep.anchor_callout && clockT >= 0
      ? 18 + rep.branches.filter(b => b.same_zone).length * 13
      : isDest ? 36 : 0;
    labelPoints.push({ ...c, x, y, hot, clearance });
  }
  drawCalloutLabels(ctx, labelPoints, W, H);
  if (Math.abs(clockT) < 0.35) {
    ctx.strokeStyle = "#ff4655"; ctx.lineWidth = 4;
    ctx.beginPath(); ctx.arc((currentReplay(profile)?.u ?? .5) * W, (currentReplay(profile)?.v ?? .5) * H, 46, 0, Math.PI * 2); ctx.stroke();
    ctx.font = "700 20px system-ui"; ctx.fillStyle = "#fff";
    ctx.fillText("FIRST CONTACT", (currentReplay(profile)?.u ?? .5) * W - 78, (currentReplay(profile)?.v ?? .5) * H - 58);
  }
}

const SECTOR_TINT = { A: "rgba(255,70,85,.10)", B: "rgba(251,191,36,.10)",
  C: "rgba(45,212,191,.10)", Mid: "rgba(129,140,248,.12)" };
let tintCanvas = null;
function drawSectorTint(ctx, W, H) {
  // Nearest-anchor sector tint (Voronoi), not architectural borders.
  if (!tintCanvas) {
    const S = 180;
    tintCanvas = document.createElement("canvas");
    tintCanvas.width = S; tintCanvas.height = S;
    const tctx = tintCanvas.getContext("2d");
    const img = tctx.createImageData(S, S);
    const rgb = { A:[255,70,85], B:[251,191,36], C:[45,212,191],
      Mid:[129,140,248] };
    for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
      let best = null, bestD = 1e9;
      for (const c of pack.callouts) {
        if (!rgb[c.sector]) continue;
        const d = (c.u * S - x) ** 2 + (c.v * S - y) ** 2;
        if (d < bestD) { bestD = d; best = c.sector; }
      }
      const i = (y * S + x) * 4;
      if (best) { img.data.set([...rgb[best], 18], i); }
    }
    tctx.putImageData(img, 0, 0);
  }
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(tintCanvas, 0, 0, W, H);
  ctx.font = "600 13px system-ui"; ctx.fillStyle = "rgba(255,255,255,.55)";
  ctx.fillText("nearest-anchor sector", 14, H - 14);
}

function drawAim(ctx, W, H, profile) {
  // Aggregate aim arrows: consistent direction only (n>=3, R>=0.5),
  // 5 m world stub projected through swapped UV in the pack builder.
  for (const a of profile.aim_arrows || []) {
    if (a.median_dt_s != null && clockT < a.median_dt_s) continue;
    const x1 = a.u * W, y1 = a.v * H, x2 = a.u2 * W, y2 = a.v2 * H;
    const grad = ctx.createLinearGradient(x1, y1, x2, y2);
    grad.addColorStop(0, a.side === "ally" ? "#38bdf8" : "#f472b6");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    const fade = a.median_dt_s == null ? 1
      : Math.max(0, Math.min(1, (clockT - a.median_dt_s) / 0.6));
    ctx.save(); ctx.globalAlpha = 0.25 + 0.75 * fade;
    ctx.strokeStyle = grad; ctx.lineWidth = 4; ctx.lineCap = "round";
    ctx.shadowColor = a.side === "ally" ? "#38bdf8" : "#f472b6";
    ctx.shadowBlur = 8;
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    const ang = Math.atan2(y2 - y1, x2 - x1);
    ctx.fillStyle = a.side === "ally" ? "#38bdf8" : "#f472b6";
    ctx.beginPath(); ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - 11 * Math.cos(ang - .45), y2 - 11 * Math.sin(ang - .45));
    ctx.lineTo(x2 - 11 * Math.cos(ang + .45), y2 - 11 * Math.sin(ang + .45));
    ctx.closePath(); ctx.fill();
    ctx.fillStyle = "#fff";
    ctx.beginPath(); ctx.arc(x1, y1, 4, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
  }
  for (const m of profile.cast_markers || []) {
    if (m.median_dt_s != null && clockT < m.median_dt_s) continue;
    ctx.strokeStyle = m.side === "ally" ? "rgba(56,189,248,.85)" : "rgba(244,114,182,.85)"; ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.arc(m.u * W, m.v * H, 7, 0, Math.PI * 2); ctx.stroke();
  }
}

// Tilted tactical plane: honest 3D camera over a flat verified
// minimap (z=0, zero fake walls). Movement stays flat because
// snapshot height is not in the feed. Only supplement cast
// points and aim rays elevate, by height vs callout anchor.
function project3d(u, v, heightM, W, H) {
  const tilt = 0.62; // radians about x-axis
  const scale = W * 0.96;
  const x = (u - 0.5) * scale;
  const yPlane = (v - 0.5) * scale;
  const z = (heightM || 0) / 133 * scale; // map UV span ~133 m
  const y = yPlane * Math.cos(tilt) - z * Math.sin(tilt);
  const depth = yPlane * Math.sin(tilt) + z * Math.cos(tilt);
  const persp = 1 + depth / (W * 2.4);
  return [W / 2 + x * persp, H * 0.50 + y * persp];
}

function drawTilted(ctx, W, H, profile) {
  ctx.fillStyle = "#05070a"; ctx.fillRect(0, 0, W, H);
  // Warp minimap in horizontal strips onto the z=0 plane.
  if (minimap.complete && minimap.naturalWidth > 0) {
    const strips = 72;
    for (let i = 0; i < strips; i++) {
      const v0 = i / strips, v1 = (i + 1) / strips;
      const [x0, y0] = project3d(0, v0, 0, W, H);
      const [x1] = project3d(1, v0, 0, W, H);
      const [, y1] = project3d(0, v1, 0, W, H);
      ctx.drawImage(minimap, 0, v0 * minimap.height,
        minimap.width, minimap.height / strips + 1,
        x0, y0, x1 - x0, Math.max(1, y1 - y0 + 1));
    }
  }
  const byCallout = {};
  for (const c of pack.callouts) byCallout[c.callout] = c;
  // All-anchor transitions, neutral so outcome colours stay readable.
  for (const [label, count] of clockT >= 0 ? (profile.top_transitions || []) : []) {
    const [from, to] = label.split(" -> ");
    const a = byCallout[from], b = byCallout[to];
    if (!a || !b) continue;
    ctx.strokeStyle = "rgba(255,255,255,.28)";
    ctx.lineWidth = 1 + Math.min(4, count / 3);
    ctx.beginPath();
    for (let t = 0; t <= 1.001; t += 0.05) {
      const u = a.u + (b.u - a.u) * t;
      const v = a.v + (b.v - a.v) * t;
      const [x, y] = project3d(u, v, 0, W, H);
      t === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  const labelPoints = [];
  for (const c of pack.callouts) {
    const [x, y] = project3d(c.u, c.v, 0, W, H);
    ctx.fillStyle = c.is_site ? "#ff4655" : "#e8ecf3";
    ctx.beginPath(); ctx.arc(x, y, c.is_site ? 5 : 3, 0, Math.PI * 2);
    ctx.fill();
    labelPoints.push({ ...c, x, y, hot: c.is_site });
  }
  drawCalloutLabels(ctx, labelPoints, W, H);
  // Elevated supplement casts: stem from plane to cast height,
  // then the aim ray stub at that height.
  for (const a of profile.aim_arrows || []) {
    if (a.median_dt_s != null && clockT < a.median_dt_s) continue;
    const adj = a.height_above_standing_m || 0;
    const h = Math.abs(adj) >= 1.5 ? Math.max(0, adj) : 0;
    const [gx, gy] = project3d(a.u, a.v, 0, W, H);
    const [x1, y1] = project3d(a.u, a.v, h, W, H);
    const [x2, y2] = project3d(a.u2, a.v2, h, W, H);
    ctx.strokeStyle = "rgba(255,255,255,.45)"; ctx.lineWidth = 1.5;
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(gx, gy); ctx.lineTo(x1, y1); ctx.stroke();
    ctx.setLineDash([]);
    const grad = ctx.createLinearGradient(x1, y1, x2, y2);
    grad.addColorStop(0, a.side === "ally" ? "#38bdf8" : "#f472b6");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    ctx.strokeStyle = grad; ctx.lineWidth = 4; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    ctx.fillStyle = "#fff";
    ctx.beginPath(); ctx.arc(x1, y1, 4, 0, Math.PI * 2); ctx.fill();
    if (h >= 1) {
      ctx.font = "600 12px system-ui"; ctx.fillStyle = "#fff";
      ctx.fillText(`+${adj} m above standing vs ${a.callout}`,
        x1 + 8, y1 - 6);
    }
  }
  const rep = currentReplay(profile);
  if (rep && clockT >= 0) for (const [bi, b] of rep.branches.entries()) {
    const prog = (b.median_first_move_s==null||b.median_end_s==null) ? 1 : Math.max(0, Math.min(1,(clockT-b.median_first_move_s)/Math.max(0.5,b.median_end_s-b.median_first_move_s)));
    const color = BRANCH_COLORS[b.outcome] || "#fff";
    // Honest 3D: arc height encodes the real branch count.
    // Height is a data scale, not player height or a wall.
    const arcH = Math.min(26, 5 + Math.sqrt(b.count) * 3.5);
    const [x1, y1] = project3d(rep.u, rep.v, 0, W, H);
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = 3 + Math.min(5, b.count / 3);
    ctx.lineCap = "round";
    ctx.shadowColor = color; ctx.shadowBlur = 8;
    ctx.beginPath();
    if (b.same_zone) {
      const r = 22 + bi * 12;
      const [cx, cy] = project3d(rep.u, rep.v, arcH * 0.45, W, H);
      ctx.ellipse(cx, cy, r, r * Math.cos(0.62), 0,
        -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.max(prog, .05));
      ctx.stroke();
      ctx.setLineDash([3, 5]); ctx.lineWidth = 1.5; ctx.shadowBlur = 0;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(cx, cy); ctx.stroke();
      if (prog >= 1) countBadge(ctx, cx, cy - r * Math.cos(0.62) - 14,
        b.count, color);
    } else {
      let dot = null;
      for (let i = 0; i <= 24; i++) {
        const t = (i / 24) * prog;
        const u = rep.u + (b.end_u - rep.u) * t;
        const v = rep.v + (b.end_v - rep.v) * t;
        const h = Math.sin(Math.PI * t) * arcH;
        const [x, y] = project3d(u, v, h, W, H);
        i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
        dot = [x, y];
      }
      ctx.stroke();
      if (dot) {
        ctx.fillStyle = "#fff";
        ctx.beginPath(); ctx.arc(dot[0], dot[1], 5, 0, Math.PI * 2);
        ctx.fill(); ctx.strokeStyle = color; ctx.lineWidth = 2.5; ctx.stroke();
      }
      if (prog >= 1) {
        const [ex, ey] = project3d(b.end_u, b.end_v, 0, W, H);
        countBadge(ctx, ex, ey - 18, b.count, color);
      }
    }
    ctx.restore();
  }
  ctx.font = "700 18px system-ui"; ctx.fillStyle = "rgba(255,255,255,.85)";
  if (rep && clockT >= 0) drawContact(ctx, ...project3d(rep.u, rep.v, 0, W, H));
  ctx.fillText("flat plane z=0 · arc height = branch count · cast height = real metres", 14, H - 14);
}

const BRANCH_COLORS = { fall_back:"#2dd4bf", "re-peek":"#fbbf24", hold:"#e8ecf3",
  rotate:"#818cf8", die:"#fb923c" };
function drawContact(ctx, x, y) {
  ctx.save();
  const pulse = Math.abs(clockT) < 1.2 ? 1 - Math.abs(clockT) / 1.2 : 0;
  if (pulse > 0) {
    ctx.strokeStyle = `rgba(255,70,85,${0.75 * pulse})`; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(x, y, 16 + 30 * (1 - pulse), 0, Math.PI * 2); ctx.stroke();
  }
  ctx.shadowColor = "#fff"; ctx.shadowBlur = 10;
  ctx.strokeStyle = "#fff"; ctx.lineWidth = 3;
  ctx.beginPath(); ctx.arc(x, y, 9, 0, Math.PI * 2); ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x - 15, y); ctx.lineTo(x - 5, y);
  ctx.moveTo(x + 5, y); ctx.lineTo(x + 15, y);
  ctx.moveTo(x, y - 15); ctx.lineTo(x, y - 5);
  ctx.moveTo(x, y + 5); ctx.lineTo(x, y + 15);
  ctx.stroke();
  ctx.restore();
}
function countBadge(ctx, x, y, count, color) {
  ctx.save();
  ctx.font = "700 12px system-ui";
  const w = ctx.measureText(String(count)).width + 12;
  ctx.fillStyle = "rgba(5,8,14,.88)";
  ctx.beginPath(); ctx.roundRect(x - w / 2, y - 10, w, 20, 10); ctx.fill();
  ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.stroke();
  ctx.fillStyle = "#fff"; ctx.textAlign = "center";
  ctx.fillText(String(count), x, y + 4);
  ctx.restore();
}
function branchTiming(b) {
  if (b.count < 3) return " (timing suppressed, n<3)";
  if (b.median_death_s != null) return `, median death ${b.median_death_s}s`;
  if (b.median_second_contact_s != null) return `, median second contact ${b.median_second_contact_s}s`;
  if (b.median_first_move_s != null && b.median_end_s != null)
    return `, first move ${b.median_first_move_s}s, settle ${b.median_end_s}s`;
  return " (timing not recorded)";
}
function currentReplay(profile) {
  const reps = profile.anchor_replays || [];
  return reps[Math.min(anchorIdx, Math.max(0, reps.length - 1))] || null;
}
function drawBranches(ctx, W, H, profile) {
  const rep = currentReplay(profile);
  if (!rep || clockT < 0) return;
  const x1 = rep.u * W, y1 = rep.v * H;
  const maxCount = Math.max(1, ...rep.branches.map(b => b.count));
  let ringIdx = 0;
  rep.branches.forEach((b) => {
    const prog = (b.median_first_move_s==null||b.median_end_s==null) ? 1 : Math.max(0, Math.min(1,(clockT-b.median_first_move_s)/Math.max(0.5,b.median_end_s-b.median_first_move_s)));
    const color = BRANCH_COLORS[b.outcome] || "#fff";
    const strength = b.count / maxCount;
    ctx.save();
    ctx.globalAlpha = 0.45 + 0.55 * strength;
    ctx.strokeStyle = color;
    ctx.shadowColor = color; ctx.shadowBlur = 6 * strength;
    ctx.lineWidth = 2.5 + 5 * Math.sqrt(strength);
    ctx.lineCap = "round";
    ctx.setLineDash([9, 6]);
    ctx.beginPath();
    let ex, ey, badgeX, badgeY;
    if (b.same_zone) {
      const r = 24 + ringIdx * 14;
      // Spread ring badges around the circle so counts never pile
      // into one spot at the top of the rings.
      const badgeAng = -Math.PI / 2 + ringIdx * (Math.PI / 3.2);
      ringIdx++;
      ctx.arc(x1, y1, r, -Math.PI / 2,
        -Math.PI / 2 + Math.PI * 2 * Math.max(prog, 0.04));
      const endAng = -Math.PI / 2 + Math.PI * 2 * Math.max(prog, 0.04);
      ex = x1 + r * Math.cos(endAng); ey = y1 + r * Math.sin(endAng);
      badgeX = x1 + r * Math.cos(badgeAng);
      badgeY = y1 + r * Math.sin(badgeAng);
    } else {
      const x2 = b.end_u * W, y2 = b.end_v * H;
      ex = x1 + (x2 - x1) * prog; ey = y1 + (y2 - y1) * prog;
      ctx.moveTo(x1, y1); ctx.lineTo(ex, ey);
    }
    ctx.stroke(); ctx.setLineDash([]);
    // Trail dots behind the moving head, only while travelling.
    if (!b.same_zone && prog > 0 && prog < 1) {
      for (let i = 1; i <= 3; i++) {
        const tp = Math.max(0, prog - i * 0.07);
        ctx.globalAlpha = (0.45 + 0.55 * strength) * (0.5 - i * 0.13);
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(x1 + (b.end_u * W - x1) * tp,
                y1 + (b.end_v * H - y1) * tp, 5 - i, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 0.45 + 0.55 * strength;
    }
    if (!b.same_zone) {
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.arc(ex, ey, 6, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5; ctx.stroke();
    }
    ctx.restore();
    if (prog >= 1) countBadge(ctx, badgeX ?? ex, (badgeY ?? ey - 16), b.count, color);
  });
  drawContact(ctx, x1, y1);
}

function render() {
  const [title, profile] = currentProfile();
  if (!profile) return;
  document.getElementById("verdict-title").textContent =
    `${title}: next decision after first contact`;
  const known = profile.forecast.known_rounds;
  const total = profile.contacts;
  let html = "";
  for (const outcome of OUTCOMES) {
    const n = profile.outcomes[outcome] || 0;
    const pct = known ? Math.round(100 * n / known) : 0;
    html += `<div class="bar-row"><span>${LABELS[outcome]}</span>` +
      `<span class="bar-track"><span class="bar-fill ${outcome}" ` +
      `style="display:block;width:${pct}%"></span></span>` +
      `<span>${n} of ${known} (${pct}%)</span></div>`;
  }
  html += `<div class="bar-row"><span>Unknown</span>` +
    `<span class="bar-track"><span class="bar-fill unknown" ` +
    `style="display:block;width:${total ? Math.round(100 * profile.unknown / total) : 0}%"></span></span>` +
    `<span>${profile.unknown} of ${total}</span></div>`;
  document.getElementById("outcome-bars").innerHTML = html;

  const f = profile.forecast;
  document.getElementById("forecast").innerHTML = f.top
    ? `<p class="call"><strong>${LABELS[f.top.label]}</strong> ` +
      `<span>${f.top.count} of ${f.known_rounds} known rounds.</span></p> ` +
      `<p class="range">Historical tendency: ${f.top.range_pct.replace("-", " to ")} (80% interval). ` +
      `${profile.unknown} of ${total} unknown.</p>`
    : `<p class="call"><strong>${f.split ? "Split" : "Too few"}</strong> ` +
      `<span>No single habit in ${f.known_rounds} known rounds</span></p>`;
  const [cueLead, ...cueProof] = profile.punish_cue.split(/(?<=\.)\s+/);
  const evidence = f.top
    ? `${LABELS[f.top.label]} ${f.top.count} of ${f.known_rounds} known` +
      (f.known_rounds < 30 ? " · Limited sample" : "")
    : `No single habit in ${f.known_rounds} known`;
  document.getElementById("punish-cue").innerHTML =
    `<strong class="cue-lead">${cueLead}</strong>` +
    `<span class="cue-evidence">${evidence} → ${cueProof.join(" ")}</span>`;
  document.getElementById("cue-for").textContent = title;
  const heights = {};
  for (const a of [...(profile.aim_arrows || []),
                   ...(profile.cast_markers || [])]) {
    if (a.height_above_standing_m !== null &&
        a.height_above_standing_m !== undefined &&
        Math.abs(a.height_above_standing_m) >= 1.5) {
      heights[`${a.ability} at ${a.callout}`] =
        `${a.ability}: cast ${Math.abs(a.height_above_standing_m)} m ` +
        `${a.height_above_standing_m >= 0 ? "above" : "below"} standing ` +
        `height at the ${a.callout} anchor (n=${a.n})`;
    }
  }
  const utilityCounts = {};
  for (const [name, n] of profile.utility_top || [])
    utilityCounts[name] = (utilityCounts[name] || 0) + n;
  const prettyAbility = name => name.split("-")
    .map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(" / ");
  document.getElementById("utility").innerHTML =
    (Object.entries(utilityCounts).sort((a, b) => b[1] - a[1])
      .map(([name, n]) => `<li>${prettyAbility(name)}: ${n}</li>`).join("") +
     Object.values(heights).slice(0, 6).map(h => `<li>${h}</li>`).join(""))
    || "<li>No casts recorded.</li>";
  document.querySelector(".tag").hidden = !(profile.aim_arrows || []).length;
  const repeatedTransitions = (profile.top_transitions || [])
    .filter(([, n]) => n > 1);
  document.getElementById("transitions").innerHTML = !repeatedTransitions.length ? "" :
    "<h3>Repeated start to next callout</h3><ul>" +
    repeatedTransitions.map(([label, n]) =>
      `<li>${label}: ${n}</li>`).join("") + "</ul>";
  document.getElementById("brief-body").innerHTML =
    `<p><strong>${title}</strong>, ${pack.map}. ${profile.lethal} lethal of ` +
    `${total} first Operator contacts. Known outcomes ${known}, ` +
    `unknown ${profile.unknown}.</p>` +
    `<p class="brief-cue"><strong>Punish cue:</strong> ${profile.punish_cue}</p><ul>` +
    OUTCOMES.map(o => `<li>${LABELS[o]}: ${profile.outcomes[o] || 0} ` +
      `of ${known}</li>`).join("") +
      `<li>Unknown: ${profile.unknown} of ${total}</li></ul>` +
      (currentReplay(profile) ? `<p>Branches from ${currentReplay(profile).anchor_callout}: ` +
        currentReplay(profile).branches.map(b =>
          `${LABELS[b.outcome]} to ${b.next_callout} ${b.count}/${b.of_known}`).join("; ") + `</p>` : "") +
    `<p>${document.getElementById("forecast").textContent}</p>` +
    `<p>Top transitions: ${(profile.top_transitions || [])
      .map(([l, n]) => `${l} (${n})`).join("; ")}.</p>` +
    `<p>Honest limits: ${pack.honest_limits.join(" ")}</p>`;
  const rep = currentReplay(profile);
  document.getElementById("anchor-chips").innerHTML =
    (profile.anchor_replays || []).map((r, i) =>
      `<button type="button" class="chip${i === anchorIdx ? " active" : ""}" data-anchor="${i}">${r.anchor_callout} (${r.contacts})</button>`).join("");
  document.querySelectorAll("[data-anchor]").forEach(btn =>
    btn.addEventListener("click", () => {
      anchorIdx = parseInt(btn.dataset.anchor, 10); render();
    }));
  document.getElementById("anchor-meta").textContent = rep
    ? `${rep.lethal} lethal, known ${rep.known_rounds}, unknown ${rep.unknown_rounds}`
    : "";
  document.getElementById("branch-summary").innerHTML = rep
    ? `<h3>Branches from ${rep.anchor_callout}</h3><ul>` +
      rep.branches.map(b =>
        `<li>${LABELS[b.outcome]} to ${b.next_callout}: ${b.count} of ${b.of_known} known${branchTiming(b)}</li>`).join("") +
      `</ul>` + (rep.utility_beats.length ? `<p>Utility beats: ${rep.utility_beats.slice(0,6).map(u =>
        `${u.ability} ${u.median_dt_s}s (n=${u.n})`).join("; ")}</p>` : "")
    : "";
  const canvas = document.getElementById("haven-canvas");
  const scene3d = document.getElementById("scene-3d");
  canvas.hidden = tilted;
  scene3d.hidden = !tilted;
  document.querySelector(".replay-bar").hidden = tilted;
  document.querySelector(".legend").hidden = tilted;
  if (tilted) {
    const scene = pack.map === "Ascent" ? "ascent" : "haven";
    const src = `3d-prototype.html?scene=${scene}&embed=1`;
    if (!scene3d.src.endsWith(src)) scene3d.src = src;
  } else {
    try { drawCanvas(profile); } catch (err) {
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff"; ctx.font = "700 18px system-ui";
      console.error(err);
    }
    try { drawAim(canvas.getContext("2d"), canvas.width, canvas.height, profile); }
    catch (err) { console.error(err); }
  }
}

async function loadPack(mapKey) {
  currentMap = MAPS[mapKey] ? mapKey : "haven";
  const cfg = MAPS[currentMap];
  try {
    const res = await fetch(cfg.pack);
    if (!res.ok) throw new Error(res.status);
    pack = await res.json();
  } catch (err) {
    document.getElementById("verdict-title").textContent =
      `Data failed to load. Refresh or check ${cfg.pack}.`;
    return false;
  }
  tintCanvas = null; // sector tint is per-map
  minimap.src = cfg.image;
  document.title = `First Shot: ${pack.map} Operator next-decision scout`;
  document.getElementById("sub").textContent =
    `The enemy Operator makes first contact on ${pack.map}. ` +
    "What does that player do next, and how do we punish it?";
  document.getElementById("event-definition").textContent =
    `Event: ${pack.event_definition}. ${pack.contacts} ${pack.map} contacts ` +
    `from ${pack.series_scanned} series.`;
  const vct = (pack.by_circuit.VCT || {}).contacts || 0;
  const gc = (pack.by_circuit["Game Changers"] || {}).contacts || 0;
  document.getElementById("evidence-strip").textContent =
    `${pack.contacts} ${pack.map} contacts · ${pack.series_scanned} series · ` +
    `VCT ${vct} / Game Changers ${gc} · ${pack.baseline.lethal} lethal`;
  document.getElementById("baseline-option").textContent =
    `${pack.map} baseline (all contacts)`;
  document.getElementById("canvas-title").innerHTML =
    `Calibrated ${pack.map} Canvas <span class="tag">with cast direction</span>`;
  document.getElementById("brief-title").textContent =
    `Anti-Operator Brief: ${pack.map}`;
  const select = document.getElementById("player");
  const keepPlayer = select.value;
  select.innerHTML = "";
  for (const name of Object.keys(pack.players)) {
    const opt = document.createElement("option");
    opt.value = name;
    const meta = (pack.player_meta || {})[name] || {};
    const badge = meta.circuit === "VCT" ? "VCT"
      : meta.circuit ? "GC" : "";
    opt.textContent = badge ? `${name} [${badge}] (${pack.players[name].contacts})` : `${name} (${pack.players[name].contacts})`;
    select.appendChild(opt);
  }
  if (pack.players[keepPlayer]) select.value = keepPlayer;
  // Agent slice: same one moment, grouped by the Operator player's
  // agent. Only agents with >=10 contacts are in the pack.
  const slice = document.getElementById("slice");
  const keepSlice = slice.value;
  document.getElementById("agent-options")?.remove();
  const group = document.createElement("optgroup");
  group.id = "agent-options";
  group.label = "Agent (Operator player)";
  for (const [agent, profile] of Object.entries(pack.by_agent || {})) {
    const opt = document.createElement("option");
    opt.value = `agent-${agent}`;
    opt.textContent = `Agent: ${agentName(agent)} (${profile.contacts})`;
    group.appendChild(opt);
  }
  slice.appendChild(group);
  slice.value = [...slice.options].some(o => o.value === keepSlice)
    ? keepSlice : "player";
  document.getElementById("limits").innerHTML =
    pack.honest_limits.map(l => `<li>${l}</li>`).join("");
  anchorIdx = 0;
  render();
  return true;
}

async function init() {
  const select = document.getElementById("player");
  const startMap = new URLSearchParams(location.search).get("map");
  if (MAPS[startMap]) document.getElementById("map").value = startMap;
  document.getElementById("map").addEventListener("change", async (e) => {
    clearInterval(playTimer); playTimer = null;
    document.getElementById("play").textContent = "Play";
    await loadPack(e.target.value);
  });
  select.addEventListener("change", () => {
    document.getElementById("slice").value = "player";
    anchorIdx = 0; clearInterval(playTimer); playTimer = null; render();
  });
  document.getElementById("slice").addEventListener("change", () => {
    anchorIdx = 0; clearInterval(playTimer); playTimer = null; render();
  });
  document.getElementById("print-brief").addEventListener("click", () => {
    clearInterval(playTimer); playTimer = null;
    document.getElementById("play").textContent = "Play";
    setClock(8);
    tilted = false;
    document.getElementById("toggle-tilt").textContent = "2D | 3D";
    render();
    const canvas = document.getElementById("haven-canvas");
    document.getElementById("brief-map-img").src =
      canvas.toDataURL("image/png");
    document.getElementById("brief-map-caption").textContent =
      `Calibrated ${pack.map} Canvas, snapshot at print time.`;
    window.print();
  });
  document.getElementById("toggle-tilt").addEventListener("click", (e) => {
    tilted = !tilted;
    e.target.textContent = tilted ? "3D | 2D" : "2D | 3D";
    render();
  });
  const clock = document.getElementById("clock");
  const clockLabel = document.getElementById("clock-label");
  const setClock = (t) => {
    clockT = Math.max(-4, Math.min(8, t));
    clock.value = clockT;
    clockLabel.textContent = `T ${clockT >= 0 ? "+" : ""}${clockT.toFixed(1)}s`;
    document.getElementById("clock-phase").textContent =
      clockT < -0.1 ? "Pre-contact utility" : clockT <= 0.6
      ? "First Operator contact" : clockT < 8
      ? "Post-contact decision" : "Decision settled";
    render();
  };
  clock.addEventListener("input", () => setClock(parseFloat(clock.value)));
  document.getElementById("reset-clock").addEventListener("click", () => {
    clearInterval(playTimer); playTimer = null;
    document.getElementById("play").textContent = "Play"; setClock(-4);
  });
  document.getElementById("play").addEventListener("click", (e) => {
    if (playTimer) { clearInterval(playTimer); playTimer = null;
      e.target.textContent = "Play"; return; }
    e.target.textContent = "Pause";
    if (clockT >= 8) setClock(-4);
    playTimer = setInterval(() => {
      if (clockT >= 8) { clearInterval(playTimer); playTimer = null;
        document.getElementById("play").textContent = "Play"; return; }
      setClock(Math.round((clockT + 0.2) * 10) / 10);
    }, 160);
  });
  document.addEventListener("keydown", (e) => {
    if (/SELECT|INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
    if (e.code === "Space") { e.preventDefault(); document.getElementById("play").click(); }
    else if (e.key === "r" || e.key === "R") document.getElementById("reset-clock").click();
    else if (e.key === "t" || e.key === "T") document.getElementById("toggle-tilt").click();
    else if (e.key === "ArrowLeft") setClock(Math.round((clockT - 0.2) * 10) / 10);
    else if (e.key === "ArrowRight") setClock(Math.round((clockT + 0.2) * 10) / 10);
  });
  document.querySelectorAll("[data-live-test]").forEach(btn =>
    btn.addEventListener("click", async () => {
      const tests = {
        "haven-baseline": ["haven", "baseline", "C Site"],
        "ascent-baseline": ["ascent", "baseline", "B Main"],
        "ascent-jett": ["ascent", "agent-jett", "B Main"],
      };
      const [mapKey, sliceValue, anchorName] = tests[btn.dataset.liveTest];
      clearInterval(playTimer); playTimer = null;
      document.getElementById("play").textContent = "Play";
      if (currentMap !== mapKey) {
        document.getElementById("map").value = mapKey;
        await loadPack(mapKey);
      }
      document.getElementById("slice").value = sliceValue;
      const [, profile] = currentProfile();
      const found = (profile.anchor_replays || []).findIndex(
        r => r.anchor_callout === anchorName);
      anchorIdx = found >= 0 ? found : 0;
      document.getElementById("live-test-status").textContent =
        `Live test running: ${pack.map} ${anchorName}. Cue, branches and brief update instantly.`;
      setClock(-4);
      document.getElementById("play").click();
      document.querySelector(".map-panel").scrollIntoView(
        {behavior: "smooth", block: "start"});
    }));
  minimap.addEventListener("load", () => { if (pack) render(); });
  await loadPack(document.getElementById("map").value);
}
init();
