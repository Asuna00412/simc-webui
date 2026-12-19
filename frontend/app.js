(() => {
  const MODE_LABELS = {
    quick: "快速基线",
    top_gear: "智能配装",
    consumable_matrix: "合剂×食物对比(历史)",
    stat_weights: "属性权重",
    stat_optimize: "最优属性分配",
    compare: "方案对比",
  };

  const FIGHT_LABELS = {
    Patchwerk: "木桩单体",
    DungeonSlice: "大秘境切片",
    HecticAddCleave: "多目标移动",
    TargetDummy: "纯木桩",
    CleaveAdd: "顺劈多目标",
  };

  const STAT_COLORS = {
    crit: "#f59e0b",
    haste: "#38bdf8",
    mastery: "#a855f7",
    versatility: "#34d399",
  };

  const STAT_LABELS = {
    crit: "暴击",
    haste: "急速",
    mastery: "精通",
    versatility: "全能",
  };

  const state = {
    mode: "quick",
    accuracy: "fast",
    statOptBudget: "standard",
    engine: null,
    gamedata: null,
    parsed: null,
    inspectedStats: null,
    selectedBagUids: new Set(),
    topGearPreview: null,
    // Reusable Joint Comparison Dimensions state per tab scope (default: collapsed & empty)
    jointDims: {
      quick: {
        omniumKeys: new Set(),
        flasks: new Set(),
        foods: new Set(),
        potions: new Set(),
        gemKeep: false,
        gemUnique: new Set(),
        gemFill: new Set(),
        enchants: {}, // slot_group -> Set<enchant_id>
        open: false,
        showSurvEnchants: false,
      },
      top_gear: {
        omniumKeys: new Set(),
        flasks: new Set(),
        foods: new Set(),
        potions: new Set(),
        gemKeep: false,
        gemUnique: new Set(),
        gemFill: new Set(),
        enchants: {},
        open: false,
        showSurvEnchants: false,
      },
      stat_optimize: {
        omniumKeys: new Set(),
        flasks: new Set(),
        foods: new Set(),
        potions: new Set(),
        gemKeep: false,
        gemUnique: new Set(),
        gemFill: new Set(),
        enchants: {},
        open: false,
        showSurvEnchants: false,
      },
    },
    // Stat Optimizer 3-mode per-stat constraints
    statConstraints: {
      crit: { mode: "free", value: null },
      haste: { mode: "free", value: null },
      mastery: { mode: "free", value: null },
      versatility: { mode: "free", value: null },
    },
    // Omnium Tome state
    omniumSlotSelected: {}, // slot_id -> entry_id
    omniumProfileDefault: "",
    omniumModified: false,
    omniumExpanded: false,
    // Compare state
    compareSets: [{ id: 1, name: "方案 A", snippet: "" }],
    compareReadyNote: null,
    nextCompareId: 2,
    activeRunId: null,
    activeEventSource: null,
    equippedExpanded: false,
    editorCollapsed: false,
    parseTimer: null,
    previewTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatNumber(n, decimals = 1) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "--";
    return Number(n).toLocaleString("zh-CN", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
  }

  function formatTime(ts) {
    if (!ts) return "--";
    const d = new Date(ts * 1000);
    const pad = (x) => String(x).padStart(2, "0");
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function toast(msg, kind = "") {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    $("toastHost").appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const isJson = (res.headers.get("content-type") || "").includes("application/json");
    const data = isJson ? await res.json() : await res.text();
    if (!res.ok) {
      const detail = typeof data === "object" && data?.detail ? data.detail : String(data);
      throw new Error(detail || `HTTP ${res.status}`);
    }
    return data;
  }

  // ---- Gamedata (12.1.7 Consumables & Omnium Tome) ----
  async function loadGamedata() {
    try {
      const data = await api("/api/gamedata");
      state.gamedata = data;
      populateConsumableSelectors(data.consumables);
      renderOmniumPanel();
      renderAllJointDimsWidgets();
      renderStatConstraintsPanel();
      updateRunButtonLabel();
    } catch (err) {
      toast(`加载 12.1.7 游戏数据失败：${err.message}`, "err");
    }
  }

  function populateConsumableSelectors(cons) {
    if (!cons) return;
    const mapping = [
      ["optFlask", "flask", "hintFlask"],
      ["optPotion", "potion", "hintPotion"],
      ["optFood", "food", null],
      ["optAugmentation", "augmentation", null],
      ["optTempEnchant", "temporary_enchant", null],
    ];
    for (const [selId, cat, hintId] of mapping) {
      const sel = $(selId);
      const items = cons[cat] || [];
      sel.innerHTML = items
        .map((it) => `<option value="${escapeHtml(it.value)}">${escapeHtml(it.label_zh)}</option>`)
        .join("");
      if (hintId) updateConsumableHint(selId, cat, hintId);
    }
  }

  function updateConsumableHint(selId, cat, hintId) {
    const items = state.gamedata?.consumables?.[cat] || [];
    const curVal = $(selId)?.value;
    const found = items.find((i) => i.value === curVal);
    const hintEl = $(hintId);
    if (!hintEl) return;
    if (found && found.value !== "auto") {
      hintEl.textContent = `${found.label_en} · ${found.effect_zh}`;
    } else if (found) {
      hintEl.textContent = found.effect_zh;
    } else {
      hintEl.textContent = "";
    }
  }

  function syncConsumablesMasterToggle() {
    const enabled = $("optConsumables").checked;
    $("consumablesBox").classList.toggle("disabled-box", !enabled);
  }

  // ---- Omnium Tome Helpers & Visual Tree ----
  function getOmniumEntryById(entryId) {
    for (const slot of state.gamedata?.omnium_slots || []) {
      for (const ent of slot.entries) {
        if (ent.entry_id === Number(entryId)) return { ...ent, slot_id: slot.slot_id, row: slot.row };
      }
    }
    return null;
  }

  function buildCanonicalOmniumString(slotMap = state.omniumSlotSelected) {
    const slots = state.gamedata?.omnium_slots || [];
    const parts = [];
    for (const slot of slots) {
      const eid = slotMap[slot.slot_id];
      if (eid) parts.push(`${eid}:1`);
    }
    return parts.join("/");
  }

  function parseOmniumStringToSlotMap(rawStr) {
    const map = {};
    const slots = state.gamedata?.omnium_slots || [];
    const byId = new Map();
    const byToken = new Map();
    for (const slot of slots) {
      for (const ent of slot.entries) {
        byId.set(ent.entry_id, { ...ent, slot_id: slot.slot_id });
        byToken.set(ent.token, { ...ent, slot_id: slot.slot_id });
      }
    }
    let clean = String(rawStr || "").trim();
    if (clean.toLowerCase().startsWith("omnium_talents=")) {
      clean = clean.slice("omnium_talents=".length).trim();
    }
    if (!clean) return map;
    for (const part of clean.split("/")) {
      const p = part.trim();
      if (!p) continue;
      const [identRaw, rankRaw] = p.split(":");
      if (rankRaw !== undefined && Number(rankRaw) <= 0) continue;
      const ident = identRaw.trim();
      let ent = null;
      if (/^\d+$/.test(ident)) ent = byId.get(Number(ident));
      else ent = byToken.get(ident.toLowerCase().replace(/[-\s]+/g, "_"));
      if (ent) map[ent.slot_id] = ent.entry_id;
    }
    return map;
  }

  function syncOmniumFromParsed(parsed) {
    const om = parsed?.omnium;
    state.omniumProfileDefault = om?.canonical || "";
    state.omniumSlotSelected = { ...(om?.slot_selected || {}) };
    state.omniumModified = false;
    renderOmniumPanel();
    renderAllJointDimsWidgets();
  }

  function getOmniumOverridePayload() {
    if (!state.omniumModified) return null;
    const canon = buildCanonicalOmniumString();
    return canon ? canon : "__clear__";
  }

  function renderOmniumPanel() {
    const slots = state.gamedata?.omnium_slots || [];
    const canon = buildCanonicalOmniumString();
    const activeCount = Object.keys(state.omniumSlotSelected).length;

    $("omniumCountPill").textContent = `${activeCount} / ${slots.length || 7} 节点`;
    $("omniumModifiedBadge").classList.toggle("hidden", !state.omniumModified);

    const strInp = $("omniumStringInput");
    if (document.activeElement !== strInp) {
      strInp.value = canon;
    }

    // Summary pills
    const strip = $("omniumSummaryStrip");
    if (!activeCount) {
      strip.innerHTML = `<span class="empty-hint">当前未点选万奥宝典节点，可点击右上角「展开配置面板」自由搭配。</span>`;
    } else {
      const pills = [];
      for (const slot of slots) {
        const eid = state.omniumSlotSelected[slot.slot_id];
        if (!eid) continue;
        const ent = slot.entries.find((e) => e.entry_id === eid);
        if (!ent) continue;
        pills.push(`
          <span class="omnium-pill" title="${escapeHtml(ent.name_en)} (#${ent.entry_id})：${escapeHtml(ent.effect_zh)}">
            <span class="om-row-tag">R${slot.row}</span>
            <strong>${escapeHtml(ent.name_zh)}</strong>
            <span class="om-short">${escapeHtml(ent.short_zh)}</span>
          </span>
        `);
      }
      strip.innerHTML = pills.join("");
    }

    // Full interactive tree grid
    const grid = $("omniumTreeGrid");
    if (!slots.length) return;
    grid.innerHTML = slots
      .map((slot) => {
        const curEid = state.omniumSlotSelected[slot.slot_id];
        const cards = slot.entries
          .map((ent) => {
            const active = curEid === ent.entry_id;
            return `
              <button
                type="button"
                class="omnium-card ${active ? "active" : ""}"
                data-om-slot="${escapeHtml(slot.slot_id)}"
                data-om-entry="${ent.entry_id}"
              >
                <div class="omnium-card-top">
                  <span class="omnium-card-zh">${escapeHtml(ent.name_zh)}</span>
                  <span class="omnium-card-id">#${ent.entry_id} · ${active ? "1/1" : "0/1"}</span>
                </div>
                <div class="omnium-card-en">${escapeHtml(ent.name_en)}</div>
                <div class="omnium-card-desc">${escapeHtml(ent.effect_zh)}</div>
              </button>
            `;
          })
          .join("");
        return `
          <div class="omnium-slot-block">
            <div class="omnium-slot-head">
              <span>${escapeHtml(slot.title_zh)}</span>
              <span class="omnium-slot-en">${escapeHtml(slot.title_en)}</span>
            </div>
            <div class="omnium-cards">${cards}</div>
          </div>
        `;
      })
      .join("");

    grid.querySelectorAll(".omnium-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = btn.getAttribute("data-om-slot");
        const eid = Number(btn.getAttribute("data-om-entry"));
        if (state.omniumSlotSelected[sid] === eid) {
          delete state.omniumSlotSelected[sid];
        } else {
          state.omniumSlotSelected[sid] = eid;
        }
        state.omniumModified = buildCanonicalOmniumString() !== state.omniumProfileDefault;
        renderOmniumPanel();
        renderAllJointDimsWidgets();
      });
    });
  }

  function buildOmniumVariantPresets() {
    const slots = state.gamedata?.omnium_slots || [];
    if (!slots.length) return [];
    const baseMap = { ...state.omniumSlotSelected };
    // Ensure a sensible default core if profile had none
    if (!Object.keys(baseMap).length) {
      baseMap.core = 136822;
      baseMap.utility = 136816;
      baseMap.lingering = 136817;
      baseMap.stat = 136815;
      baseMap.empowerment = 141294;
      baseMap.capstone = 141201;
      baseMap.apex = 141198;
    }

    const hasEmp = Boolean(baseMap.empowerment);
    const presets = [];
    const statSlot = slots.find((s) => s.slot_id === "stat");
    if (statSlot) {
      for (const ent of statSlot.entries) {
        const m = { ...baseMap, stat: ent.entry_id };
        const statZh = STAT_LABELS[ent.stat] || ent.name_zh.replace("符文", "");
        presets.push({
          key: `stat_${ent.entry_id}`,
          group: "stat",
          stat: ent.stat,
          entry: ent,
          name: `万奥属性符文：${statZh} · ${ent.name_zh}`,
          short_name: `${statZh}（${ent.name_zh}）`,
          effect_hint: `${ent.short_zh}${hasEmp ? " · 含增效 +50%" : ""}`,
          omnium_talents: buildCanonicalOmniumString(m),
        });
      }
    }
    const coreSlot = slots.find((s) => s.slot_id === "core");
    if (coreSlot) {
      for (const ent of coreSlot.entries) {
        const m = { ...baseMap, core: ent.entry_id };
        presets.push({
          key: `core_${ent.entry_id}`,
          group: "core",
          entry: ent,
          name: `核心·${ent.name_zh.replace("符文", "")}`,
          short_name: ent.name_zh,
          effect_hint: ent.short_zh,
          omnium_talents: buildCanonicalOmniumString(m),
        });
      }
    }
    const capSlot = slots.find((s) => s.slot_id === "capstone");
    if (capSlot) {
      for (const ent of capSlot.entries) {
        const m = { ...baseMap, capstone: ent.entry_id };
        presets.push({
          key: `cap_${ent.entry_id}`,
          group: "capstone",
          entry: ent,
          name: `强化·${ent.name_zh.replace("符文", "")}`,
          short_name: ent.name_zh,
          effect_hint: ent.short_zh,
          omnium_talents: buildCanonicalOmniumString(m),
        });
      }
    }
    if (coreSlot && capSlot) {
      for (const c of coreSlot.entries) {
        for (const cap of capSlot.entries) {
          const m = { ...baseMap, core: c.entry_id, capstone: cap.entry_id };
          const cShort = c.name_zh.replace("符文", "");
          const capShort = cap.name_zh.replace("符文", "");
          presets.push({
            key: `corecap_${c.entry_id}_${cap.entry_id}`,
            group: "corecap",
            name: `${cShort} + ${capShort}`,
            short_name: `${cShort} + ${capShort}`,
            effect_hint: `${c.short_zh} · ${cap.short_zh}`,
            omnium_talents: buildCanonicalOmniumString(m),
          });
        }
      }
    }
    return presets;
  }

  function describeOmniumStringLocal(rawStr) {
    const map = parseOmniumStringToSlotMap(rawStr);
    const slots = state.gamedata?.omnium_slots || [];
    const nodes = [];
    for (const slot of slots) {
      const eid = map[slot.slot_id];
      if (!eid) continue;
      const ent = slot.entries.find((e) => e.entry_id === eid);
      if (ent) nodes.push({ ...ent, slot_id: slot.slot_id, row: slot.row });
    }
    return nodes;
  }

  function buildCompareCardPreviewHtml(snippet) {
    const lines = String(snippet || "")
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter((l) => l && !l.startsWith("#"));
    const pills = [];
    for (const line of lines) {
      const idx = line.indexOf("=");
      if (idx < 0) continue;
      const k = line.slice(0, idx).trim().toLowerCase();
      const v = line.slice(idx + 1).trim();
      if (k === "omnium_talents") {
        const nodes = describeOmniumStringLocal(v);
        const keyNodes = nodes.filter((n) => ["core", "stat", "empowerment", "capstone", "apex"].includes(n.slot_id));
        const list = keyNodes.length ? keyNodes : nodes;
        for (const n of list) {
          const highlight = n.slot_id === "stat" ? ' style="border-color:rgba(212,166,86,0.55);color:var(--gold-bright)"' : "";
          pills.push(`<span class="diff-pill"${highlight}>R${n.row} ${escapeHtml(n.name_zh)} (#${n.entry_id} · ${escapeHtml(n.short_zh)})</span>`);
        }
      } else if (["flask", "food", "potion", "augmentation", "temporary_enchant"].includes(k)) {
        const items = state.gamedata?.consumables?.[k] || [];
        const found = items.find((i) => i.value === v);
        const catZh = { flask: "合剂", food: "食物", potion: "药水", augmentation: "符文", temporary_enchant: "武器油" }[k];
        pills.push(`<span class="diff-pill">${catZh}：${escapeHtml(found ? found.label_zh : v)}</span>`);
      }
    }
    return pills.length ? `<div class="compare-preview-strip">${pills.join("")}</div>` : "";
  }

  // ---- Reusable Joint Comparison Dimensions Component (Quick Sim / Top Gear / Stat Optimizer) ----
  const JOINT_SCOPE_META = {
    quick: {
      title: "全维度联合对比（万奥符文 × 合剂 × 食物 × 战斗药水 × 宝石 × 附魔）",
      collapsedHint: "默认按当前单项配置运行基线 · 展开可多选任意维度联合对比（上限 2000 组，>96 组自动分层初筛）",
      allowCoreCap: false,
      maxLimit: 2000,
      smartThreshold: 96,
      midThreshold: 300,
    },
    top_gear: {
      title: "全维度联合对比（万奥宝典 × 合剂 × 食物 × 战斗药水 × 宝石 × 附魔）",
      collapsedHint: "默认按当前单项配置 · 展开即可与背包候选装备组成全维度联合模拟（上限 2000 组）",
      allowCoreCap: true,
      maxLimit: 2000,
      smartThreshold: 96,
      midThreshold: 300,
    },
    stat_optimize: {
      title: "联合寻优维度（不同 万奥 × 合剂 × 食物 × 药水 × 宝石 × 附魔 各自最优绿字）",
      collapsedHint: "默认按当前单项配置寻优 · 展开可一次联合寻优多组搭配（上限 2000 组，>24 组自动三阶段智能筛选）",
      allowCoreCap: false,
      maxLimit: 2000,
      smartThreshold: 24,
      midThreshold: 24,
    },
  };

  function getJointDimsSummary(scope) {
    const jd = state.jointDims[scope];
    const meta = JOINT_SCOPE_META[scope] || JOINT_SCOPE_META.quick;
    if (!jd) {
      return {
        omCnt: 0, flCnt: 0, fdCnt: 0, potCnt: 0, gemCnt: 0, enchCnt: 0, enchSlotsCnt: 0,
        hasAny: false, total: 0, formula: "仅当前单项配置", maxLimit: meta.maxLimit,
        willTwoStage: false, willThreeStage: false, exceeds: false,
      };
    }
    const omCnt = jd.omniumKeys.size;
    const flCnt = jd.flasks.size;
    const fdCnt = jd.foods.size;
    const potCnt = jd.potions.size;

    const uCnt = jd.gemUnique.size;
    const fCnt = jd.gemFill.size;
    const hasGem = uCnt + fCnt > 0;
    const gemCnt = hasGem ? (jd.gemKeep ? 1 : 0) + Math.max(1, uCnt) * Math.max(1, fCnt) : 0;

    let enchCnt = 1;
    let enchSlotsCnt = 0;
    for (const s of Object.values(jd.enchants || {})) {
      if (s && s.size > 0) {
        enchSlotsCnt++;
        enchCnt *= s.size;
      }
    }
    if (enchSlotsCnt === 0) enchCnt = 0;

    const hasAny = omCnt + flCnt + fdCnt + potCnt + gemCnt + enchCnt > 0;
    const total = hasAny
      ? Math.max(1, enchCnt) * Math.max(1, gemCnt) * Math.max(1, omCnt) * Math.max(1, flCnt) * Math.max(1, fdCnt) * Math.max(1, potCnt)
      : 0;

    const parts = [];
    if (enchCnt) parts.push(`${enchCnt} 附魔`);
    if (gemCnt) parts.push(`${gemCnt} 宝石`);
    if (omCnt) parts.push(`${omCnt} 万奥`);
    if (flCnt) parts.push(`${flCnt} 合剂`);
    if (fdCnt) parts.push(`${fdCnt} 食物`);
    if (potCnt) parts.push(`${potCnt} 药水`);
    const formula = hasAny ? `${parts.join(" × ")} = ${total} 组` : "仅当前单项配置";
    const exceeds = total > meta.maxLimit;
    const willTwoStage = !exceeds && total > meta.smartThreshold;
    const willThreeStage = !exceeds && total > (meta.midThreshold || 300);
    return {
      omCnt, flCnt, fdCnt, potCnt, gemCnt, enchCnt, enchSlotsCnt,
      hasAny, total, formula, maxLimit: meta.maxLimit, willTwoStage, willThreeStage, exceeds,
    };
  }

  function getJointDimsPayload(scope) {
    const jd = state.jointDims[scope];
    if (!jd) {
      return { flasks: [], foods: [], potions: [], omnium_sets: [], gems: { keep_current: false, unique_gems: [], fill_gems: [] }, enchants: {} };
    }
    const allOm = buildOmniumVariantPresets();
    const omnium_sets = allOm
      .filter((p) => jd.omniumKeys.has(p.key))
      .map((p) => ({ name: p.short_name || p.name, omnium_talents: p.omnium_talents }));
    const enchantsPayload = {};
    for (const [slotKey, idSet] of Object.entries(jd.enchants || {})) {
      if (idSet && idSet.size > 0) {
        enchantsPayload[slotKey] = [...idSet].map((x) => Number(x));
      }
    }
    return {
      flasks: [...jd.flasks],
      foods: [...jd.foods],
      potions: [...jd.potions],
      omnium_sets,
      gems: {
        keep_current: Boolean(jd.gemKeep),
        unique_gems: [...jd.gemUnique].map((x) => Number(x)),
        fill_gems: [...jd.gemFill].map((x) => Number(x)),
      },
      enchants: enchantsPayload,
    };
  }

  function clearJointDims(scope) {
    const jd = state.jointDims[scope];
    if (!jd) return;
    jd.omniumKeys.clear();
    jd.flasks.clear();
    jd.foods.clear();
    jd.potions.clear();
    jd.gemKeep = false;
    jd.gemUnique.clear();
    jd.gemFill.clear();
    jd.enchants = {};
  }

  function updateRunButtonLabel() {
    const btn = $("btnRunSim");
    if (!btn) return;
    if (state.mode === "quick") {
      const sum = getJointDimsSummary("quick");
      if (sum.hasAny) {
        btn.textContent = sum.willThreeStage
          ? `开始三阶段智能联合对比 (${sum.total} 组)`
          : sum.willTwoStage
          ? `开始两阶段联合对比 (${sum.total} 组)`
          : `开始快速基线联合对比 (${sum.total} 组)`;
      } else {
        btn.textContent = "开始快速基线模拟";
      }
    } else if (state.mode === "top_gear") {
      const pv = state.topGearPreview;
      if (pv && pv.total_combinations > 1) {
        btn.textContent = pv.will_three_stage
          ? `开始三阶段智能配装 (${pv.total_combinations} 组)`
          : pv.will_two_stage
          ? `开始两阶段智能配装 (${pv.total_combinations} 组)`
          : `开始全维度智能配装 (${pv.total_combinations} 组)`;
      } else {
        btn.textContent = "开始智能配装模拟";
      }
    } else if (state.mode === "stat_optimize") {
      const sum = getJointDimsSummary("stat_optimize");
      btn.textContent = sum.willThreeStage
        ? `开始三阶段联合属性寻优 (${sum.total} 组)`
        : sum.total >= 2
        ? `开始多搭配联合属性寻优 (${sum.total} 组)`
        : "开始绿字配比寻优";
    } else if (state.mode === "stat_weights") {
      btn.textContent = "开始属性权重测算";
    } else if (state.mode === "compare") {
      btn.textContent = "开始方案对比";
    } else {
      btn.textContent = "开始模拟";
    }
  }

  function renderAllJointDimsWidgets() {
    renderJointDimsWidget("quick");
    renderJointDimsWidget("top_gear");
    renderJointDimsWidget("stat_optimize");
    refreshComboPreview();
    updateRunButtonLabel();
  }

  function renderJointDimsWidget(scope) {
    const host = $(`jointDimsHost_${scope}`);
    const cons = state.gamedata?.consumables;
    if (!host || !cons) return;

    const jd = state.jointDims[scope];
    const meta = JOINT_SCOPE_META[scope];
    const sum = getJointDimsSummary(scope);

    const omAll = buildOmniumVariantPresets();
    const omStatPresets = omAll.filter((p) => p.group === "stat");
    const omCoreCapPresets = meta.allowCoreCap ? omAll.filter((p) => p.group === "corecap") : [];
    const flasks = (cons.flask || []).filter((f) => f.value !== "auto");
    const foods = (cons.food || []).filter((f) => f.value !== "auto");
    const potions = (cons.potion || []).filter((p) => p.value !== "auto");
    const allGems = state.gamedata?.gems || [];
    const uniqueGems = allGems.filter((g) => g.unique);
    const fillGems = allGems.filter((g) => !g.unique);
    const allEnchants = state.gamedata?.enchants || {};

    const foodGroupMeta = [
      { key: "primary", title: "主属性大餐 (+50 主属性)" },
      { key: "highest", title: "最高副属性 (+65 SimC 实测 · 面板约+64)" },
      { key: "single", title: "单属性绿字 (+58)" },
      { key: "dual", title: "双属性绿字 (+22/+22)" },
      { key: "none", title: "对照" },
    ];

    const omStatHtml = omStatPresets
      .map((p) => {
        const checked = jd.omniumKeys.has(p.key);
        return `
          <label class="jd-chip ${checked ? "selected" : ""}" style="--chip-accent:${STAT_COLORS[p.stat] || "var(--gold)"}">
            <input type="checkbox" data-jd-om="${escapeHtml(p.key)}" ${checked ? "checked" : ""} />
            <span class="jd-chip-main">${escapeHtml(p.short_name)}</span>
            <span class="jd-chip-sub">${escapeHtml(p.effect_hint)}</span>
          </label>
        `;
      })
      .join("");

    const omCoreCapHtml = omCoreCapPresets.length
      ? `
        <div class="jd-subblock">
          <div class="jd-subhead">
            <span>可选：万奥核心 × 强化符文组合 (6 款)</span>
            <button type="button" class="btn btn-ghost btn-sm" data-jd-act="om_corecap_all">全选核心×强化</button>
          </div>
          <div class="jd-chip-grid compact">
            ${omCoreCapPresets
              .map((p) => {
                const checked = jd.omniumKeys.has(p.key);
                return `
                  <label class="jd-chip ${checked ? "selected" : ""}">
                    <input type="checkbox" data-jd-om="${escapeHtml(p.key)}" ${checked ? "checked" : ""} />
                    <span class="jd-chip-main">${escapeHtml(p.short_name)}</span>
                  </label>
                `;
              })
              .join("")}
          </div>
        </div>
      `
      : "";

    const flaskHtml = flasks
      .map((f) => {
        const checked = jd.flasks.has(f.value);
        return `
          <label class="jd-chip ${checked ? "selected" : ""}" title="${escapeHtml(f.effect_zh || "")}">
            <input type="checkbox" data-jd-fl="${escapeHtml(f.value)}" ${checked ? "checked" : ""} />
            <span class="jd-chip-main">${escapeHtml(f.label_zh)}</span>
          </label>
        `;
      })
      .join("");

    const foodGroupsHtml = foodGroupMeta
      .map((gm) => {
        const list = foods.filter((f) => (f.group || "single") === gm.key);
        if (!list.length) return "";
        const itemsHtml = list
          .map((f) => {
            const checked = jd.foods.has(f.value);
            return `
              <label class="jd-chip ${checked ? "selected" : ""}" title="${escapeHtml(f.effect_zh || "")}">
                <input type="checkbox" data-jd-fd="${escapeHtml(f.value)}" ${checked ? "checked" : ""} />
                <span class="jd-chip-main">${escapeHtml(f.short_zh || f.label_zh)}</span>
              </label>
            `;
          })
          .join("");
        return `
          <div class="jd-food-row">
            <span class="jd-food-group-tag">${escapeHtml(gm.title)}</span>
            <div class="jd-chip-grid compact">${itemsHtml}</div>
          </div>
        `;
      })
      .join("");

    const potionHtml = potions
      .map((p) => {
        const checked = jd.potions.has(p.value);
        return `
          <label class="jd-chip ${checked ? "selected" : ""}" title="${escapeHtml(p.effect_zh || "")}">
            <input type="checkbox" data-jd-pot="${escapeHtml(p.value)}" ${checked ? "checked" : ""} />
            <span class="jd-chip-main">${escapeHtml(p.label_zh)}</span>
          </label>
        `;
      })
      .join("");

    // Gems section (auto-detects current equipped sockets!)
    const socketsInfo = state.parsed?.sockets;
    const sockSummary = socketsInfo && socketsInfo.total_sockets > 0
      ? `已识别 ${socketsInfo.total_sockets} 个可用插槽（${socketsInfo.socketed_slots.map((s) => `${s.slot_label}×${s.count}`).join("、")}）`
      : "载入带槽装备档案后自动识别可用插槽（严格遵守独特宝石限装 1 颗）";

    const uniqueGemHtml = [
      ...uniqueGems.map((g) => {
        const checked = jd.gemUnique.has(g.gem_id);
        return `
          <label class="jd-chip ${checked ? "selected" : ""}" title="${escapeHtml(g.effect_zh)}">
            <input type="checkbox" data-jd-ugem="${g.gem_id}" ${checked ? "checked" : ""} />
            <span class="jd-chip-main">${escapeHtml(g.label_zh)}</span>
          </label>
        `;
      }),
      `
        <label class="jd-chip ${jd.gemUnique.has(0) ? "selected" : ""}" title="不使用独特永歌钻石，全部插槽填充普通绿字宝石">
          <input type="checkbox" data-jd-ugem="0" ${jd.gemUnique.has(0) ? "checked" : ""} />
          <span class="jd-chip-main">不插独特钻石 (全填绿字)</span>
        </label>
      `,
    ].join("");

    const fillGemGroups = [
      { key: "crit", title: "暴击主色 (石榴石)", color: "#f59e0b" },
      { key: "haste", title: "急速主色 (橄榄石)", color: "#38bdf8" },
      { key: "mastery", title: "精通主色 (紫水晶)", color: "#a855f7" },
      { key: "versatility", title: "全能主色 (青金石)", color: "#34d399" },
    ];
    const fillGemHtml = fillGemGroups
      .map((fg) => {
        const list = fillGems.filter((g) => g.group === fg.key);
        if (!list.length) return "";
        return `
          <div class="jd-food-row">
            <span class="jd-food-group-tag" style="color:${fg.color}">${escapeHtml(fg.title)}</span>
            <div class="jd-chip-grid compact">
              ${list
                .map((g) => {
                  const checked = jd.gemFill.has(g.gem_id);
                  return `
                    <label class="jd-chip ${checked ? "selected" : ""}" title="${escapeHtml(g.label_zh)} · ${escapeHtml(g.effect_zh)}">
                      <input type="checkbox" data-jd-fgem="${g.gem_id}" ${checked ? "checked" : ""} />
                      <span class="jd-chip-main">${escapeHtml(g.short_zh)}</span>
                    </label>
                  `;
                })
                .join("")}
            </div>
          </div>
        `;
      })
      .join("");

    // Enchants section (DPS primary slots visible; Head/Shoulder/Feet survival enchants collapsible)
    const renderEnchantSlotBlock = (slotKey, slotMeta) => {
      const selSet = jd.enchants[slotKey] || new Set();
      const entries = slotMeta.entries || [];
      const keepChecked = selSet.has(0);
      return `
        <div class="jd-enchant-slot">
          <div class="jd-subhead">
            <span><strong>${escapeHtml(slotMeta.slot_zh)}</strong> ${selSet.size ? `<span class="count-pill active">${selSet.size} 已选</span>` : ""}</span>
            <div class="jd-section-actions">
              <button type="button" class="btn btn-ghost btn-sm" data-jd-ench-clear="${escapeHtml(slotKey)}">清空</button>
            </div>
          </div>
          <div class="jd-chip-grid compact">
            <label class="jd-chip ${keepChecked ? "selected" : ""}" title="保留该部位当前档案原附魔作为对照">
              <input type="checkbox" data-jd-ench="${escapeHtml(slotKey)}" data-jd-eid="0" ${keepChecked ? "checked" : ""} />
              <span class="jd-chip-main">保持原附魔</span>
            </label>
            ${entries
              .map((ent) => {
                const checked = selSet.has(ent.enchant_id);
                return `
                  <label class="jd-chip ${checked ? "selected" : ""}" title="${escapeHtml(ent.label_en)} (#${ent.enchant_id})：${escapeHtml(ent.effect_zh)}">
                    <input type="checkbox" data-jd-ench="${escapeHtml(slotKey)}" data-jd-eid="${ent.enchant_id}" ${checked ? "checked" : ""} />
                    <span class="jd-chip-main">${escapeHtml(ent.short_zh)}</span>
                  </label>
                `;
              })
              .join("")}
          </div>
        </div>
      `;
    };

    const dpsEnchantSlots = Object.entries(allEnchants).filter(([, m]) => m.dps_primary);
    const survEnchantSlots = Object.entries(allEnchants).filter(([, m]) => !m.dps_primary);
    const survSelectedCnt = survEnchantSlots.reduce((acc, [k]) => acc + (jd.enchants[k]?.size || 0), 0);

    const pillCls = sum.exceeds ? "count-pill over" : sum.hasAny ? "count-pill active" : "count-pill";
    const statusBadge = sum.hasAny ? `${sum.formula} (上限 ${meta.maxLimit} 组)` : `默认单项配置 · 上限 ${meta.maxLimit} 组`;
    let extraTag = "";
    if (sum.exceeds) {
      extraTag = `<span class="jd-warn-tag">超过上限 ${meta.maxLimit} 组</span>`;
    } else if (scope === "stat_optimize" && sum.willThreeStage) {
      extraTag = `<span class="smart-stage-badge">⚡ 自动三阶段筛选（全量海选 → Top 16 绿字探索 → 精修）</span>`;
    } else if (sum.willThreeStage) {
      extraTag = `<span class="smart-stage-badge">⚡ 自动三阶段分片筛选（初筛 → Top 72 中筛 → Top 24 精跑）</span>`;
    } else if (sum.willTwoStage) {
      extraTag = `<span class="smart-stage-badge">⚡ 自动两阶段筛选（初筛 → Top 24 精跑）</span>`;
    }

    host.innerHTML = `
      <details class="joint-dims-box ${sum.hasAny ? "has-selection" : ""}" id="jdDetails_${scope}" ${jd.open ? "open" : ""}>
        <summary class="joint-dims-summary">
          <div class="jd-summary-left">
            <span class="jd-summary-title">${escapeHtml(meta.title)}</span>
            <span class="jd-summary-hint">${sum.hasAny ? "" : escapeHtml(meta.collapsedHint)}</span>
          </div>
          <div class="jd-summary-right">
            ${extraTag}
            <span class="${pillCls}">${escapeHtml(statusBadge)}</span>
            ${sum.hasAny ? `<button type="button" class="btn btn-ghost btn-sm jd-inline-clear" data-jd-act="clear_all">清空</button>` : ""}
          </div>
        </summary>

        <div class="joint-dims-body">
          <!-- 1. Omnium Tome Runes -->
          <div class="jd-section">
            <div class="jd-section-head">
              <div class="jd-section-title">
                <strong>1. 万奥宝典符文 (Omnium Tome)</strong>
                <span class="count-pill">${sum.omCnt} 已选</span>
              </div>
              <div class="jd-section-actions">
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="om_stat_all">全选 4 属性符文</button>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="om_clear">清空</button>
              </div>
            </div>
            <div class="jd-chip-grid">${omStatHtml}</div>
            ${omCoreCapHtml}
          </div>

          <!-- 2. Flasks -->
          <div class="jd-section">
            <div class="jd-section-head">
              <div class="jd-section-title">
                <strong>2. 12.1.7 合剂 (Flask ★2)</strong>
                <span class="count-pill">${sum.flCnt} 已选</span>
              </div>
              <div class="jd-section-actions">
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="fl_all">全选 4 合剂</button>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="fl_clear">清空</button>
              </div>
            </div>
            <div class="jd-chip-grid">${flaskHtml}</div>
          </div>

          <!-- 3. Foods -->
          <div class="jd-section">
            <div class="jd-section-head">
              <div class="jd-section-title">
                <strong>3. 12.1.7 食物 (Food · 实测校准)</strong>
                <span class="count-pill">${sum.fdCnt} 已选</span>
              </div>
              <div class="jd-section-actions">
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="fd_feasts">全选大餐</button>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="fd_single">全选单绿字</button>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="fd_dual">全选双绿字</button>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="fd_clear">清空</button>
              </div>
            </div>
            <div class="jd-food-groups">${foodGroupsHtml}</div>
          </div>

          <!-- 4. Combat Potions (First-Class Visible Dimension) -->
          <div class="jd-section">
            <div class="jd-section-head">
              <div class="jd-section-title">
                <strong>4. 12.1.7 战斗药水 (Combat Potion ★2)</strong>
                <span class="count-pill">${sum.potCnt} 已选</span>
              </div>
              <div class="jd-section-actions">
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="pot_all">全选 6 药水</button>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="pot_clear">清空</button>
              </div>
            </div>
            <div class="jd-chip-grid">${potionHtml}</div>
          </div>

          <!-- 5. Gems (12.1.7 Midnight Unique Diamonds × Fill Gems) -->
          <div class="jd-section">
            <div class="jd-section-head">
              <div class="jd-section-title">
                <strong>5. 12.1.7 宝石 (Gems ★2)</strong>
                <span class="count-pill">${sum.gemCnt} 方案</span>
              </div>
              <div class="jd-section-actions">
                <label class="check-inline" style="font-size:11.5px;margin-right:6px;">
                  <input type="checkbox" data-jd-gem-keep="1" ${jd.gemKeep ? "checked" : ""} />
                  <span>含「保持原宝石」</span>
                </label>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="gem_unique_top">对比主属性/暴伤钻</button>
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="gem_clear">清空</button>
              </div>
            </div>
            <div class="jd-socket-hint">${escapeHtml(sockSummary)}</div>
            <div class="jd-subblock" style="margin-top:6px;">
              <div class="jd-subhead"><span>独特永歌钻石（限装 1 颗 · 可选多款横向对比）</span></div>
              <div class="jd-chip-grid compact">${uniqueGemHtml}</div>
            </div>
            <div class="jd-subblock" style="margin-top:8px;">
              <div class="jd-subhead"><span>普通填充宝石（填充其余插槽 · 可多选对比）</span></div>
              <div class="jd-food-groups">${fillGemHtml}</div>
            </div>
          </div>

          <!-- 6. Enchants (12.1.7 Midnight Combat Slots) -->
          <div class="jd-section">
            <div class="jd-section-head">
              <div class="jd-section-title">
                <strong>6. 12.1.7 附魔 (Enchants ★2 · 按部位多选)</strong>
                <span class="count-pill">${sum.enchCnt} 组合</span>
              </div>
              <div class="jd-section-actions">
                <button type="button" class="btn btn-ghost btn-sm" data-jd-act="ench_clear">清空全部附魔</button>
              </div>
            </div>
            <div class="jd-enchant-list">
              ${dpsEnchantSlots.map(([k, m]) => renderEnchantSlotBlock(k, m)).join("")}
            </div>
            ${
              survEnchantSlots.length
                ? `
              <details class="jd-potion-details" style="margin-top:8px;" ${jd.showSurvEnchants || survSelectedCnt > 0 ? "open" : ""}>
                <summary class="jd-potion-summary">
                  <span>可选：头部 / 肩部 / 靴子 生存与三级属性附魔</span>
                  <span class="count-pill">${survSelectedCnt} 已选</span>
                </summary>
                <div class="jd-potion-body">
                  <div class="jd-enchant-list">
                    ${survEnchantSlots.map(([k, m]) => renderEnchantSlotBlock(k, m)).join("")}
                  </div>
                </div>
              </details>
            `
                : ""
            }
          </div>
        </div>
      </details>
    `;

    const detailsEl = $(`jdDetails_${scope}`);
    detailsEl.addEventListener("toggle", () => {
      jd.open = detailsEl.open;
    });
    const survDetails = host.querySelector(".jd-potion-details");
    if (survDetails) {
      survDetails.addEventListener("toggle", () => {
        jd.showSurvEnchants = survDetails.open;
      });
    }

    const onChanged = () => {
      renderJointDimsWidget(scope);
      if (scope === "top_gear") refreshComboPreview();
      updateRunButtonLabel();
    };

    host.querySelectorAll("input[data-jd-om]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const k = e.target.getAttribute("data-jd-om");
        if (e.target.checked) jd.omniumKeys.add(k);
        else jd.omniumKeys.delete(k);
        onChanged();
      });
    });
    host.querySelectorAll("input[data-jd-fl]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const v = e.target.getAttribute("data-jd-fl");
        if (e.target.checked) jd.flasks.add(v);
        else jd.flasks.delete(v);
        onChanged();
      });
    });
    host.querySelectorAll("input[data-jd-fd]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const v = e.target.getAttribute("data-jd-fd");
        if (e.target.checked) jd.foods.add(v);
        else jd.foods.delete(v);
        onChanged();
      });
    });
    host.querySelectorAll("input[data-jd-pot]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const v = e.target.getAttribute("data-jd-pot");
        if (e.target.checked) jd.potions.add(v);
        else jd.potions.delete(v);
        onChanged();
      });
    });
    const keepGemCb = host.querySelector("input[data-jd-gem-keep]");
    if (keepGemCb) {
      keepGemCb.addEventListener("change", (e) => {
        jd.gemKeep = e.target.checked;
        onChanged();
      });
    }
    host.querySelectorAll("input[data-jd-ugem]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const gid = Number(e.target.getAttribute("data-jd-ugem"));
        if (e.target.checked) jd.gemUnique.add(gid);
        else jd.gemUnique.delete(gid);
        onChanged();
      });
    });
    host.querySelectorAll("input[data-jd-fgem]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const gid = Number(e.target.getAttribute("data-jd-fgem"));
        if (e.target.checked) jd.gemFill.add(gid);
        else jd.gemFill.delete(gid);
        onChanged();
      });
    });
    host.querySelectorAll("input[data-jd-ench]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const slotKey = e.target.getAttribute("data-jd-ench");
        const eid = Number(e.target.getAttribute("data-jd-eid"));
        if (!jd.enchants[slotKey]) jd.enchants[slotKey] = new Set();
        if (e.target.checked) jd.enchants[slotKey].add(eid);
        else jd.enchants[slotKey].delete(eid);
        onChanged();
      });
    });
    host.querySelectorAll("[data-jd-ench-clear]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const slotKey = btn.getAttribute("data-jd-ench-clear");
        if (jd.enchants[slotKey]) jd.enchants[slotKey].clear();
        onChanged();
      });
    });

    host.querySelectorAll("[data-jd-act]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const act = btn.getAttribute("data-jd-act");
        if (act === "clear_all") {
          clearJointDims(scope);
        } else if (act === "om_stat_all") {
          omStatPresets.forEach((p) => jd.omniumKeys.add(p.key));
        } else if (act === "om_corecap_all") {
          omCoreCapPresets.forEach((p) => jd.omniumKeys.add(p.key));
        } else if (act === "om_clear") {
          jd.omniumKeys.clear();
        } else if (act === "fl_all") {
          flasks.filter((f) => f.value !== "disabled").forEach((f) => jd.flasks.add(f.value));
        } else if (act === "fl_clear") {
          jd.flasks.clear();
        } else if (act === "fd_feasts") {
          foods.filter((f) => f.group === "primary" || f.group === "highest").forEach((f) => jd.foods.add(f.value));
        } else if (act === "fd_single") {
          foods.filter((f) => f.group === "single").forEach((f) => jd.foods.add(f.value));
        } else if (act === "fd_dual") {
          foods.filter((f) => f.group === "dual").forEach((f) => jd.foods.add(f.value));
        } else if (act === "fd_clear") {
          jd.foods.clear();
        } else if (act === "pot_all") {
          potions.filter((p) => p.value !== "disabled").forEach((p) => jd.potions.add(p.value));
        } else if (act === "pot_clear") {
          jd.potions.clear();
        } else if (act === "gem_unique_top") {
          jd.gemUnique.add(240983);
          jd.gemUnique.add(240967);
        } else if (act === "gem_clear") {
          jd.gemKeep = false;
          jd.gemUnique.clear();
          jd.gemFill.clear();
        } else if (act === "ench_clear") {
          jd.enchants = {};
        }
        onChanged();
      });
    });
  }

  // ---- Engine & Local Profiles ----
  async function loadEngineStatus(refresh = false) {
    try {
      const data = await api(`/api/engine/status${refresh ? "?refresh=true" : ""}`);
      state.engine = data.engine;
      renderEngineBar(data.engine, data.queue);
      const threadsInput = $("optThreads");
      if (data.engine.cpu_count) {
        threadsInput.max = String(data.engine.cpu_count);
        if (!threadsInput.dataset.userTouched) {
          threadsInput.value = String(data.engine.default_threads || 14);
          $("threadsVal").textContent = `${threadsInput.value} 线程`;
        }
      }
    } catch (err) {
      $("engineVersionPill").innerHTML = `<span class="dot dot-warn"></span><span>引擎状态获取失败</span>`;
    }
  }

  function renderEngineBar(eng, queue) {
    const verPill = $("engineVersionPill");
    if (eng && eng.available) {
      const dotCls = eng.supports_12_1_7 ? "dot-ok" : "dot-warn";
      const rev = eng.git_revision ? ` · ${eng.git_revision}` : "";
      verPill.innerHTML = `<span class="dot ${dotCls}"></span><span>SimC ${escapeHtml(eng.simc_version)} · WoW ${escapeHtml(eng.wow_version)}${escapeHtml(rev)}</span>`;
    } else {
      verPill.innerHTML = `<span class="dot dot-warn"></span><span>未检测到 simc 可执行文件</span>`;
    }
    $("engineHardwarePill").textContent = `${eng.cpu_count || "--"} 核 · ${eng.binary_arch || "arm64"}`;

    const qPill = $("queueStatusPill");
    if (queue && queue.running_id) {
      qPill.innerHTML = `<span class="dot dot-run"></span><span>运行中${queue.queued_count ? ` (+${queue.queued_count} 排队)` : ""}</span>`;
    } else {
      qPill.textContent = "队列空闲";
    }
  }

  async function loadLocalProfiles() {
    try {
      const data = await api("/api/local-profiles");
      const sel = $("localProfileSelect");
      sel.innerHTML = "";
      if (!data.profiles || data.profiles.length === 0) {
        const dirHint = data.directory || "sims/";
        sel.innerHTML = `<option value="">${escapeHtml(dirHint)} 下暂无 .simc 档案</option>`;
        return;
      }
      data.profiles.forEach((p, idx) => {
        const opt = document.createElement("option");
        opt.value = p.filename;
        opt.textContent = p.filename;
        if (idx === 0) opt.selected = true;
        sel.appendChild(opt);
      });
    } catch (err) {
      $("localProfileSelect").innerHTML = `<option value="">扫描本机档案失败</option>`;
    }
  }

  async function loadSelectedLocalProfile() {
    const filename = $("localProfileSelect").value;
    if (!filename) {
      toast("请先选择一个本机 .simc 档案", "err");
      return;
    }
    try {
      const data = await api(`/api/local-profiles/${encodeURIComponent(filename)}`);
      $("simcInput").value = data.content;
      applyParsedProfile(data.parsed);
      toast(`已载入档案：${filename}`, "ok");
    } catch (err) {
      toast(`载入失败：${err.message}`, "err");
    }
  }

  // ---- Parsing & Character Preview ----
  function scheduleParse() {
    clearTimeout(state.parseTimer);
    state.parseTimer = setTimeout(async () => {
      const raw = $("simcInput").value.trim();
      if (!raw) {
        state.parsed = null;
        state.inspectedStats = null;
        state.selectedBagUids.clear();
        renderCharPreview(null);
        renderBagSlots(null);
        syncOmniumFromParsed(null);
        renderStatInspectBox(null);
        return;
      }
      try {
        const parsed = await api("/api/parse", {
          method: "POST",
          body: JSON.stringify({ profile: raw }),
        });
        applyParsedProfile(parsed);
      } catch (err) {
        // Ignore transient parse errors while typing
      }
    }, 220);
  }

  function applyParsedProfile(parsed) {
    state.parsed = parsed;
    state.inspectedStats = null;
    const validUids = new Set((parsed.bag_items || []).map((b) => b.uid));
    state.selectedBagUids = new Set([...state.selectedBagUids].filter((u) => validUids.has(u)));

    renderCharPreview(parsed);
    syncOmniumFromParsed(parsed);
    renderBagSlots(parsed);
    populateLoadoutHelpers(parsed);
    refreshComboPreview();
    if (state.mode === "stat_optimize" && parsed?.valid) {
      inspectSecondaryStats();
    } else {
      renderStatInspectBox(null);
    }
  }

  function renderCharPreview(parsed) {
    const preview = $("charPreview");
    const compatBar = $("compatBar");
    const compatBadge = $("compatBadge");

    if (!parsed || !parsed.valid) {
      preview.className = "char-preview empty";
      preview.innerHTML = `<div class="empty-hint">粘贴 /simc 文本后将自动解析角色信息、天赋方案、万奥宝典、已装备栏位与背包候选装备。</div>`;
      compatBar.classList.add("hidden");
      compatBadge.classList.add("hidden");
      return;
    }

    const c = parsed.character;
    const compat = parsed.compatibility || {};
    compatBadge.classList.remove("hidden", "ok", "warn");
    if (compat.status === "native") {
      compatBadge.classList.add("ok");
      compatBadge.textContent = `WoW ${compat.engine_wow_version || "12.1.7"} 原生兼容`;
    } else {
      compatBadge.classList.add("warn");
      compatBadge.textContent = "存在版本兼容提示";
    }

    if ((compat.notes && compat.notes.length > 0) || (parsed.experimental_fields && parsed.experimental_fields.length > 0)) {
      compatBar.classList.remove("hidden");
      $("compatNotes").innerHTML = (compat.notes || [])
        .map((n) => `<span class="${n.level === "warning" ? "compat-note-warn" : ""}">${escapeHtml(n.message)}</span>`)
        .join("");
    } else {
      compatBar.classList.add("hidden");
    }

    const eqCardsHtml = (parsed.equipped || [])
      .map((item) => {
        const tags = [];
        if (item.enchant_id) tags.push(`<span class="mini-tag ench">附魔 #${escapeHtml(item.enchant_id)}</span>`);
        if (item.gem_ids && item.gem_ids.length) tags.push(`<span class="mini-tag gem">宝石 ×${item.gem_ids.length}</span>`);
        if (item.crafting_quality) tags.push(`<span class="mini-tag">制造 ★${escapeHtml(item.crafting_quality)}</span>`);
        return `
          <div class="eq-card">
            <div class="eq-card-top">
              <span class="eq-slot">${escapeHtml(item.slot_label)}</span>
              ${item.ilvl ? `<span class="ilvl-tag">${item.ilvl}</span>` : ""}
            </div>
            <div class="eq-name" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</div>
            ${tags.length ? `<div class="item-tags">${tags.join("")}</div>` : ""}
          </div>
        `;
      })
      .join("");

    const serverMeta = [
      c.level ? `${c.level}级` : "",
      c.spec_zh ? `${c.spec_zh}${c.class_zh}` : c.class_zh,
      c.race || "",
      c.region && c.server ? `${c.region.toUpperCase()}/${c.server}` : c.server,
    ]
      .filter(Boolean)
      .join(" · ");

    preview.className = "char-preview";
    preview.innerHTML = `
      <div class="char-header">
        <div class="char-identity">
          <span class="char-name" style="color:${escapeHtml(c.class_color || "#e8edf5")}">${escapeHtml(c.name)}</span>
          <span class="char-meta">${escapeHtml(serverMeta)}</span>
        </div>
        <div class="char-badges">
          ${c.avg_ilvl ? `<span class="metric-chip">平均装等 <strong>${c.avg_ilvl}</strong></span>` : ""}
          <span class="metric-chip">已装备 <strong>${(parsed.equipped || []).length}</strong></span>
          <span class="metric-chip">背包候选 <strong>${(parsed.bag_items || []).length}</strong></span>
          ${parsed.saved_loadouts?.length ? `<span class="metric-chip">已存天赋 <strong>${parsed.saved_loadouts.length}</strong></span>` : ""}
        </div>
      </div>
      <div class="equipped-toggle-row">
        <span class="char-meta mono">${c.talents ? `天赋: ${escapeHtml(c.talents.slice(0, 34))}…` : "未检测到天赋串"}</span>
        <button class="btn btn-ghost btn-sm" id="btnToggleEquipped" type="button">
          ${state.equippedExpanded ? "收起已装备栏位" : "查看已装备栏位"}
        </button>
      </div>
      <div class="equipped-grid ${state.equippedExpanded ? "" : "hidden"}" id="equippedGrid">
        ${eqCardsHtml}
      </div>
    `;

    $("btnToggleEquipped").addEventListener("click", () => {
      state.equippedExpanded = !state.equippedExpanded;
      $("equippedGrid").classList.toggle("hidden", !state.equippedExpanded);
      $("btnToggleEquipped").textContent = state.equippedExpanded ? "收起已装备栏位" : "查看已装备栏位";
    });
  }

  function populateLoadoutHelpers(parsed) {
    const loadouts = parsed?.saved_loadouts || [];
    const qRow = $("quickLoadoutRow");
    const qSel = $("quickLoadoutSelect");
    const cImp = $("compareLoadoutImport");
    const cAll = $("btnImportAllLoadouts");

    if (!loadouts.length) {
      qRow.style.display = "none";
      cImp.classList.add("hidden");
      cAll.classList.add("hidden");
      return;
    }

    qRow.style.display = "flex";
    qSel.innerHTML = `<option value="">使用档案当前激活天赋</option>`;
    loadouts.forEach((lo) => {
      const opt = document.createElement("option");
      opt.value = lo.talents;
      opt.textContent = lo.name;
      qSel.appendChild(opt);
    });

    cImp.classList.remove("hidden");
    cAll.classList.remove("hidden");
    cImp.innerHTML = `<option value="">从已保存天赋导入到对比...</option>`;
    loadouts.forEach((lo, idx) => {
      const opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = `导入：${lo.name}`;
      cImp.appendChild(opt);
    });
  }

  // ---- Secondary Stat Inspector (Stat Optimizer) ----
  function collectSimOptions() {
    const scaleStats = [...document.querySelectorAll("#statScaleChips input:checked")].map((x) => x.value);
    return {
      fight_style: $("optFightStyle").value,
      desired_targets: Number($("optTargets").value) || 1,
      max_time: Number($("optMaxTime").value) || 300,
      threads: Number($("optThreads").value) || 14,
      accuracy: state.accuracy,
      optimal_raid: $("optOptimalRaid").checked,
      bloodlust: $("optBloodlust").checked,
      use_consumables: $("optConsumables").checked,
      flask: $("optFlask")?.value || "auto",
      potion: $("optPotion")?.value || "auto",
      food: $("optFood")?.value || "auto",
      augmentation: $("optAugmentation")?.value || "auto",
      temporary_enchant: $("optTempEnchant")?.value || "auto",
      scale_stats: state.mode === "stat_weights" && scaleStats.length ? scaleStats : null,
    };
  }

  async function inspectSecondaryStats() {
    const raw = $("simcInput").value.trim();
    if (!raw || !state.parsed?.valid) {
      renderStatInspectBox(null);
      return;
    }
    $("statInspectBox").innerHTML = `<div class="empty-hint">正在调用本机 12.1.7 SimC 精准探测当前装备四绿字与满 Buff 面板属性...</div>`;
    $("statOptTotalBadge").textContent = "读取中...";
    try {
      const data = await api("/api/stat-optimizer/inspect", {
        method: "POST",
        body: JSON.stringify({
          profile: raw,
          options: collectSimOptions(),
          override_omnium_talents: getOmniumOverridePayload(),
          strip_experimental: $("chkStripExperimental").checked,
        }),
      });
      state.inspectedStats = data;
      renderStatInspectBox(data);
      renderStatConstraintsPanel();
    } catch (err) {
      $("statOptTotalBadge").textContent = "读取失败";
      $("statInspectBox").innerHTML = `<div class="error-box">${escapeHtml(err.message)}</div>`;
      renderStatConstraintsPanel();
    }
  }

  // ---- Stat Optimizer 3-Mode Per-Stat Constraints ----
  function validateStatConstraints() {
    const order = ["crit", "haste", "mastery", "versatility"];
    const totalGear = state.inspectedStats?.total_gear_rating ?? null;
    let sumFixed = 0;
    let sumMin = 0;
    let fixedCount = 0;
    let freeCount = 0;
    let error = null;

    for (const s of order) {
      const c = state.statConstraints[s] || { mode: "free", value: null };
      if (c.mode === "fixed") {
        fixedCount++;
        const v = Number(c.value);
        if (c.value === null || c.value === "" || Number.isNaN(v) || v < 0) {
          error = `请为「${STAT_LABELS[s]}」填写有效的非负固定数值。`;
        } else {
          sumFixed += Math.round(v);
        }
      } else {
        freeCount++;
        if (c.mode === "min") {
          const v = Number(c.value);
          if (c.value === null || c.value === "" || Number.isNaN(v) || v < 0) {
            error = `请为「${STAT_LABELS[s]}」填写有效的非负下限数值。`;
          } else {
            sumMin += Math.round(v);
          }
        }
      }
    }

    const remaining = totalGear !== null ? totalGear - sumFixed : null;
    if (!error && totalGear !== null) {
      if (sumFixed > totalGear) {
        error = `已固定绿字之和 (${sumFixed}) 超过了当前装备总绿字 (${totalGear})，请调低固定值。`;
      } else if (freeCount === 0 && sumFixed !== totalGear) {
        error = `已固定全部 4 项属性，但固定值之和 (${sumFixed}) 必须严格等于当前装备总绿字 (${totalGear})，或释放至少 1 项为自由分配。`;
      } else if (sumMin > remaining) {
        error = `下限之和 (${sumMin}) 超过了剩余可分配绿字 (${remaining})，请降低下限或固定值。`;
      }
    }

    let modeHint = "4 项自由寻优";
    if (freeCount === 3) modeHint = "3 项自由寻优（1 项已固定）";
    else if (freeCount === 2) modeHint = "2 项自由 · 一维线段高密度扫描精修";
    else if (freeCount === 1) modeHint = "仅剩 1 项自由 · 唯一确定配比直接高精度对比";
    else if (freeCount === 0) modeHint = "4 项全固定 · 精确配比直接对比";

    return {
      valid: !error,
      error,
      totalGear,
      sumFixed,
      remaining,
      freeCount,
      fixedCount,
      modeHint,
    };
  }

  function updateStatConstraintBudgetBar() {
    const v = validateStatConstraints();
    $("sbTotalGear").textContent = v.totalGear !== null ? formatNumber(v.totalGear, 0) : "--";
    $("sbFixedSum").textContent = formatNumber(v.sumFixed, 0);
    $("sbRemaining").textContent = v.remaining !== null ? formatNumber(v.remaining, 0) : "--";
    $("sbModeHint").textContent = v.totalGear !== null ? v.modeHint : "载入档案后自动读取装备总绿字";

    const bar = $("statConstraintBudgetBar");
    const errEl = $("statConstraintError");
    bar.classList.toggle("invalid", !v.valid);
    if (!v.valid && v.error) {
      errEl.textContent = v.error;
      errEl.classList.remove("hidden");
    } else {
      errEl.textContent = "";
      errEl.classList.add("hidden");
    }
  }

  function renderStatConstraintsPanel() {
    const grid = $("statConstraintsGrid");
    if (!grid) return;
    const order = ["crit", "haste", "mastery", "versatility"];
    const gear = state.inspectedStats?.gear_ratings || {};

    grid.innerHTML = order
      .map((s) => {
        const c = state.statConstraints[s] || { mode: "free", value: null };
        const curVal = gear[s] !== undefined ? gear[s] : null;
        const valStr = c.value !== null && c.value !== undefined ? String(c.value) : curVal !== null ? String(curVal) : "";
        return `
          <div class="stat-constraint-card mode-${c.mode}" style="--stat-color:${STAT_COLORS[s]}" data-sc-stat="${s}">
            <div class="sc-head">
              <span class="sc-name" style="color:${STAT_COLORS[s]}">${STAT_LABELS[s]}</span>
              <span class="sc-cur">${curVal !== null ? `当前 ${curVal}` : "待读取"}</span>
            </div>
            <div class="sc-mode-seg">
              <button type="button" class="sc-mode-btn ${c.mode === "free" ? "active" : ""}" data-sc-mode="free">自由</button>
              <button type="button" class="sc-mode-btn ${c.mode === "fixed" ? "active" : ""}" data-sc-mode="fixed">固定值</button>
              <button type="button" class="sc-mode-btn ${c.mode === "min" ? "active" : ""}" data-sc-mode="min">下限 ≥</button>
            </div>
            ${
              c.mode === "free"
                ? `<div class="sc-free-hint">参与剩余绿字自动寻优</div>`
                : `
              <div class="sc-input-row">
                <input
                  type="number"
                  min="0"
                  step="1"
                  class="sc-val-input"
                  value="${escapeHtml(valStr)}"
                  placeholder="${c.mode === "fixed" ? "如 107" : "最低值"}"
                  aria-label="${STAT_LABELS[s]} ${c.mode === "fixed" ? "固定数值" : "下限数值"}"
                />
                <button type="button" class="btn btn-subtle sc-fill-btn" title="填入角色当前装备绿字">填入当前值</button>
              </div>
            `
            }
          </div>
        `;
      })
      .join("");

    grid.querySelectorAll(".stat-constraint-card").forEach((card) => {
      const statKey = card.getAttribute("data-sc-stat");
      card.querySelectorAll(".sc-mode-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const nextMode = btn.getAttribute("data-sc-mode");
          const curGear = state.inspectedStats?.gear_ratings?.[statKey];
          const prev = state.statConstraints[statKey] || { mode: "free", value: null };
          state.statConstraints[statKey] = {
            mode: nextMode,
            value:
              nextMode === "free"
                ? null
                : prev.value !== null && prev.value !== undefined
                ? prev.value
                : curGear !== undefined
                ? curGear
                : 0,
          };
          renderStatConstraintsPanel();
        });
      });

      const inp = card.querySelector(".sc-val-input");
      if (inp) {
        inp.addEventListener("input", () => {
          const raw = inp.value.trim();
          state.statConstraints[statKey].value = raw === "" ? null : Math.max(0, Math.round(Number(raw)));
          updateStatConstraintBudgetBar();
        });
      }
      const fillBtn = card.querySelector(".sc-fill-btn");
      if (fillBtn) {
        fillBtn.addEventListener("click", () => {
          const curGear = state.inspectedStats?.gear_ratings?.[statKey];
          if (curGear === undefined) {
            toast("请先点击「读取当前真实绿字」", "err");
            return;
          }
          state.statConstraints[statKey].value = curGear;
          if (inp) inp.value = String(curGear);
          updateStatConstraintBudgetBar();
        });
      }
    });

    updateStatConstraintBudgetBar();
  }

  function applyConsumableComboToStatOptimizer(row) {
    if (!row) return;
    $("optConsumables").checked = true;
    syncConsumablesMasterToggle();
    if (row.flask) {
      $("optFlask").value = row.flask;
      updateConsumableHint("optFlask", "flask", "hintFlask");
    }
    if (row.food) {
      $("optFood").value = row.food;
    }
    if (row.potion) {
      $("optPotion").value = row.potion;
      updateConsumableHint("optPotion", "potion", "hintPotion");
    }
    if (row.omnium_talents) {
      state.omniumSlotSelected = parseOmniumStringToSlotMap(row.omnium_talents);
      state.omniumModified = buildCanonicalOmniumString() !== state.omniumProfileDefault;
      renderOmniumPanel();
    }
    state.inspectedStats = null;
    switchMode("stat_optimize");
    $("modePanel").scrollIntoView({ behavior: "smooth", block: "start" });
    toast(`已带入「${row.name}」到最优属性分配，正在读取真实绿字...`, "ok");
  }

  function renderStatInspectBox(data) {
    const box = $("statInspectBox");
    if (!data) {
      $("statOptTotalBadge").textContent = "待读取绿字";
      box.innerHTML = `<div class="empty-hint">载入角色档案并点击「读取当前真实绿字」后，将展示当前装等四绿字明细与总预算。</div>`;
      return;
    }
    $("statOptTotalBadge").textContent = `装备总绿字 ${data.total_gear_rating} · 满Buff ${data.total_buffed_rating}`;
    const order = ["crit", "haste", "mastery", "versatility"];
    const cards = order
      .map((s) => {
        const g = data.gear_ratings[s] ?? 0;
        const r = data.gear_ratios[s] ?? 0;
        const cb = data.consumable_bonus[s] ?? 0;
        const bp = data.buffed_pcts[s] ?? 0;
        return `
          <div class="stat-inspect-card" style="--stat-color:${STAT_COLORS[s]}">
            <div class="stat-inspect-top">
              <strong style="color:${STAT_COLORS[s]}">${STAT_LABELS[s]}</strong>
              <span class="mono">${r}%</span>
            </div>
            <div class="stat-inspect-num">${formatNumber(g, 0)}</div>
            <div class="stat-inspect-sub">满Buff面板 ${bp.toFixed(2)}%${cb ? ` (消耗品 +${cb})` : ""}</div>
          </div>
        `;
      })
      .join("");

    const ac = data.active_consumables || {};
    const consSummary = [ac.flask, ac.potion, ac.food].filter(Boolean).join(" · ") || "默认消耗品";
    box.innerHTML = `
      <div class="stat-inspect-grid">${cards}</div>
      <div class="stat-inspect-footer">
        <span>装备基准总绿字 <strong class="mono" style="color:var(--gold-bright)">${data.total_gear_rating}</strong>（重分配时严格保持总和不变）</span>
        <span class="mono" style="font-size:11px;color:var(--text-muted)">当前生效：${escapeHtml(consSummary)}</span>
      </div>
    `;
  }

  // ---- Top Gear Bag Selector ----
  function renderBagSlots(parsed) {
    const container = $("bagSlotsContainer");
    const filter = ($("bagSearchInput").value || "").trim().toLowerCase();
    const groups = parsed?.bag_groups || [];
    const totalBags = (parsed?.bag_items || []).length;
    $("bagCountPill").textContent = `${totalBags} 件候选`;

    if (!groups.length) {
      container.innerHTML = `<div class="empty-hint">当前档案未包含背包候选装备（<code>### Gear from Bags</code>）；您仍可直接勾选上方的 12.1.7 合剂、爆发药水或万奥宝典方案进行横向对比。</div>`;
      return;
    }

    let html = "";
    for (const grp of groups) {
      const filteredItems = grp.items.filter((it) => {
        if (!filter) return true;
        return (
          (it.name || "").toLowerCase().includes(filter) ||
          String(it.ilvl || "").includes(filter) ||
          (grp.label || "").toLowerCase().includes(filter)
        );
      });
      if (!filteredItems.length) continue;

      const cards = filteredItems
        .map((it) => {
          const checked = state.selectedBagUids.has(it.uid);
          const tags = [];
          if (it.enchant_id) tags.push(`<span class="mini-tag ench">附魔</span>`);
          if (it.gem_ids && it.gem_ids.length) tags.push(`<span class="mini-tag gem">孔×${it.gem_ids.length}</span>`);
          if (it.crafting_quality) tags.push(`<span class="mini-tag">★${escapeHtml(it.crafting_quality)}</span>`);
          return `
            <label class="bag-card ${checked ? "selected" : ""}" data-uid="${escapeHtml(it.uid)}">
              <input type="checkbox" ${checked ? "checked" : ""} data-bag-uid="${escapeHtml(it.uid)}" />
              <div class="bag-card-body">
                <div class="bag-card-row">
                  <span class="bag-name" title="${escapeHtml(it.name)}">${escapeHtml(it.name)}</span>
                  ${it.ilvl ? `<span class="ilvl-tag">${it.ilvl}</span>` : ""}
                </div>
                ${tags.length ? `<div class="item-tags">${tags.join("")}</div>` : ""}
              </div>
            </label>
          `;
        })
        .join("");

      html += `
        <div class="bag-group">
          <div class="bag-group-head">
            <span class="bag-group-title">${escapeHtml(grp.label)} (${filteredItems.length})</span>
          </div>
          <div class="bag-grid">${cards}</div>
        </div>
      `;
    }

    container.innerHTML = html || `<div class="empty-hint">未找到匹配「${escapeHtml(filter)}」的背包装备。</div>`;

    container.querySelectorAll("input[data-bag-uid]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const uid = e.target.getAttribute("data-bag-uid");
        if (e.target.checked) state.selectedBagUids.add(uid);
        else state.selectedBagUids.delete(uid);
        e.target.closest(".bag-card").classList.toggle("selected", e.target.checked);
        refreshComboPreview();
      });
    });
  }

  function refreshComboPreview() {
    const tgSum = getJointDimsSummary("top_gear");
    const totalSelected =
      state.selectedBagUids.size +
      tgSum.omCnt +
      tgSum.flCnt +
      tgSum.fdCnt +
      tgSum.potCnt +
      tgSum.gemCnt +
      tgSum.enchSlotsCnt;
    if ($("selectedItemCount")) $("selectedItemCount").textContent = String(totalSelected);
    const bar = $("comboBudgetBar");
    if (!bar) return;
    bar.classList.remove("warn", "over");
    const smartBadge = $("comboSmartBadge");

    if (!state.parsed || !state.parsed.valid || (totalSelected === 0 && !$("chkEmptyOffhand").checked)) {
      state.topGearPreview = null;
      $("comboFormulaText").textContent = "1 组";
      $("comboCountVal").textContent = "1";
      $("comboEstTime").textContent = "--";
      if (smartBadge) smartBadge.classList.add("hidden");
      updateRunButtonLabel();
      return;
    }

    clearTimeout(state.previewTimer);
    state.previewTimer = setTimeout(async () => {
      try {
        const res = await api("/api/top-gear/preview", {
          method: "POST",
          body: JSON.stringify({
            profile: $("simcInput").value,
            selected_uids: [...state.selectedBagUids],
            include_empty_offhand: $("chkEmptyOffhand").checked,
            joint_dimensions: getJointDimsPayload("top_gear"),
            accuracy: state.accuracy,
          }),
        });
        state.topGearPreview = res;
        $("comboFormulaText").textContent = res.formula || `${res.total_combinations} 组`;
        $("comboCountVal").textContent = String(res.total_combinations);
        $("comboEstTime").textContent = `~${res.estimated_seconds}s`;
        if (smartBadge) {
          smartBadge.classList.toggle("hidden", !res.will_two_stage);
          if (res.will_three_stage) {
            smartBadge.textContent = `⚡ 自动三阶段分片筛选 (初筛 → Top ${res.smart_mid_top_k || 72} → Top ${res.smart_top_k || 24} 精跑)`;
          } else if (res.will_two_stage) {
            smartBadge.textContent = `⚡ 自动两阶段筛选 (初筛 → Top ${res.smart_top_k || 24} 精跑)`;
          }
        }
        if (res.exceeds_limit) bar.classList.add("over");
        else if (res.total_combinations > res.warn_limit) bar.classList.add("warn");
        updateRunButtonLabel();
      } catch (_) {}
    }, 120);
  }

  // ---- Compare Sets ----
  function renderCompareSets() {
    const banner = $("compareReadyBanner");
    if (state.compareReadyNote && state.compareSets.some((s) => s.snippet.trim())) {
      banner.classList.remove("hidden");
      $("compareReadyTitle").textContent = state.compareReadyNote;
      $("compareReadyPills").innerHTML = state.compareSets
        .filter((s) => s.snippet.trim())
        .map((s) => `<span class="diff-pill" style="border-color:rgba(212,166,86,0.45);color:var(--text-main)">${escapeHtml(s.name)}</span>`)
        .join("");
    } else {
      banner.classList.add("hidden");
    }

    const list = $("compareSetsList");
    list.innerHTML = state.compareSets
      .map(
        (s) => `
      <div class="compare-card" data-cid="${s.id}">
        <div class="compare-card-head">
          <input type="text" class="cmp-name" value="${escapeHtml(s.name)}" placeholder="方案名称，例如：万奥属性符文：暴击" />
          <button type="button" class="btn btn-ghost btn-sm cmp-del">移除</button>
        </div>
        <textarea class="cmp-snippet" spellcheck="false" placeholder="输入 SimC 覆盖行（每行一条），例如：&#10;flask=flask_of_the_shattered_sun_2&#10;potion=potion_of_recklessness_2&#10;omnium_talents=136822:1/136816:1/136817:1/136815:1/141294:1/141201:1/141198:1">${escapeHtml(s.snippet)}</textarea>
        <div class="cmp-preview-host">${buildCompareCardPreviewHtml(s.snippet)}</div>
      </div>
    `
      )
      .join("");

    list.querySelectorAll(".compare-card").forEach((card) => {
      const id = Number(card.getAttribute("data-cid"));
      const item = state.compareSets.find((x) => x.id === id);
      card.querySelector(".cmp-name").addEventListener("input", (e) => {
        if (item) item.name = e.target.value;
      });
      card.querySelector(".cmp-snippet").addEventListener("input", (e) => {
        if (item) item.snippet = e.target.value;
        card.querySelector(".cmp-preview-host").innerHTML = buildCompareCardPreviewHtml(e.target.value);
      });
      card.querySelector(".cmp-del").addEventListener("click", () => {
        state.compareSets = state.compareSets.filter((x) => x.id !== id);
        if (!state.compareSets.length) {
          state.compareReadyNote = null;
          state.compareSets.push({ id: state.nextCompareId++, name: "方案 A", snippet: "" });
        }
        renderCompareSets();
      });
    });
  }

  function revealCompareBanner(titleNote) {
    state.compareReadyNote = titleNote;
    renderCompareSets();
    switchMode("compare");
    const banner = $("compareReadyBanner");
    banner.classList.remove("pulse");
    void banner.offsetWidth;
    banner.classList.add("pulse");
    $("modePanel").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function switchMode(newMode) {
    state.mode = newMode;
    document.querySelectorAll(".mode-tab").forEach((t) => {
      const active = t.getAttribute("data-mode") === newMode;
      t.classList.toggle("active", active);
      t.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll(".mode-pane").forEach((p) => {
      p.classList.toggle("hidden", p.getAttribute("data-pane") !== newMode);
    });
    updateRunButtonLabel();
    if (newMode === "stat_optimize") {
      renderStatConstraintsPanel();
      if (state.parsed?.valid && !state.inspectedStats) {
        inspectSecondaryStats();
      }
    }
    if (newMode === "top_gear") {
      refreshComboPreview();
    }
  }

  function generateOmniumStatCompareInCompareTab() {
    const presets = buildOmniumVariantPresets().filter((p) => p.group === "stat");
    if (!presets.length) return;
    state.compareSets = presets.map((p) => ({
      id: state.nextCompareId++,
      name: p.name,
      snippet: `omnium_talents=${p.omnium_talents}`,
    }));
    revealCompareBanner(`已生成 ${presets.length} 套万奥宝典「4 属性符文」对比方案（暴击 / 急速 / 精通 / 全能），点击右侧按钮立即测算最优符文：`);
    toast(`已生成 ${presets.length} 套万奥属性符文方案，点击「立即运行对比」即可查看收益最高项`, "ok");
  }

  function generateOmniumCoreCompareInCompareTab() {
    const slots = state.gamedata?.omnium_slots || [];
    const coreSlot = slots.find((s) => s.slot_id === "core");
    const capSlot = slots.find((s) => s.slot_id === "capstone");
    if (!coreSlot || !capSlot) return;
    const baseMap = { ...state.omniumSlotSelected };
    if (!Object.keys(baseMap).length) {
      baseMap.utility = 136816;
      baseMap.lingering = 136817;
      baseMap.stat = 136815;
      baseMap.empowerment = 141294;
      baseMap.apex = 141198;
    }
    const sets = [];
    for (const c of coreSlot.entries) {
      for (const cap of capSlot.entries) {
        const m = { ...baseMap, core: c.entry_id, capstone: cap.entry_id };
        sets.push({
          id: state.nextCompareId++,
          name: `万奥核心×强化：${c.name_zh.replace("符文", "")} + ${cap.name_zh.replace("符文", "")}`,
          snippet: `omnium_talents=${buildCanonicalOmniumString(m)}`,
        });
      }
    }
    state.compareSets = sets;
    revealCompareBanner(`已生成 ${sets.length} 套万奥宝典「核心 × 强化」组合方案，点击右侧按钮立即运行对比：`);
    toast(`已生成 ${sets.length} 套万奥核心×强化方案，点击「立即运行对比」开始测算`, "ok");
  }

  // ---- Running Simulation & SSE ----
  async function startSimulation() {
    const rawProfile = $("simcInput").value.trim();
    if (!rawProfile) {
      toast("请先粘贴 /simc 档案或载入本机档案", "err");
      return;
    }

    if (state.mode === "stat_optimize") {
      const check = validateStatConstraints();
      if (!check.valid) {
        toast(check.error || "属性约束存在冲突，请检查固定值或下限设置", "err");
        return;
      }
      const soSum = getJointDimsSummary("stat_optimize");
      if (soSum.exceeds) {
        toast(`最优属性分配联合搭配总数 (${soSum.total}) 超过上限 ${soSum.maxLimit} 组，请减少勾选数量`, "err");
        return;
      }
    }

    if (state.mode === "quick") {
      const qSum = getJointDimsSummary("quick");
      if (qSum.exceeds) {
        toast(`快速基线联合对比总数 (${qSum.total}) 超过上限 ${qSum.maxLimit} 组，请缩小勾选范围`, "err");
        return;
      }
    }

    if (state.mode === "top_gear" && state.topGearPreview?.exceeds_limit) {
      toast(`组合总数 (${state.topGearPreview.total_combinations}) 超过上限 ${state.topGearPreview.max_limit} 组，请缩小勾选范围`, "err");
      return;
    }

    if (state.mode === "compare") {
      const validCmpCount = state.compareSets.filter((s) => s.snippet.trim()).length;
      if (validCmpCount > 2000) {
        toast(`自定义对比方案总数 (${validCmpCount}) 超过上限 2000 组，请适当减少方案数量`, "err");
        return;
      }
    }

    const activeOptStats = ["crit", "haste", "mastery", "versatility"].filter(
      (s) => (state.statConstraints[s]?.mode || "free") !== "fixed"
    );

    const activeJointPayload =
      state.mode === "quick" || state.mode === "top_gear" || state.mode === "stat_optimize"
        ? getJointDimsPayload(state.mode)
        : { flasks: [], foods: [], potions: [], omnium_sets: [], gems: { keep_current: false, unique_gems: [], fill_gems: [] }, enchants: {} };

    const payload = {
      profile: rawProfile,
      mode: state.mode,
      options: collectSimOptions(),
      top_gear_selected_uids: state.mode === "top_gear" ? [...state.selectedBagUids] : [],
      top_gear_empty_offhand: state.mode === "top_gear" && $("chkEmptyOffhand").checked,
      joint_dimensions: activeJointPayload,
      compare_sets:
        state.mode === "compare"
          ? state.compareSets.filter((s) => s.snippet.trim()).map((s) => ({ name: s.name, snippet: s.snippet }))
          : [],
      override_talents: state.mode === "quick" ? $("quickLoadoutSelect").value || null : null,
      override_omnium_talents: getOmniumOverridePayload(),
      strip_experimental: $("chkStripExperimental").checked,
      stat_optimize_config: {
        budget: state.statOptBudget,
        active_stats: activeOptStats,
        stat_constraints: state.statConstraints,
        min_pcts: {
          crit: Number($("minPctCrit").value) || 0,
          haste: Number($("minPctHaste").value) || 0,
          mastery: Number($("minPctMastery").value) || 0,
          versatility: Number($("minPctVers").value) || 0,
        },
        max_pcts: {
          crit: Number($("maxPctCrit").value ?? 100),
          haste: Number($("maxPctHaste").value ?? 100),
          mastery: Number($("maxPctMastery").value ?? 100),
          versatility: Number($("maxPctVers").value ?? 100),
        },
        enable_reforge: $("chkEnableReforge").checked,
        reforge_stat_a: $("selReforgeA").value,
        reforge_stat_b: $("selReforgeB").value,
        joint_dimensions: state.mode === "stat_optimize" ? activeJointPayload : { flasks: [], foods: [], potions: [], omnium_sets: [], gems: { keep_current: false, unique_gems: [], fill_gems: [] }, enchants: {} },
      },
    };

    $("btnRunSim").disabled = true;
    try {
      const res = await api("/api/sims", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast("模拟任务已提交", "ok");
      openRunView(res.run_id, true);
      $("resultPanel").scrollIntoView({ behavior: "smooth", block: "start" });
      loadHistory();
      loadEngineStatus();
    } catch (err) {
      toast(err.message, "err");
    } finally {
      $("btnRunSim").disabled = false;
    }
  }

  function closeStream() {
    if (state.activeEventSource) {
      state.activeEventSource.close();
      state.activeEventSource = null;
    }
  }

  async function openRunView(runId, subscribe = false) {
    closeStream();
    state.activeRunId = runId;
    $("resultPanel").classList.remove("hidden");
    $("liveLogConsole").textContent = "";
    $("errorBox").classList.add("hidden");
    $("resultBody").innerHTML = "";
    highlightActiveHistory();

    if (subscribe) {
      const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/stream`);
      state.activeEventSource = es;

      es.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "snapshot" || msg.type === "status") {
            renderJobState(msg.job);
            if (msg.job.logs && msg.job.logs.length) {
              $("liveLogConsole").textContent = msg.job.logs.join("\n");
            }
          } else if (msg.type === "progress") {
            $("progressBox").classList.remove("hidden");
            $("progressFill").style.width = `${msg.progress || 0}%`;
            $("progressPctText").textContent = `${msg.progress || 0}%`;
            $("progressStageText").textContent = msg.stage || "模拟计算中...";
            if (msg.log) {
              const con = $("liveLogConsole");
              con.textContent += (con.textContent ? "\n" : "") + msg.log;
              con.scrollTop = con.scrollHeight;
            }
          } else if (msg.type === "done" || msg.type === "error" || msg.type === "cancelled") {
            renderJobState(msg.job);
            closeStream();
            loadHistory();
            loadEngineStatus();
          }
        } catch (_) {}
      };
      es.onerror = () => {
        closeStream();
        api(`/api/runs/${encodeURIComponent(runId)}`).then(renderJobState).catch(() => {});
      };
    } else {
      try {
        const job = await api(`/api/runs/${encodeURIComponent(runId)}`);
        renderJobState(job);
        if (job.status === "queued" || job.status === "running") {
          openRunView(runId, true);
        }
      } catch (err) {
        toast(`加载记录失败：${err.message}`, "err");
      }
    }
  }

  function renderJobState(job) {
    const modeLabel = MODE_LABELS[job.mode] || job.mode;
    const charName = job.character?.name || "角色";
    $("resultPanelTitle").textContent = `${charName} · ${modeLabel}`;

    const tag = $("resultStatusTag");
    tag.className = `status-tag ${job.status}`;
    const statusText = {
      queued: "排队中",
      running: "模拟中",
      completed: "已完成",
      failed: "失败",
      cancelled: "已取消",
    };
    tag.textContent = statusText[job.status] || job.status;

    const actions = $("resultActions");
    actions.innerHTML = "";
    if (job.has_html_report) {
      actions.innerHTML += `<a class="btn btn-primary btn-sm" href="/api/runs/${encodeURIComponent(job.run_id)}/report" target="_blank" rel="noopener">打开原生 HTML 报告</a>`;
    }
    actions.innerHTML += `<a class="btn btn-subtle btn-sm" href="/api/runs/${encodeURIComponent(job.run_id)}/input" target="_blank" rel="noopener">查看输入配置</a>`;

    const pBox = $("progressBox");
    const eBox = $("errorBox");
    const rBody = $("resultBody");

    if (job.status === "queued" || job.status === "running") {
      pBox.classList.remove("hidden");
      eBox.classList.add("hidden");
      $("progressFill").style.width = `${job.progress || 0}%`;
      $("progressPctText").textContent = `${job.progress || 0}%`;
      $("progressStageText").textContent = job.stage || "处理中...";
      rBody.innerHTML = "";
      return;
    }

    pBox.classList.add("hidden");
    if (job.status === "failed" || job.status === "cancelled") {
      eBox.classList.remove("hidden");
      eBox.textContent = job.error || (job.status === "cancelled" ? "任务已被用户取消。" : "模拟失败。");
      rBody.innerHTML = "";
      return;
    }

    eBox.classList.add("hidden");
    if (job.result) {
      renderCompletedResult(job);
    }
  }

  // ---- Pure Local SVG Reforge Plot Renderer ----
  function renderReforgePlotSvg(rf) {
    const pts = rf?.points || [];
    if (pts.length < 2) return "";

    const W = 720;
    const H = 250;
    const padL = 72;
    const padR = 26;
    const padT = 26;
    const padB = 44;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const minX = Math.min(...pts.map((p) => p.delta));
    const maxX = Math.max(...pts.map((p) => p.delta));
    const spanX = Math.max(1, maxX - minX);

    const dpsVals = pts.map((p) => p.dps);
    const rawMinY = Math.min(...dpsVals);
    const rawMaxY = Math.max(...dpsVals);
    const padY = Math.max((rawMaxY - rawMinY) * 0.16, rawMaxY * 0.004, 100);
    const minY = rawMinY - padY;
    const maxY = rawMaxY + padY;
    const spanY = Math.max(1, maxY - minY);

    const xOf = (d) => padL + ((d - minX) / spanX) * plotW;
    const yOf = (y) => padT + plotH - ((y - minY) / spanY) * plotH;

    // Peak & Anchor
    let peakPt = pts[0];
    let anchorPt = pts.find((p) => p.is_anchor) || null;
    for (const p of pts) {
      if (p.dps > peakPt.dps) peakPt = p;
    }

    const linePoints = pts.map((p) => `${xOf(p.delta).toFixed(1)},${yOf(p.dps).toFixed(1)}`).join(" ");
    const areaPath =
      `M ${xOf(pts[0].delta).toFixed(1)},${(padT + plotH).toFixed(1)} ` +
      pts.map((p) => `L ${xOf(p.delta).toFixed(1)},${yOf(p.dps).toFixed(1)}`).join(" ") +
      ` L ${xOf(pts[pts.length - 1].delta).toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

    // Horizontal Y gridlines (5 ticks)
    const yTicks = [];
    for (let i = 0; i <= 4; i++) {
      const val = minY + (spanY * i) / 4;
      const y = yOf(val);
      yTicks.push(`
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#202838" stroke-dasharray="3,3" />
        <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#8895ae" font-size="11" font-family="SF Mono, ui-monospace, monospace">${formatNumber(val, 0)}</text>
      `);
    }

    // Vertical baseline dashed marker at delta = 0
    let anchorLine = "";
    if (anchorPt) {
      const ax = xOf(0);
      anchorLine = `
        <line x1="${ax.toFixed(1)}" y1="${padT}" x2="${ax.toFixed(1)}" y2="${padT + plotH}" stroke="#8b68e8" stroke-width="1.5" stroke-dasharray="4,4" />
        <text x="${ax.toFixed(1)}" y="${padT - 8}" text-anchor="middle" fill="#b9a0ff" font-size="11">当前基线 (0)</text>
      `;
    }

    // X ticks (up to 7 evenly picked points)
    const xTickIndices = new Set([0, pts.length - 1]);
    const stepIdx = Math.max(1, Math.floor((pts.length - 1) / 5));
    for (let i = 0; i < pts.length; i += stepIdx) xTickIndices.add(i);
    const xTicks = [...xTickIndices]
      .sort((a, b) => a - b)
      .map((i) => {
        const p = pts[i];
        const x = xOf(p.delta);
        const sign = p.delta > 0 ? "+" : "";
        return `<text x="${x.toFixed(1)}" y="${H - 18}" text-anchor="middle" fill="#8895ae" font-size="10.5" font-family="SF Mono, ui-monospace, monospace">${sign}${p.delta}</text>`;
      })
      .join("");

    // Data point dots with native SVG hover tooltips
    const dots = pts
      .map((p) => {
        const cx = xOf(p.delta).toFixed(1);
        const cy = yOf(p.dps).toFixed(1);
        const isPeak = p === peakPt;
        const isAnc = p.is_anchor;
        const fill = isPeak ? "#e9be71" : isAnc ? "#8b68e8" : "#38bdf8";
        const r = isPeak ? 5.5 : isAnc ? 4.8 : 3.6;
        const sign = p.delta > 0 ? "+" : "";
        const dSign = p.delta_dps > 0 ? "+" : "";
        const tip = `${rf.stat_a_zh} ${sign}${p.delta} (${p.stat_a_rating}) / ${rf.stat_b_zh} ${p.stat_b_rating} → ${formatNumber(p.dps, 1)} DPS (${dSign}${formatNumber(p.delta_dps, 1)}, ${dSign}${formatNumber(p.delta_pct, 2)}%)`;
        return `
          <g>
            <circle cx="${cx}" cy="${cy}" r="${r}" fill="${fill}" stroke="#0a0c10" stroke-width="1.5">
              <title>${escapeHtml(tip)}</title>
            </circle>
          </g>
        `;
      })
      .join("");

    const peakSign = peakPt.delta > 0 ? "+" : "";
    const peakDpsSign = peakPt.delta_dps > 0 ? "+" : "";

    return `
      <div class="reforge-chart-box">
        <div class="reforge-chart-head">
          <span><strong>双属性互换趋势图：${escapeHtml(rf.stat_a_zh)} ↔ ${escapeHtml(rf.stat_b_zh)}</strong>（横轴为向「${escapeHtml(rf.stat_a_zh)}」转移的绿字点数，悬停节点查看明细）</span>
          <span class="mono" style="color:var(--gold-bright)">峰值：${escapeHtml(rf.stat_a_zh)} ${peakSign}${peakPt.delta} → ${formatNumber(peakPt.dps, 1)} DPS (${peakDpsSign}${formatNumber(peakPt.delta_pct, 2)}%)</span>
        </div>
        <div class="reforge-svg-wrap">
          <svg class="reforge-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="双属性互换 DPS 曲线图">
            <defs>
              <linearGradient id="rfGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#d4a656" stop-opacity="0.28" />
                <stop offset="100%" stop-color="#d4a656" stop-opacity="0.02" />
              </linearGradient>
            </defs>
            ${yTicks.join("")}
            ${anchorLine}
            <path d="${areaPath}" fill="url(#rfGrad)" />
            <polyline points="${linePoints}" fill="none" stroke="#e9be71" stroke-width="2.4" stroke-linejoin="round" />
            ${dots}
            ${xTicks}
            <text x="${padL + plotW / 2}" y="${H - 3}" text-anchor="middle" fill="#68758f" font-size="11">← 更多 ${escapeHtml(rf.stat_b_zh)} | 更多 ${escapeHtml(rf.stat_a_zh)} →</text>
          </svg>
        </div>
      </div>
    `;
  }

  function renderFullBuffStatBadges(statsObj) {
    if (!statsObj) return "";
    const br = statsObj.ratings || {};
    const bp = statsObj.pcts || {};
    const mp = statsObj.main_primary || { zh: "主属性", value: 0 };
    return `
      <div class="winner-stats-strip">
        <div class="winner-stat-badge" style="--stat-color:#e9be71">
          <span class="ws-label">${escapeHtml(mp.zh)} (满Buff)</span>
          <span class="ws-val">${formatNumber(mp.value, 0)}</span>
          <span class="ws-pct">主属性</span>
        </div>
        <div class="winner-stat-badge" style="--stat-color:#f59e0b">
          <span class="ws-label">暴击 (Crit)</span>
          <span class="ws-val">${formatNumber(br.crit, 0)}</span>
          <span class="ws-pct">${Number(bp.crit || 0).toFixed(2)}%</span>
        </div>
        <div class="winner-stat-badge" style="--stat-color:#38bdf8">
          <span class="ws-label">急速 (Haste)</span>
          <span class="ws-val">${formatNumber(br.haste, 0)}</span>
          <span class="ws-pct">${Number(bp.haste || 0).toFixed(2)}%</span>
        </div>
        <div class="winner-stat-badge" style="--stat-color:#a855f7">
          <span class="ws-label">精通 (Mastery)</span>
          <span class="ws-val">${formatNumber(br.mastery, 0)}</span>
          <span class="ws-pct">${Number(bp.mastery || 0).toFixed(2)}%</span>
        </div>
        <div class="winner-stat-badge" style="--stat-color:#34d399">
          <span class="ws-label">全能 (Vers)</span>
          <span class="ws-val">${formatNumber(br.versatility, 0)}</span>
          <span class="ws-pct">${Number(bp.versatility || 0).toFixed(2)}%</span>
        </div>
      </div>
    `;
  }

  function renderWinnerBanner(winner, extraBodyHtml = "", actionsHtml = "") {
    if (!winner) return "";
    const dSign = winner.delta_dps > 0 ? "+" : "";
    const dCls = winner.delta_dps > 0.5 ? "delta-pos" : winner.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
    const deltaLabel = winner.is_baseline
      ? "当前基线已是最高"
      : `较当前 ${dSign}${formatNumber(winner.delta_dps, 1)} DPS (${dSign}${formatNumber(winner.delta_pct, 2)}%)`;

    const kickerMap = {
      omnium: "🏆 最优万奥宝典推荐结论",
      consumable_matrix: "🏆 最优合剂 × 食物组合推荐结论",
      quick_joint: "🏆 冠军推荐组合（快速基线联合对比）",
      top_gear_joint: "🏆 终极一站式配装推荐结论",
      stat_optimize: "🏆 当前装等最优次属性配比结论",
      stat_optimize_joint: "🏆 终极联合最优方案（搭配 × 最优装备绿字）",
      top_gear: "🏆 最优配装组合推荐结论",
      compare: "🏆 最优方案对比推荐结论",
    };
    const kicker = kickerMap[winner.category] || "🏆 最优推荐结论";

    return `
      <div class="winner-banner">
        <div class="winner-banner-top">
          <div class="winner-headline">
            <span class="winner-kicker">${kicker}</span>
            <div class="winner-title">${escapeHtml(winner.title)}</div>
            ${winner.subtitle ? `<div class="winner-subtitle">${escapeHtml(winner.subtitle)}</div>` : ""}
          </div>
          <div class="winner-dps-box">
            <span class="winner-dps-num">${formatNumber(winner.dps, 1)} DPS</span>
            <span class="winner-dps-delta ${dCls}">${deltaLabel}</span>
          </div>
        </div>
        ${extraBodyHtml}
        ${actionsHtml ? `<div class="winner-actions-row">${actionsHtml}</div>` : ""}
      </div>
    `;
  }

  function renderStatOptimizerResult(job) {
    const r = job.result;
    const b = r.baseline;
    const opt = r.stat_optimizer;
    const best = opt.best;
    const isJoint = Boolean(opt.joint_mode);
    const wc = opt.winner_combo || null;
    const opts = job.options || {};
    const fightName = FIGHT_LABELS[opts.fight_style] || opts.fight_style || "Patchwerk";
    const gainSign = best.delta_dps > 0 ? "+" : "";

    let html = "";
    if (r.winner_summary) {
      let extraWinnerHtml = "";
      if (isJoint && wc) {
        const dimPills = [];
        if (wc.enchant_overridden) dimPills.push(`<span class="winner-dim-pill"><b>附魔</b> ${escapeHtml(wc.enchant_short)}</span>`);
        if (wc.gem_overridden) dimPills.push(`<span class="winner-dim-pill"><b>宝石</b> ${escapeHtml(wc.gem_short)}</span>`);
        dimPills.push(`<span class="winner-dim-pill"><b>万奥</b> ${escapeHtml(wc.omnium_name)}</span>`);
        dimPills.push(`<span class="winner-dim-pill"><b>合剂</b> ${escapeHtml(wc.flask_short)}</span>`);
        dimPills.push(`<span class="winner-dim-pill"><b>食物</b> ${escapeHtml(wc.food_short)}</span>`);
        if (wc.potion_overridden) dimPills.push(`<span class="winner-dim-pill"><b>药水</b> ${escapeHtml(wc.potion_short)}</span>`);

        const fixedMap = opt.fixed_values || {};
        const allocBadges = ["crit", "haste", "mastery", "versatility"]
          .map((s) => {
            const isFix = fixedMap[s] !== undefined;
            return `<span class="diff-pill" style="border-color:${STAT_COLORS[s]}55;color:${STAT_COLORS[s]}">${STAT_LABELS[s]} <strong>${best.alloc[s]}</strong>${isFix ? " [固定]" : ""}</span>`;
          })
          .join("");
        const screenedBadge = opt.joint_screened_mode
          ? `<div style="margin-top:4px;"><span class="smart-stage-badge">⚡ 三阶段智能联合寻优 · 阶段 1 分 ${opt.stage0_batches || 1} 批海选 ${opt.joint_total_combos} 组 → 阶段 2 Top ${opt.joint_screened_combos || (opt.combo_rankings || []).length} 绿字探索 → 阶段 3 Top ${opt.joint_refined_combos} 精修定榜</span></div>`
          : "";
        extraWinnerHtml = `
          <div class="winner-dim-row">${dimPills.join("")}</div>
          ${screenedBadge}
          <div class="winner-alloc-strip">
            <span class="winner-alloc-label">最优装备绿字配比：</span>
            ${allocBadges}
            <span class="diff-pill" style="border-color:rgba(56,201,130,0.45);color:var(--gain)">✓ 装备总绿字守恒 ${opt.total_gear_rating} (Δ=${opt.gear_conservation_delta})</span>
          </div>
          ${renderFullBuffStatBadges(wc.buffed_stats)}
        `;
      }
      html += renderWinnerBanner(r.winner_summary, extraWinnerHtml, "");
    }

    const totalEval = (opt.stage0_screen_evaluated || 0) + (opt.stage1_evaluated || 0) + (opt.stage2_evaluated || 0);
    const heroLabel = isJoint
      ? `终极联合最优 DPS (${escapeHtml(opt.joint_formula)} · 共评测 ${totalEval} 候选)`
      : `理论最优绿字配比 DPS (${escapeHtml(opt.budget_label)}档 · ${opt.exact_mode ? "确定配比精准测算" : `两阶段共评测 ${totalEval} 组`})`;

    html += `
      <div class="dps-hero">
        <div class="dps-hero-main">
          <span class="dps-hero-label">${heroLabel}</span>
          <span class="dps-hero-number">${formatNumber(best.dps, 1)}</span>
          <span class="dps-hero-sub">当前基线 ${formatNumber(b.dps, 1)} · 预计提升 <strong style="color:${best.delta_dps > 0 ? "var(--gain)" : "var(--text-dim)"}">${gainSign}${formatNumber(best.delta_dps, 1)} DPS (${gainSign}${formatNumber(best.delta_pct, 2)}%)</strong></span>
        </div>
        <div class="dps-hero-stats">
          <div class="stat-kv"><span class="stat-k">战斗模型</span><span class="stat-v">${escapeHtml(fightName)} (${opts.desired_targets || 1}目标)</span></div>
          <div class="stat-kv"><span class="stat-k">装备总绿字</span><span class="stat-v">${opt.total_gear_rating}${opt.fixed_total_rating ? ` (已固定 ${opt.fixed_total_rating})` : ""}</span></div>
          <div class="stat-kv"><span class="stat-k">高精度迭代</span><span class="stat-v">${formatNumber(b.iterations, 0)} 次</span></div>
          <div class="stat-kv"><span class="stat-k">总耗时 / 版本</span><span class="stat-v">${b.wall_seconds}s · ${escapeHtml(r.engine_meta?.wow_version || "12.1.7")}</span></div>
        </div>
      </div>
    `;

    // Strict Conservation Banner
    const fixedTags = (opt.comparison || [])
      .filter((st) => st.constraint_mode && st.constraint_mode !== "free")
      .map((st) => `${st.zh}：${st.constraint_label}`);
    const buffedTxt = isJoint
      ? `冠军搭配满 Buff 总次属性 ${opt.optimal_total_buffed_rating}`
      : `满 Buff 总和 ${opt.total_buffed_rating} → ${opt.optimal_total_buffed_rating}（Δ = ${opt.buffed_conservation_delta}）`;
    html += `
      <div class="conservation-banner">
        <span><strong>✓ 装备总绿字严格守恒验证通过</strong>：装备副属性总和 ${opt.total_gear_rating} → ${opt.optimal_total_gear_rating}（Δ = ${opt.gear_conservation_delta}）；${buffedTxt}</span>
        <span class="mono">${fixedTags.length ? `已生效约束：${escapeHtml(fixedTags.join(" · "))}` : best.is_current_optimal ? "当前配比已处于最优区间" : "已考虑真实边际递减 DR 与消耗品/符文"}</span>
      </div>
    `;

    // 4-Stat Current vs Optimal Comparison Cards
    const compCards = (opt.comparison || [])
      .map((st) => {
        const dCls = st.delta_gear > 0 ? "pos" : st.delta_gear < 0 ? "neg" : "zero";
        const dSign = st.delta_gear > 0 ? "+" : "";
        const pctSign = st.delta_pct_panel > 0 ? "+" : "";
        let cTag = "";
        if (st.constraint_mode === "fixed" || st.locked) {
          cTag = `<span class="opt-constraint-tag fixed">固定 ${st.optimal_gear}</span>`;
        } else if (st.constraint_mode === "min") {
          cTag = `<span class="opt-constraint-tag min">下限 ≥ ${st.constraint_value}</span>`;
        }
        return `
          <div class="opt-stat-card" style="--stat-color:${st.color}">
            <div class="opt-stat-head">
              <span class="opt-stat-name" style="color:${st.color}">${escapeHtml(st.zh)}${cTag}</span>
              <span class="opt-delta-badge ${dCls}">${dSign}${st.delta_gear}</span>
            </div>
            <div class="opt-stat-nums">
              <span class="opt-cur-num">${st.current_gear}</span>
              <span class="opt-arrow">→</span>
              <span class="opt-best-num">${st.optimal_gear}</span>
            </div>
            <div class="opt-stat-sub">
              <span>装备占比 ${st.current_ratio}% → <strong>${st.optimal_ratio}%</strong></span>
              <span>满Buff总绿字 ${st.current_buffed} → <strong>${st.optimal_buffed}</strong>${st.consumable_bonus ? ` (增益 ${st.consumable_bonus > 0 ? "+" : ""}${st.consumable_bonus})` : ""}</span>
              <span>面板 ${st.current_pct.toFixed(2)}% → <strong>${st.optimal_pct.toFixed(2)}%</strong> (${pctSign}${st.delta_pct_panel.toFixed(2)}%)</span>
            </div>
            <div class="opt-dual-bars">
              <div class="opt-mini-bar-row">
                <span>当前</span>
                <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, st.current_ratio)}%;background:#51607c"></div></div>
                <span>${st.current_ratio}%</span>
              </div>
              <div class="opt-mini-bar-row">
                <span>最优</span>
                <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, st.optimal_ratio)}%;background:${st.color}"></div></div>
                <span>${st.optimal_ratio}%</span>
              </div>
            </div>
          </div>
        `;
      })
      .join("");
    html += `<div class="section-subhead">${isJoint ? "当前属性 vs 终极冠军最优属性对比（装备绿字 / 叠加符文合剂食物后满 Buff 面板）" : "当前属性 vs 最优属性对比（装备绿字 / 消耗品加成后总次属性 / 满 Buff 面板百分比）"}</div><div class="opt-compare-grid">${compCards}</div>`;

    // Joint Multi-Combo Leaderboard: Each (Enchant / Gem / Omnium / Flask / Food / Potion) Optimal Gear & Extreme DPS
    const comboRows = isJoint ? opt.combo_rankings || [] : [];
    if (isJoint && comboRows.length) {
      const showEnch = Boolean(opt.joint_has_enchant);
      const showGem = Boolean(opt.joint_has_gem);
      const showPot = Boolean(opt.joint_has_potion);
      const lbTitle = opt.joint_screened_mode
        ? `不同搭配各自最优绿字与极限 DPS 排行榜（海选 ${opt.joint_total_combos} 组 → 入围 ${comboRows.length} 组 · Top ${opt.joint_refined_combos} 局部精修）`
        : `不同搭配各自最优绿字与极限 DPS 排行榜（共 ${comboRows.length} 组 · Top ${opt.joint_refined_combos} 局部精修）`;
      html += `
        <div class="section-subhead-row">
          <div class="section-subhead" style="margin:0;">${lbTitle}</div>
          <input type="text" id="jointOptSearchInput" class="input-sm" placeholder="搜索万奥 / 合剂 / 食物 / 宝石 / 附魔..." />
        </div>
        <div class="opt-table-wrap">
          <table class="opt-table" id="jointOptRankingTable">
            <thead>
              <tr>
                <th>排名</th>
                ${showEnch ? `<th class="left-cell">附魔</th>` : ""}
                ${showGem ? `<th class="left-cell">宝石</th>` : ""}
                <th class="left-cell">万奥符文</th>
                <th class="left-cell">合剂</th>
                <th class="left-cell">食物</th>
                ${showPot ? `<th class="left-cell">战斗药水</th>` : ""}
                <th>最优装备绿字 (暴/急/精/全)</th>
                <th>满Buff面板 (暴/急/精/全)</th>
                <th>极限 DPS</th>
                <th>较当前提升</th>
              </tr>
            </thead>
            <tbody id="jointOptRankingTbody"></tbody>
          </table>
        </div>
      `;
    }

    // Reforge Plot SVG
    if (opt.reforge_plot?.enabled && opt.reforge_plot.points?.length >= 2) {
      const rfSub = opt.reforge_plot.combo_name ? ` — 基于冠军搭配「${escapeHtml(opt.reforge_plot.combo_name)}」` : "";
      html += `<div class="section-subhead">双属性互换曲线 (Reforge Plot)${rfSub}</div>`;
      html += renderReforgePlotSvg(opt.reforge_plot);
    }

    // Top Local Allocations Ranking (Bar Chart + Table)
    const topRows = opt.top_allocations || [];
    if (topRows.length) {
      const maxMean = Math.max(...topRows.map((x) => x.mean), 1);
      const minMean = Math.min(...topRows.map((x) => x.mean), 0);
      const span = Math.max(maxMean - minMean, maxMean * 0.04, 1);

      const barRows = topRows
        .slice(0, 8)
        .map((row) => {
          const widthPct = Math.max(12, Math.min(100, ((row.mean - (minMean - span * 0.35)) / (maxMean - (minMean - span * 0.35))) * 100));
          const deltaCls = row.delta_dps > 0.5 ? "delta-pos" : row.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
          const sign = row.delta_dps > 0 ? "+" : "";
          const deltaText = row.is_baseline
            ? "当前基线"
            : `${sign}${formatNumber(row.delta_dps, 1)} (${sign}${formatNumber(row.delta_pct, 2)}%)`;
          return `
            <div class="rank-row ${row.rank === 1 ? "top1" : ""} ${row.is_baseline ? "baseline" : ""}">
              <div class="rank-top">
                <div class="rank-left">
                  <span class="rank-num">#${row.rank}</span>
                  <span class="rank-title">${escapeHtml(row.name)}</span>
                </div>
                <div class="rank-right">
                  <span class="${deltaCls}">${deltaText}</span>
                  <span class="rank-dps">${formatNumber(row.mean, 1)}</span>
                </div>
              </div>
              <div class="bar-track">
                <div class="bar-fill ${row.rank === 1 ? "gold" : row.delta_dps > 0 ? "gain" : ""}" style="width:${widthPct.toFixed(1)}%"></div>
              </div>
            </div>
          `;
        })
        .join("");

      const trs = topRows
        .map((row) => {
          const sign = row.delta_dps > 0 ? "+" : "";
          const dCls = row.delta_dps > 0.5 ? "delta-pos" : row.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
          return `
            <tr class="${row.rank === 1 ? "top1-row" : ""} ${row.is_baseline ? "baseline-row" : ""}">
              <td>#${row.rank}</td>
              <td>${row.is_baseline ? "当前基线" : `方案 #${row.rank}`}</td>
              <td style="color:#f59e0b">${row.alloc.crit} <span class="muted-text">(${row.ratios.crit}%)</span></td>
              <td style="color:#38bdf8">${row.alloc.haste} <span class="muted-text">(${row.ratios.haste}%)</span></td>
              <td style="color:#a855f7">${row.alloc.mastery} <span class="muted-text">(${row.ratios.mastery}%)</span></td>
              <td style="color:#34d399">${row.alloc.versatility} <span class="muted-text">(${row.ratios.versatility}%)</span></td>
              <td>${row.total_gear_rating}</td>
              <td><strong>${formatNumber(row.mean, 1)}</strong></td>
              <td class="${dCls}">${row.is_baseline ? "0.0 (0.00%)" : `${sign}${formatNumber(row.delta_dps, 1)} (${sign}${formatNumber(row.delta_pct, 2)}%)`}</td>
            </tr>
          `;
        })
        .join("");

      html += `
        <div class="section-subhead">${isJoint ? `冠军搭配下局部候选 Top 绿字配比（共 ${topRows.length} 组）` : `Top 绿字配比方案排行（共展示前 ${topRows.length} 名）`}</div>
        <div class="rank-list" style="margin-bottom:12px;">${barRows}</div>
        <div class="opt-table-wrap">
          <table class="opt-table">
            <thead>
              <tr>
                <th>排名</th>
                <th>标识</th>
                <th>暴击</th>
                <th>急速</th>
                <th>精通</th>
                <th>全能</th>
                <th>总绿字</th>
                <th>平均 DPS</th>
                <th>相对基线提升</th>
              </tr>
            </thead>
            <tbody>${trs}</tbody>
          </table>
        </div>
      `;
    }

    $("resultBody").innerHTML = html;

    // Bind live search for Joint Optimizer Combo Leaderboard
    if (isJoint && comboRows.length) {
      const showEnch = Boolean(opt.joint_has_enchant);
      const showGem = Boolean(opt.joint_has_gem);
      const showPot = Boolean(opt.joint_has_potion);
      const renderComboRows = (q) => {
        const kw = (q || "").trim().toLowerCase();
        const filtered = comboRows.filter((row) => {
          if (!kw) return true;
          const hay = [row.name, row.enchant_label, row.gem_label, row.omnium_name, row.flask_label, row.food_label, row.potion_label]
            .filter(Boolean)
            .join(" ")
            .toLowerCase();
          return hay.includes(kw);
        });
        const tbody = $("jointOptRankingTbody");
        if (!tbody) return;
        tbody.innerHTML = filtered
          .map((row) => {
            const dSign = row.delta_dps > 0 ? "+" : "";
            const dCls = row.delta_dps > 0.5 ? "delta-pos" : row.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
            const a = row.alloc || {};
            const pc = row.buffed_stats?.pcts || {};
            const refTag = row.refined ? `<span class="mini-tag ench" style="margin-left:4px;">精修</span>` : "";
            return `
              <tr class="${row.rank === 1 ? "top1-row" : ""}">
                <td>${row.rank === 1 ? "🏆 #1" : `#${row.rank}`}${refTag}</td>
                ${showEnch ? `<td class="left-cell" title="${escapeHtml(row.enchant_label || "")}">${escapeHtml(row.enchant_short || "原附魔")}</td>` : ""}
                ${showGem ? `<td class="left-cell" title="${escapeHtml(row.gem_label || "")}">${escapeHtml(row.gem_short || "原宝石")}</td>` : ""}
                <td class="left-cell" title="${escapeHtml(row.omnium_summary || "")}">${escapeHtml(row.omnium_name || "--")}</td>
                <td class="left-cell" title="${escapeHtml(row.flask_label || "")}">${escapeHtml(row.flask_short || "--")}</td>
                <td class="left-cell" title="${escapeHtml(row.food_label || "")}">${escapeHtml(row.food_short || "--")}</td>
                ${showPot ? `<td class="left-cell" title="${escapeHtml(row.potion_label || "")}">${escapeHtml(row.potion_short || "--")}</td>` : ""}
                <td>
                  <span style="color:#f59e0b">${a.crit}</span> /
                  <span style="color:#38bdf8">${a.haste}</span> /
                  <span style="color:#a855f7">${a.mastery}</span> /
                  <span style="color:#34d399">${a.versatility}</span>
                </td>
                <td>
                  <span style="color:#f59e0b">${Number(pc.crit || 0).toFixed(1)}%</span> /
                  <span style="color:#38bdf8">${Number(pc.haste || 0).toFixed(1)}%</span> /
                  <span style="color:#a855f7">${Number(pc.mastery || 0).toFixed(1)}%</span> /
                  <span style="color:#34d399">${Number(pc.versatility || 0).toFixed(1)}%</span>
                </td>
                <td><strong>${formatNumber(row.mean, 1)}</strong></td>
                <td class="${dCls}">${dSign}${formatNumber(row.delta_dps, 1)} (${dSign}${formatNumber(row.delta_pct, 2)}%)</td>
              </tr>
            `;
          })
          .join("");
      };
      renderComboRows("");
      const inp = $("jointOptSearchInput");
      if (inp) inp.addEventListener("input", (e) => renderComboRows(e.target.value));
    }
  }

  // ---- Unified Joint Simulation Renderer (Quick Sim Joint & Top Gear All-in-One) ----
  function renderJointSimResult(job) {
    const r = job.result;
    const b = r.baseline;
    const js = r.joint_sim;
    const best = js.best;
    const rows = js.rows || [];
    const opts = job.options || {};
    const fightName = FIGHT_LABELS[opts.fight_style] || opts.fight_style || "Patchwerk";
    const isTopGear = js.kind === "top_gear";

    let html = "";

    // 1. Champion Conclusion Card
    if (best) {
      const dimPills = [];
      if (isTopGear) dimPills.push(`<span class="winner-dim-pill gear"><b>配装</b> ${escapeHtml(best.gear_label)}</span>`);
      if (js.has_enchant_col) dimPills.push(`<span class="winner-dim-pill"><b>附魔</b> ${escapeHtml(best.enchant_short)}</span>`);
      if (js.has_gem_col) dimPills.push(`<span class="winner-dim-pill"><b>宝石</b> ${escapeHtml(best.gem_short)}</span>`);
      dimPills.push(`<span class="winner-dim-pill"><b>万奥</b> ${escapeHtml(best.omnium_name)}</span>`);
      dimPills.push(`<span class="winner-dim-pill"><b>合剂</b> ${escapeHtml(best.flask_short)}</span>`);
      dimPills.push(`<span class="winner-dim-pill"><b>食物</b> ${escapeHtml(best.food_short)}</span>`);
      if (js.has_potion_col) dimPills.push(`<span class="winner-dim-pill"><b>药水</b> ${escapeHtml(best.potion_short || "当前药水")}</span>`);

      const twoStagePill = js.two_stage
        ? `<div style="margin-top:2px;"><span class="smart-stage-badge">⚡ ${escapeHtml(js.stage_summary || `智能分层筛选 · 总评估 ${js.total_evaluated} 组 → Top ${js.stage2_count} 精跑定榜`)}</span></div>`
        : "";

      const extraWinnerHtml = `
        <div class="winner-dim-row">${dimPills.join("")}</div>
        ${twoStagePill}
        ${renderFullBuffStatBadges(best.stats || js.baseline_stats)}
      `;
      html += renderWinnerBanner(r.winner_summary, extraWinnerHtml, "");
    }

    // 2. Hero Metadata Strip
    html += `
      <div class="dps-hero">
        <div class="dps-hero-main">
          <span class="dps-hero-label">${isTopGear ? "终极配装最高平均 DPS" : "冠军组合平均 DPS"} (${escapeHtml(js.formula)})</span>
          <span class="dps-hero-number">${formatNumber(r.best_dps, 1)}</span>
          <span class="dps-hero-sub">当前默认基线 ${formatNumber(b.dps, 1)} (±${formatNumber(b.error, 1)}) · 迭代 ${formatNumber(b.iterations, 0)} 次</span>
        </div>
        <div class="dps-hero-stats">
          <div class="stat-kv"><span class="stat-k">战斗模型</span><span class="stat-v">${escapeHtml(fightName)} (${opts.desired_targets || 1}目标)</span></div>
          <div class="stat-kv"><span class="stat-k">总评估 / 定榜</span><span class="stat-v">${js.total_evaluated} 组${js.two_stage ? ` → Top ${js.stage2_count}` : ""}</span></div>
          <div class="stat-kv"><span class="stat-k">基线满Buff绿字</span><span class="stat-v">${js.baseline_stats?.ratings?.crit || 0}/${js.baseline_stats?.ratings?.haste || 0}/${js.baseline_stats?.ratings?.mastery || 0}/${js.baseline_stats?.ratings?.versatility || 0}</span></div>
          <div class="stat-kv"><span class="stat-k">耗时 / 版本</span><span class="stat-v">${b.wall_seconds}s · ${escapeHtml(r.engine_meta?.wow_version || "12.1.7")}</span></div>
        </div>
      </div>
    `;

    // 3. Collapsible 2D Flask × Food Heatmap Matrix (when >= 2 flasks and >= 2 foods)
    const m2d = js.matrix_2d;
    if (m2d && m2d.rows?.length >= 2 && m2d.cols?.length >= 2) {
      const colHeaders = m2d.cols.map((c) => `<th title="${escapeHtml(c.label)}">${escapeHtml(c.short)}</th>`).join("");
      const bodyRows = m2d.rows
        .map((fl) => {
          const rowCells = m2d.cols
            .map((fd) => {
              const cell = m2d.cells?.[fl.value]?.[fd.value];
              if (!cell) return `<td class="hm-cell muted-text">--</td>`;
              const heat = Number(cell.heat || 0);
              const bg = cell.is_best
                ? "rgba(212, 166, 86, 0.24)"
                : `rgba(56, 201, 130, ${(0.04 + heat * 0.2).toFixed(3)})`;
              const gapTxt = cell.is_best
                ? `★ 最优冠军`
                : `${formatNumber(cell.gap_to_best_dps, 0)} (${formatNumber(cell.gap_to_best_pct, 2)}%)`;
              const rt = cell.ratings || {};
              const pc = cell.pcts || {};
              const tip = `${fl.label} + ${fd.label}\nDPS: ${formatNumber(cell.dps, 1)}\n暴击: ${rt.crit} (${Number(pc.crit || 0).toFixed(2)}%)\n急速: ${rt.haste} (${Number(pc.haste || 0).toFixed(2)}%)\n精通: ${rt.mastery} (${Number(pc.mastery || 0).toFixed(2)}%)\n全能: ${rt.versatility} (${Number(pc.versatility || 0).toFixed(2)}%)`;
              const extraSub = [cell.gear_label, cell.enchant_short, cell.gem_short, cell.omnium_name, cell.potion_short].filter(Boolean).join(" · ");
              return `
                <td class="hm-cell ${cell.is_best ? "best-cell" : ""}" style="background:${bg}" title="${escapeHtml(tip)}">
                  <div class="hm-dps">${formatNumber(cell.dps, 0)}</div>
                  <div class="hm-gap ${cell.is_best ? "star" : "delta-neg"}">${gapTxt}</div>
                  <div class="hm-stats-mini">暴${rt.crit} 急${rt.haste}<br/>精${rt.mastery} 全${rt.versatility}</div>
                  ${extraSub ? `<div class="hm-extra-tag">${escapeHtml(extraSub)}</div>` : ""}
                </td>
              `;
            })
            .join("");
          return `<tr><th class="hm-row-head" title="${escapeHtml(fl.label)}">${escapeHtml(fl.short)}</th>${rowCells}</tr>`;
        })
        .join("");

      html += `
        <details class="heatmap-details" open>
          <summary class="section-subhead" style="cursor:pointer;margin-top:8px;">合剂 × 食物二维交叉热力矩阵（每格展示该合剂+食物下的最高 DPS 方案，悬停看完整面板）</summary>
          <div class="heatmap-wrap">
            <table class="heatmap-table">
              <thead><tr><th class="hm-corner">合剂 \\ 食物</th>${colHeaders}</tr></thead>
              <tbody>${bodyRows}</tbody>
            </table>
          </div>
        </details>
      `;
    }

    // 4. Filterable Comprehensive Full-Dimension Ranking Table
    const uniqVals = (getter) => [...new Set(rows.map(getter).filter(Boolean))];
    const gearOpts = isTopGear ? uniqVals((x) => x.gear_label) : [];
    const omOpts = uniqVals((x) => x.omnium_name);
    const flOpts = uniqVals((x) => x.flask_short);
    const fdOpts = uniqVals((x) => x.food_short);

    const buildFilterSelect = (id, label, vals) =>
      vals.length >= 2
        ? `<select id="${id}" class="joint-filter-sel" aria-label="${label}"><option value="">全部${label}</option>${vals.map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join("")}</select>`
        : "";

    html += `
      <div class="section-subhead-row">
        <div class="section-subhead" style="margin:0;">全维度综合排名表（共 ${rows.length} 组${js.two_stage ? ` · 源自 ${js.total_evaluated} 组智能初筛` : ""}）</div>
        <span class="count-pill" id="jointTableCountPill">显示 ${rows.length} / ${rows.length}</span>
      </div>
      <div class="joint-filter-bar">
        <input type="text" id="jointFilterSearch" class="input-sm" style="flex:1;min-width:160px;" placeholder="搜索配装 / 附魔 / 宝石 / 万奥 / 合剂 / 食物 / 药水..." />
        ${buildFilterSelect("jfGear", "配装", gearOpts)}
        ${buildFilterSelect("jfOmnium", "万奥", omOpts)}
        ${buildFilterSelect("jfFlask", "合剂", flOpts)}
        ${buildFilterSelect("jfFood", "食物", fdOpts)}
        <button type="button" class="btn btn-ghost btn-sm" id="btnResetJointFilters">重置筛选</button>
      </div>
      <div class="opt-table-wrap">
        <table class="opt-table">
          <thead>
            <tr>
              <th>排名</th>
              ${isTopGear ? `<th class="left-cell">配装变动</th>` : ""}
              ${js.has_enchant_col ? `<th class="left-cell">附魔</th>` : ""}
              ${js.has_gem_col ? `<th class="left-cell">宝石</th>` : ""}
              <th class="left-cell">万奥宝典</th>
              <th class="left-cell">合剂</th>
              <th class="left-cell">食物</th>
              ${js.has_potion_col ? `<th class="left-cell">战斗药水</th>` : ""}
              <th>暴击</th>
              <th>急速</th>
              <th>精通</th>
              <th>全能</th>
              <th>平均 DPS</th>
              <th>较当前基线差值</th>
            </tr>
          </thead>
          <tbody id="jointRankingTbody"></tbody>
        </table>
      </div>
    `;

    // 5. Abilities Breakdown
    if (r.abilities && r.abilities.length) {
      const maxPct = Math.max(...r.abilities.map((a) => a.portion_pct), 1);
      const abRows = r.abilities
        .map((a) => {
          const w = Math.max(2, (a.portion_pct / maxPct) * 100);
          return `
            <div class="ability-row">
              <span class="ability-name" title="${escapeHtml(a.name)}">${escapeHtml(a.name)}</span>
              <div class="bar-track"><div class="bar-fill" style="width:${w.toFixed(1)}%"></div></div>
              <span class="ability-val">${formatNumber(a.dps, 0)} (${formatNumber(a.portion_pct, 1)}%)</span>
            </div>
          `;
        })
        .join("");
      html += `<div class="section-subhead">基线核心技能伤害占比 (Top ${r.abilities.length})</div><div class="ability-grid">${abRows}</div>`;
    }

    $("resultBody").innerHTML = html;

    const renderFilteredRows = () => {
      const kw = ($("jointFilterSearch")?.value || "").trim().toLowerCase();
      const fg = $("jfGear")?.value || "";
      const fo = $("jfOmnium")?.value || "";
      const ffl = $("jfFlask")?.value || "";
      const ffd = $("jfFood")?.value || "";

      const filtered = rows.filter((row) => {
        if (fg && row.gear_label !== fg) return false;
        if (fo && row.omnium_name !== fo) return false;
        if (ffl && row.flask_short !== ffl) return false;
        if (ffd && row.food_short !== ffd) return false;
        if (kw) {
          const hay = [
            row.gear_label, row.enchant_label, row.gem_label,
            row.omnium_name, row.flask_label, row.food_label, row.potion_label,
          ].filter(Boolean).join(" ").toLowerCase();
          if (!hay.includes(kw)) return false;
        }
        return true;
      });

      const pill = $("jointTableCountPill");
      if (pill) pill.textContent = `显示 ${filtered.length} / ${rows.length}`;
      const tbody = $("jointRankingTbody");
      if (!tbody) return;
      tbody.innerHTML = filtered
        .map((row) => {
          const dSign = row.delta_dps > 0 ? "+" : "";
          const dCls = row.delta_dps > 0.5 ? "delta-pos" : row.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
          const st = row.stats;
          const statCell = (key, color) => {
            if (!st) return `<td class="muted-text">--</td>`;
            return `<td style="color:${color}"><div class="stat-cell-stack"><span>${st.ratings[key]}</span><span class="stat-cell-pct">${Number(st.pcts[key] || 0).toFixed(2)}%</span></div></td>`;
          };
          const gearBadge = row.gear_is_baseline
            ? `<span class="muted-text">保持当前装备</span>`
            : `<strong>${escapeHtml(row.gear_label)}</strong>`;
          return `
            <tr class="${row.rank === 1 ? "top1-row" : ""} ${row.is_baseline ? "baseline-row" : ""}">
              <td>${row.rank === 1 ? "🏆 #1" : `#${row.rank}`}</td>
              ${isTopGear ? `<td class="left-cell">${gearBadge}</td>` : ""}
              ${js.has_enchant_col ? `<td class="left-cell" title="${escapeHtml(row.enchant_label)}">${escapeHtml(row.enchant_short)}</td>` : ""}
              ${js.has_gem_col ? `<td class="left-cell" title="${escapeHtml(row.gem_label)}">${escapeHtml(row.gem_short)}</td>` : ""}
              <td class="left-cell" title="${escapeHtml(row.omnium_summary || "")}">${escapeHtml(row.omnium_name)}</td>
              <td class="left-cell" title="${escapeHtml(row.flask_label)}">${escapeHtml(row.flask_short)}</td>
              <td class="left-cell" title="${escapeHtml(row.food_label)}">${escapeHtml(row.food_short)}</td>
              ${js.has_potion_col ? `<td class="left-cell" title="${escapeHtml(row.potion_label || "")}">${escapeHtml(row.potion_short || "--")}</td>` : ""}
              ${statCell("crit", "#f59e0b")}
              ${statCell("haste", "#38bdf8")}
              ${statCell("mastery", "#a855f7")}
              ${statCell("versatility", "#34d399")}
              <td><strong>${formatNumber(row.mean, 1)}</strong> <span class="muted-text">±${formatNumber(row.mean_error, 0)}</span></td>
              <td class="${dCls}">${row.is_baseline ? "基线 (0)" : `${dSign}${formatNumber(row.delta_dps, 1)} (${dSign}${formatNumber(row.delta_pct, 2)}%)`}</td>
            </tr>
          `;
        })
        .join("");
    };

    renderFilteredRows();
    $("jointFilterSearch")?.addEventListener("input", renderFilteredRows);
    for (const id of ["jfGear", "jfOmnium", "jfFlask", "jfFood"]) {
      $(id)?.addEventListener("change", renderFilteredRows);
    }
    $("btnResetJointFilters")?.addEventListener("click", () => {
      if ($("jointFilterSearch")) $("jointFilterSearch").value = "";
      for (const id of ["jfGear", "jfOmnium", "jfFlask", "jfFood"]) {
        if ($(id)) $(id).value = "";
      }
      renderFilteredRows();
    });
  }

  // ---- Consumable Matrix (Flask × Food Heatmap + Secondary Stats) Renderer ----
  function renderConsumableMatrixResult(job) {
    const r = job.result;
    const b = r.baseline;
    const cm = r.consumable_matrix;
    const best = cm.best;
    const rows = cm.rows || [];
    const opts = job.options || {};
    const fightName = FIGHT_LABELS[opts.fight_style] || opts.fight_style || "Patchwerk";

    let html = "";

    // 1. Champion Conclusion Card with 4 Secondary Stats + Primary Stat Badges
    if (best) {
      const br = best.stats?.ratings || {};
      const bp = best.stats?.pcts || {};
      const mp = best.stats?.main_primary || { zh: "主属性", value: 0 };
      const statBadgesHtml = `
        <div class="winner-stats-strip">
          <div class="winner-stat-badge" style="--stat-color:#e9be71">
            <span class="ws-label">${escapeHtml(mp.zh)} (满Buff)</span>
            <span class="ws-val">${formatNumber(mp.value, 0)}</span>
            <span class="ws-pct">主属性</span>
          </div>
          <div class="winner-stat-badge" style="--stat-color:#f59e0b">
            <span class="ws-label">暴击 (Crit)</span>
            <span class="ws-val">${formatNumber(br.crit, 0)}</span>
            <span class="ws-pct">${Number(bp.crit || 0).toFixed(2)}%</span>
          </div>
          <div class="winner-stat-badge" style="--stat-color:#38bdf8">
            <span class="ws-label">急速 (Haste)</span>
            <span class="ws-val">${formatNumber(br.haste, 0)}</span>
            <span class="ws-pct">${Number(bp.haste || 0).toFixed(2)}%</span>
          </div>
          <div class="winner-stat-badge" style="--stat-color:#a855f7">
            <span class="ws-label">精通 (Mastery)</span>
            <span class="ws-val">${formatNumber(br.mastery, 0)}</span>
            <span class="ws-pct">${Number(bp.mastery || 0).toFixed(2)}%</span>
          </div>
          <div class="winner-stat-badge" style="--stat-color:#34d399">
            <span class="ws-label">全能 (Vers)</span>
            <span class="ws-val">${formatNumber(br.versatility, 0)}</span>
            <span class="ws-pct">${Number(bp.versatility || 0).toFixed(2)}%</span>
          </div>
        </div>
      `;

      const titleParts = [];
      if (best.flask) titleParts.push(`合剂：${best.flask_label}`);
      if (best.food) titleParts.push(`食物：${best.food_label}`);
      if (best.potion) titleParts.push(`药水：${best.potion_label}`);
      if (best.omnium_name) titleParts.push(`万奥：${best.omnium_name}`);

      const winnerObj = {
        category: "consumable_matrix",
        title: titleParts.join("  +  ") || best.name,
        subtitle: `本次共对比 ${cm.formula}（${fightName} · ${opts.desired_targets || 1}目标 · ${b.wall_seconds}s）`,
        dps: best.mean,
        delta_dps: best.delta_dps,
        delta_pct: best.delta_pct,
        is_baseline: false,
      };
      const ctaHtml = `
        <span class="muted-text" style="font-size:12px;">已验证该组合在 12.1.7 DBC 下的真实四次属性与满 Buff 面板百分比</span>
        <button type="button" class="btn btn-primary btn-sm" id="btnCmWinnerToOpt">🎯 按此最优合剂+食物进入最优属性分配</button>
      `;
      html += renderWinnerBanner(winnerObj, statBadgesHtml, ctaHtml);
    }

    // Hero metadata strip
    html += `
      <div class="dps-hero">
        <div class="dps-hero-main">
          <span class="dps-hero-label">冠军组合平均 DPS (${escapeHtml(cm.formula)})</span>
          <span class="dps-hero-number">${formatNumber(r.best_dps, 1)}</span>
          <span class="dps-hero-sub">当前默认基线 ${formatNumber(b.dps, 1)} (±${formatNumber(b.error, 1)}) · 迭代 ${formatNumber(b.iterations, 0)} 次</span>
        </div>
        <div class="dps-hero-stats">
          <div class="stat-kv"><span class="stat-k">战斗模型</span><span class="stat-v">${escapeHtml(fightName)} (${opts.desired_targets || 1}目标)</span></div>
          <div class="stat-kv"><span class="stat-k">组合总数</span><span class="stat-v">${cm.total_combinations} 组</span></div>
          <div class="stat-kv"><span class="stat-k">基线次属性</span><span class="stat-v">${cm.baseline_stats?.ratings?.crit || 0}/${cm.baseline_stats?.ratings?.haste || 0}/${cm.baseline_stats?.ratings?.mastery || 0}/${cm.baseline_stats?.ratings?.versatility || 0}</span></div>
          <div class="stat-kv"><span class="stat-k">耗时 / 版本</span><span class="stat-v">${b.wall_seconds}s · ${escapeHtml(r.engine_meta?.wow_version || "12.1.7")}</span></div>
        </div>
      </div>
    `;

    // 2. 2D Flask × Food Heatmap Matrix (when >= 2 flasks and >= 2 foods)
    const m2d = cm.matrix_2d;
    if (m2d && m2d.rows?.length >= 2 && m2d.cols?.length >= 2) {
      const colHeaders = m2d.cols
        .map((c) => `<th title="${escapeHtml(c.label)}">${escapeHtml(c.short)}</th>`)
        .join("");

      const bodyRows = m2d.rows
        .map((fl) => {
          const rowCells = m2d.cols
            .map((fd) => {
              const cell = m2d.cells?.[fl.value]?.[fd.value];
              if (!cell) return `<td class="hm-cell muted-text">--</td>`;
              const heat = Number(cell.heat || 0);
              const bg = cell.is_best
                ? "rgba(212, 166, 86, 0.24)"
                : `rgba(56, 201, 130, ${(0.04 + heat * 0.2).toFixed(3)})`;
              const gapTxt = cell.is_best
                ? `★ 最优冠军`
                : `${formatNumber(cell.gap_to_best_dps, 0)} (${formatNumber(cell.gap_to_best_pct, 2)}%)`;
              const rt = cell.ratings || {};
              const pc = cell.pcts || {};
              const tip = `${fl.label} + ${fd.label}\nDPS: ${formatNumber(cell.dps, 1)}\n暴击: ${rt.crit} (${Number(pc.crit || 0).toFixed(2)}%)\n急速: ${rt.haste} (${Number(pc.haste || 0).toFixed(2)}%)\n精通: ${rt.mastery} (${Number(pc.mastery || 0).toFixed(2)}%)\n全能: ${rt.versatility} (${Number(pc.versatility || 0).toFixed(2)}%)`;
              const extraSub = [cell.potion_short, cell.omnium_name].filter(Boolean).join(" · ");
              return `
                <td class="hm-cell ${cell.is_best ? "best-cell" : ""}" style="background:${bg}" title="${escapeHtml(tip)}">
                  <div class="hm-dps">${formatNumber(cell.dps, 0)}</div>
                  <div class="hm-gap ${cell.is_best ? "star" : "delta-neg"}">${gapTxt}</div>
                  <div class="hm-stats-mini">暴${rt.crit} 急${rt.haste}<br/>精${rt.mastery} 全${rt.versatility}</div>
                  ${extraSub ? `<div class="hm-extra-tag">${escapeHtml(extraSub)}</div>` : ""}
                </td>
              `;
            })
            .join("");
          return `
            <tr>
              <th class="hm-row-head" title="${escapeHtml(fl.label)}">${escapeHtml(fl.short)}</th>
              ${rowCells}
            </tr>
          `;
        })
        .join("");

      html += `
        <div class="section-subhead">合剂 × 食物二维交叉热力矩阵（行 = 合剂 · 列 = 食物 · 金框 ★ 为冠军组合，悬停看完整百分比）</div>
        <div class="heatmap-wrap">
          <table class="heatmap-table">
            <thead>
              <tr>
                <th class="hm-corner">合剂 \\ 食物</th>
                ${colHeaders}
              </tr>
            </thead>
            <tbody>${bodyRows}</tbody>
          </table>
        </div>
      `;
    }

    // 3. Complete Ranked Detail Table with 4 Secondary Stats + % + Action Button
    const hasPotionCol = rows.some((row) => row.potion);
    const hasOmniumCol = rows.some((row) => row.omnium_name);

    const trs = rows
      .map((row, idx) => {
        const dSign = row.delta_dps > 0 ? "+" : "";
        const dCls = row.delta_dps > 0.5 ? "delta-pos" : row.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
        const rt = row.stats?.ratings || {};
        const pc = row.stats?.pcts || {};
        return `
          <tr class="${row.rank === 1 ? "top1-row" : ""}">
            <td>${row.rank === 1 ? "🏆 #1" : `#${row.rank}`}</td>
            <td class="left-cell" title="${escapeHtml(row.flask_label)}">${escapeHtml(row.flask_short)}</td>
            <td class="left-cell" title="${escapeHtml(row.food_label)}">${escapeHtml(row.food_short)}</td>
            ${hasPotionCol ? `<td class="left-cell">${escapeHtml(row.potion_short || "--")}</td>` : ""}
            ${hasOmniumCol ? `<td class="left-cell" title="${escapeHtml(row.omnium_summary || "")}">${escapeHtml(row.omnium_name || "--")}</td>` : ""}
            <td style="color:#f59e0b"><div class="stat-cell-stack"><span>${rt.crit}</span><span class="stat-cell-pct">${Number(pc.crit || 0).toFixed(2)}%</span></div></td>
            <td style="color:#38bdf8"><div class="stat-cell-stack"><span>${rt.haste}</span><span class="stat-cell-pct">${Number(pc.haste || 0).toFixed(2)}%</span></div></td>
            <td style="color:#a855f7"><div class="stat-cell-stack"><span>${rt.mastery}</span><span class="stat-cell-pct">${Number(pc.mastery || 0).toFixed(2)}%</span></div></td>
            <td style="color:#34d399"><div class="stat-cell-stack"><span>${rt.versatility}</span><span class="stat-cell-pct">${Number(pc.versatility || 0).toFixed(2)}%</span></div></td>
            <td><strong>${formatNumber(row.mean, 1)}</strong></td>
            <td class="${dCls}">${dSign}${formatNumber(row.delta_dps, 1)} (${dSign}${formatNumber(row.delta_pct, 2)}%)</td>
            <td><button type="button" class="btn btn-subtle btn-sm cm-row-to-opt" data-cm-idx="${idx}">优化绿字</button></td>
          </tr>
        `;
      })
      .join("");

    html += `
      <div class="section-subhead">完整组合排行与四项次属性明细（共 ${rows.length} 组 · 按 DPS 从高到低排序）</div>
      <div class="opt-table-wrap">
        <table class="opt-table">
          <thead>
            <tr>
              <th>排名</th>
              <th class="left-cell">合剂</th>
              <th class="left-cell">食物</th>
              ${hasPotionCol ? `<th class="left-cell">爆发药水</th>` : ""}
              ${hasOmniumCol ? `<th class="left-cell">万奥符文</th>` : ""}
              <th>暴击</th>
              <th>急速</th>
              <th>精通</th>
              <th>全能</th>
              <th>平均 DPS</th>
              <th>较基线差值</th>
              <th>联动优化</th>
            </tr>
          </thead>
          <tbody>${trs}</tbody>
        </table>
      </div>
    `;

    $("resultBody").innerHTML = html;

    const winBtn = $("btnCmWinnerToOpt");
    if (winBtn && best) {
      winBtn.addEventListener("click", () => applyConsumableComboToStatOptimizer(best));
    }
    $("resultBody").querySelectorAll(".cm-row-to-opt").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-cm-idx"));
        if (rows[idx]) applyConsumableComboToStatOptimizer(rows[idx]);
      });
    });
  }

  function renderCompletedResult(job) {
    const r = job.result;
    if (r.stat_optimizer) {
      renderStatOptimizerResult(job);
      return;
    }
    if (r.joint_sim) {
      renderJointSimResult(job);
      return;
    }
    if (r.consumable_matrix) {
      renderConsumableMatrixResult(job);
      return;
    }

    const b = r.baseline;
    const opts = job.options || {};
    const fightName = FIGHT_LABELS[opts.fight_style] || opts.fight_style || "Patchwerk";

    let html = "";

    // Prominent Champion Conclusion Banner for ANY comparison run (Top Gear / Compare / Omnium)
    if (r.winner_summary) {
      let omBadgesHtml = "";
      const omNodes = r.winner_summary.omnium_info?.nodes || [];
      if (omNodes.length) {
        const keyNodes = omNodes.filter((n) => ["core", "stat", "empowerment", "capstone", "apex"].includes(n.slot_id));
        omBadgesHtml = `<div class="diff-pills" style="margin-top:0;">${keyNodes
          .map((n) => {
            const hl = n.slot_id === "stat" ? ' style="border-color:rgba(233,190,113,0.65);color:var(--gold-bright);background:rgba(212,166,86,0.16)"' : "";
            return `<span class="diff-pill"${hl}>R${n.row} ${escapeHtml(n.name_zh)} (#${n.entry_id} · ${escapeHtml(n.short_zh)})</span>`;
          })
          .join("")}</div>`;
      }
      html += renderWinnerBanner(r.winner_summary, omBadgesHtml, "");
    }

    html += `
      <div class="dps-hero">
        <div class="dps-hero-main">
          <span class="dps-hero-label">${r.rankings && r.rankings.length ? "最优方案 DPS" : "基线平均 DPS"}</span>
          <span class="dps-hero-number">${formatNumber(r.best_dps, 1)}</span>
          <span class="dps-hero-sub">基线 ${formatNumber(b.dps, 1)} (±${formatNumber(b.error, 1)}) · 区间 ${formatNumber(b.min, 0)} ~ ${formatNumber(b.max, 0)}</span>
        </div>
        <div class="dps-hero-stats">
          <div class="stat-kv"><span class="stat-k">战斗模型</span><span class="stat-v">${escapeHtml(fightName)} (${opts.desired_targets || 1}目标)</span></div>
          <div class="stat-kv"><span class="stat-k">平均时长</span><span class="stat-v">${formatNumber(b.fight_length, 1)}s</span></div>
          <div class="stat-kv"><span class="stat-k">模拟迭代</span><span class="stat-v">${formatNumber(b.iterations, 0)} 次</span></div>
          <div class="stat-kv"><span class="stat-k">耗时 / 版本</span><span class="stat-v">${b.wall_seconds}s · ${escapeHtml(r.engine_meta?.wow_version || "12.1.7")}</span></div>
        </div>
      </div>
    `;

    // Active consumables & Omnium strip if customized
    const activeTags = [];
    if (opts.flask && opts.flask !== "auto") activeTags.push(`合剂: ${opts.flask}`);
    if (opts.potion && opts.potion !== "auto") activeTags.push(`药水: ${opts.potion}`);
    if (opts.food && opts.food !== "auto") activeTags.push(`食物: ${opts.food}`);
    if (opts.augmentation && opts.augmentation !== "auto") activeTags.push(`符文: ${opts.augmentation}`);
    if (opts.temporary_enchant && opts.temporary_enchant !== "auto") activeTags.push(`武器油: ${opts.temporary_enchant}`);
    if (opts.omnium_talents) {
      const omNodes = describeOmniumStringLocal(opts.omnium_talents);
      if (omNodes.length) {
        const keySummary = omNodes
          .filter((n) => ["core", "stat", "capstone"].includes(n.slot_id))
          .map((n) => n.name_zh)
          .join(" + ");
        activeTags.push(`基线万奥: ${keySummary || opts.omnium_talents}`);
      } else {
        activeTags.push(`基线万奥: ${opts.omnium_talents}`);
      }
    }
    if (activeTags.length) {
      html += `<div class="compat-bar" style="margin-bottom:14px;"><div class="diff-pills" style="margin-top:0;">${activeTags
        .map((t) => `<span class="diff-pill">${escapeHtml(t)}</span>`)
        .join("")}</div></div>`;
    }

    if (job.blocked_lines && job.blocked_lines.length) {
      html += `<div class="compat-bar" style="margin-bottom:14px;"><span class="compat-note-warn">安全防护已自动过滤 ${job.blocked_lines.length} 条非安全/文件路径指令。</span></div>`;
    }

    // Rankings (Top Gear / Compare / Omnium)
    if (r.rankings && r.rankings.length) {
      const maxMean = Math.max(...r.rankings.map((x) => x.mean), 1);
      const minMean = Math.min(...r.rankings.map((x) => x.mean), 0);
      const span = Math.max(maxMean - minMean, maxMean * 0.05, 1);

      const rows = r.rankings
        .map((row) => {
          const widthPct = Math.max(12, Math.min(100, ((row.mean - (minMean - span * 0.35)) / (maxMean - (minMean - span * 0.35))) * 100));
          const deltaCls = row.delta_dps > 0.5 ? "delta-pos" : row.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
          const sign = row.delta_dps > 0 ? "+" : "";
          const deltaText = row.is_baseline
            ? "当前基线"
            : `${sign}${formatNumber(row.delta_dps, 1)} (${sign}${formatNumber(row.delta_pct, 2)}%)`;

          let metaPills = "";
          if (row.meta?.omnium_info?.nodes?.length) {
            const kn = row.meta.omnium_info.nodes.filter((n) => ["core", "stat", "empowerment", "capstone", "apex"].includes(n.slot_id));
            metaPills = `<div class="diff-pills">${kn
              .map((n) => {
                const hl = n.slot_id === "stat" ? ' style="border-color:rgba(212,166,86,0.55);color:var(--gold-bright)"' : "";
                return `<span class="diff-pill"${hl}>${escapeHtml(n.name_zh)} (#${n.entry_id} · ${escapeHtml(n.short_zh)})</span>`;
              })
              .join("")}</div>`;
          } else if (row.meta?.diff_items?.length) {
            metaPills = `<div class="diff-pills">${row.meta.diff_items
              .map((d) => `<span class="diff-pill">${escapeHtml(d.name)}${d.ilvl ? ` (${d.ilvl})` : ""}</span>`)
              .join("")}</div>`;
          } else if (row.meta?.readable_tags?.length) {
            metaPills = `<div class="diff-pills">${row.meta.readable_tags
              .map((t) => `<span class="diff-pill">${escapeHtml(t)}</span>`)
              .join("")}</div>`;
          } else if (row.meta?.snippet_lines?.length) {
            metaPills = `<div class="diff-pills">${row.meta.snippet_lines
              .slice(0, 3)
              .map((l) => `<span class="diff-pill mono">${escapeHtml(l.length > 52 ? l.slice(0, 52) + "…" : l)}</span>`)
              .join("")}</div>`;
          }

          return `
            <div class="rank-row ${row.rank === 1 ? "top1" : ""} ${row.is_baseline ? "baseline" : ""}">
              <div class="rank-top">
                <div class="rank-left">
                  <span class="rank-num">${row.rank === 1 ? "🏆 #1" : `#${row.rank}`}</span>
                  <span class="rank-title">${escapeHtml(row.name)}</span>
                </div>
                <div class="rank-right">
                  <span class="${deltaCls}">${deltaText}</span>
                  <span class="rank-dps">${formatNumber(row.mean, 1)}</span>
                </div>
              </div>
              <div class="bar-track">
                <div class="bar-fill ${row.rank === 1 ? "gold" : row.delta_dps > 0 ? "gain" : ""}" style="width:${widthPct.toFixed(1)}%"></div>
              </div>
              ${metaPills}
            </div>
          `;
        })
        .join("");

      // Structured ranking detail table (with readable Omnium node effects & gap to #1)
      const detailTrs = r.rankings
        .map((row) => {
          const sign = row.delta_dps > 0 ? "+" : "";
          const dCls = row.delta_dps > 0.5 ? "delta-pos" : row.delta_dps < -0.5 ? "delta-neg" : "delta-zero";
          let effectDesc = "--";
          if (row.meta?.omnium_info?.summary_zh) {
            effectDesc = row.meta.omnium_info.summary_zh;
          } else if (row.meta?.diff_items?.length) {
            effectDesc = row.meta.diff_items.map((d) => `${d.name}${d.ilvl ? `(${d.ilvl})` : ""}`).join(" + ");
          } else if (row.meta?.readable_tags?.length) {
            effectDesc = row.meta.readable_tags.join(" · ");
          } else if (row.is_baseline) {
            effectDesc = "当前角色已装备与生效配置";
          } else if (row.meta?.snippet_lines?.length) {
            effectDesc = row.meta.snippet_lines.join("; ");
          }

          const gapCell =
            row.rank === 1
              ? `<span style="color:var(--gold-bright);font-weight:700;">🏆 最优</span>`
              : `<span class="delta-neg">${formatNumber(row.gap_to_best_dps ?? row.mean - r.best_dps, 1)} (${formatNumber(row.gap_to_best_pct ?? ((row.mean - r.best_dps) / Math.max(1, r.best_dps)) * 100, 2)}%)</span>`;

          return `
            <tr class="${row.rank === 1 ? "top1-row" : ""} ${row.is_baseline ? "baseline-row" : ""}">
              <td>${row.rank === 1 ? "🏆 #1" : `#${row.rank}`}</td>
              <td class="left-cell"><strong>${escapeHtml(row.name)}</strong></td>
              <td class="left-cell" style="color:var(--text-dim);font-size:12px;">${escapeHtml(effectDesc)}</td>
              <td><strong>${formatNumber(row.mean, 1)}</strong> <span class="muted-text">±${formatNumber(row.mean_error, 0)}</span></td>
              <td class="${dCls}">${row.is_baseline ? "基线 (0)" : `${sign}${formatNumber(row.delta_dps, 1)} (${sign}${formatNumber(row.delta_pct, 2)}%)`}</td>
              <td>${gapCell}</td>
            </tr>
          `;
        })
        .join("");

      html += `
        <div class="section-subhead">方案 DPS 对比排行（共 ${r.rankings.length} 组）</div>
        <div class="rank-list" style="margin-bottom:14px;">${rows}</div>
        <div class="opt-table-wrap">
          <table class="opt-table">
            <thead>
              <tr>
                <th>排名</th>
                <th class="left-cell">方案名称</th>
                <th class="left-cell">生效配置 / 万奥节点效果</th>
                <th>平均 DPS</th>
                <th>较当前基线</th>
                <th>与第一名差距</th>
              </tr>
            </thead>
            <tbody>${detailTrs}</tbody>
          </table>
        </div>
      `;
    }

    // Stat Weights
    if (r.stat_weights && r.stat_weights.length) {
      const maxW = Math.max(...r.stat_weights.map((x) => Math.abs(x.dps_per_point)), 1);
      const swRows = r.stat_weights
        .map((sw, idx) => {
          const pct = Math.max(4, Math.min(100, (Math.abs(sw.dps_per_point) / maxW) * 100));
          return `
            <div class="rank-row ${idx === 0 ? "top1" : ""}">
              <div class="rank-top">
                <div class="rank-left">
                  <span class="rank-num">${escapeHtml(sw.key)}</span>
                  <span class="rank-title">${escapeHtml(sw.label)}</span>
                </div>
                <div class="rank-right">
                  <span class="delta-zero">归一化 ${formatNumber(sw.normalized, 2)}</span>
                  <span class="rank-dps">${formatNumber(sw.dps_per_point, 2)} DPS/点</span>
                </div>
              </div>
              <div class="bar-track">
                <div class="bar-fill ${idx === 0 ? "gold" : ""}" style="width:${pct.toFixed(1)}%"></div>
              </div>
            </div>
          `;
        })
        .join("");

      html += `<div class="section-subhead">属性收益权重 (Scale Factors)</div><div class="rank-list">${swRows}</div>`;

      if (r.pawn_string) {
        html += `
          <div class="pawn-box">
            <div class="pawn-head">
              <span class="stat-k">Pawn 插件导入字符串</span>
              <button class="btn btn-secondary btn-sm" id="btnCopyPawn" type="button">复制 Pawn 字符串</button>
            </div>
            <code class="pawn-code" id="pawnCodeText">${escapeHtml(r.pawn_string)}</code>
          </div>
        `;
      }
    }

    // Top Abilities Breakdown
    if (r.abilities && r.abilities.length) {
      const maxPct = Math.max(...r.abilities.map((a) => a.portion_pct), 1);
      const abRows = r.abilities
        .map((a) => {
          const w = Math.max(2, (a.portion_pct / maxPct) * 100);
          return `
            <div class="ability-row">
              <span class="ability-name" title="${escapeHtml(a.name)}">${escapeHtml(a.name)}</span>
              <div class="bar-track"><div class="bar-fill" style="width:${w.toFixed(1)}%"></div></div>
              <span class="ability-val">${formatNumber(a.dps, 0)} (${formatNumber(a.portion_pct, 1)}%)</span>
            </div>
          `;
        })
        .join("");
      html += `<div class="section-subhead">基线核心技能伤害占比 (Top ${r.abilities.length})</div><div class="ability-grid">${abRows}</div>`;
    }

    $("resultBody").innerHTML = html;

    const copyBtn = $("btnCopyPawn");
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(r.pawn_string);
          toast("已复制 Pawn 字符串", "ok");
        } catch (_) {
          toast("复制失败，请手动选中复制", "err");
        }
      });
    }
  }

  // ---- History ----
  async function loadHistory() {
    try {
      const data = await api("/api/runs?limit=40");
      const list = $("historyList");
      const runs = data.runs || [];
      if (!runs.length) {
        list.innerHTML = `<div class="empty-hint">暂无模拟记录。</div>`;
        return;
      }

      list.innerHTML = runs
        .map((run) => {
          const c = run.character || {};
          const bestDps = run.result?.best_dps;
          const dpsStr =
            run.status === "completed" && bestDps
              ? `${formatNumber(bestDps, 0)} DPS`
              : run.status === "running"
              ? `运行中 ${run.progress || 0}%`
              : run.status === "queued"
              ? "排队中"
              : run.status === "cancelled"
              ? "已取消"
              : "失败";
          const modeTxt = MODE_LABELS[run.mode] || run.mode;
          const fightTxt = FIGHT_LABELS[run.options?.fight_style] || run.options?.fight_style || "";

          return `
            <div class="history-item ${run.run_id === state.activeRunId ? "active" : ""}" data-run-id="${escapeHtml(run.run_id)}">
              <div class="history-top">
                <span class="history-char" style="color:${escapeHtml(c.class_color || "#e8edf5")}">${escapeHtml(c.name || "未命名")} · ${escapeHtml(modeTxt)}</span>
                <span class="history-dps">${dpsStr}</span>
              </div>
              <div class="history-meta">
                <span>${escapeHtml(fightTxt)} · ${formatTime(run.created_at)}</span>
                <span class="history-actions">
                  ${run.has_html_report ? `<a class="icon-link" href="/api/runs/${encodeURIComponent(run.run_id)}/report" target="_blank" rel="noopener" onclick="event.stopPropagation()">HTML</a>` : ""}
                  <button type="button" class="icon-link del-run-btn" data-del-id="${escapeHtml(run.run_id)}">删</button>
                </span>
              </div>
            </div>
          `;
        })
        .join("");

      list.querySelectorAll(".history-item").forEach((el) => {
        el.addEventListener("click", () => {
          openRunView(el.getAttribute("data-run-id"), false);
        });
      });

      list.querySelectorAll(".del-run-btn").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          const rid = btn.getAttribute("data-del-id");
          try {
            await api(`/api/runs/${encodeURIComponent(rid)}`, { method: "DELETE" });
            if (state.activeRunId === rid) {
              closeStream();
              state.activeRunId = null;
              $("resultPanel").classList.add("hidden");
            }
            loadHistory();
            toast("已删除记录", "ok");
          } catch (err) {
            toast(err.message, "err");
          }
        });
      });
    } catch (_) {}
  }

  function highlightActiveHistory() {
    document.querySelectorAll(".history-item").forEach((el) => {
      el.classList.toggle("active", el.getAttribute("data-run-id") === state.activeRunId);
    });
  }

  // ---- Engine Update Modal ----
  async function openEngineModal() {
    $("engineModal").classList.remove("hidden");
    $("engineModalBody").innerHTML = `<p>正在连接 SimulationCraft 官方 Nightly 镜像检查 12.1.7 最新版本...</p>`;
    $("engineModalFoot").innerHTML = "";

    try {
      const [statusData, check] = await Promise.all([
        api("/api/engine/status?refresh=true"),
        api("/api/engine/check-update", { method: "POST" }),
      ]);
      const eng = statusData.engine;
      const ips = (eng.local_ips || []).map((ip) => `http://${ip}:${eng.port}`).join(" / ") || `http://127.0.0.1:${eng.port}`;

      $("engineModalBody").innerHTML = `
        <div class="modal-kv">
          <span>本地 SimC 版本</span><span class="mono">${escapeHtml(eng.simc_version)} (${escapeHtml(eng.git_revision || "unknown")})</span>
          <span>支持 WoW 版本</span><span class="mono">${escapeHtml(eng.wow_version)} (Hotfix ${escapeHtml(eng.hotfix_date || "-")})</span>
          <span>二进制架构</span><span class="mono">${escapeHtml(eng.binary_arch)}</span>
          <span>本机局域网地址</span><span class="mono">${escapeHtml(ips)}</span>
          <span>上游最新 Nightly</span><span class="mono">${escapeHtml(check.latest_filename || "未解析到")} (${escapeHtml(check.latest_date || "-")})</span>
          ${check.latest_commit_message ? `<span>最新提交说明</span><span>${escapeHtml(check.latest_commit_message)}</span>` : ""}
        </div>
        <p style="margin:4px 0 0;color:${!eng.available ? "var(--warn)" : (check.update_available ? "var(--gold-bright)" : "var(--gain)")}">
          ${
            !eng.available
              ? "当前尚未检测到本地 SimC 引擎，可点击下方按钮自动下载最新 Nightly，或参考 WINDOWS_DEPLOY.md 手动放置 simc.exe。"
              : (check.update_available
                  ? "发现更新的 SimulationCraft Nightly 构建，可点击下方按钮自动下载并原地升级。"
                  : "当前已安装最新官方 Nightly 构建，完全支持 WoW 12.1.7。")
          }
        </p>
      `;

      $("engineModalFoot").innerHTML = `
        <button class="btn btn-subtle" id="btnModalCancel" type="button">关闭</button>
        <button class="btn ${(!eng.available || check.update_available) ? "btn-primary" : "btn-secondary"}" id="btnDoUpgrade" type="button">
          ${!eng.available ? "立即下载并安装最新 Nightly" : (check.update_available ? "立即升级到最新 Nightly" : "重新安装最新 Nightly")}
        </button>
      `;
      $("btnModalCancel").addEventListener("click", () => $("engineModal").classList.add("hidden"));
      $("btnDoUpgrade").addEventListener("click", async () => {
        $("btnDoUpgrade").disabled = true;
        $("btnDoUpgrade").textContent = `正在下载并安装 (${check.latest_size || "约 120-220MB"})...`;
        try {
          const up = await api("/api/engine/upgrade", { method: "POST" });
          toast(`升级成功：WoW ${up.engine.wow_version}`, "ok");
          await loadEngineStatus(true);
          $("engineModal").classList.add("hidden");
        } catch (err) {
          toast(`升级失败：${err.message}`, "err");
          $("btnDoUpgrade").disabled = false;
          $("btnDoUpgrade").textContent = "重试升级";
        }
      });
    } catch (err) {
      $("engineModalBody").innerHTML = `<div class="error-box">${escapeHtml(err.message)}</div>`;
    }
  }

  // ---- Event Bindings ----
  function initEvents() {
    // Mode tabs
    document.querySelectorAll(".mode-tab").forEach((tab) => {
      tab.addEventListener("click", () => switchMode(tab.getAttribute("data-mode")));
    });

    // Accuracy control
    document.querySelectorAll("#accuracyControl .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.accuracy = btn.getAttribute("data-acc");
        document.querySelectorAll("#accuracyControl .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        refreshComboPreview();
      });
    });

    // Stat Optimizer budget control
    document.querySelectorAll("#statOptBudgetControl .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.statOptBudget = btn.getAttribute("data-budget");
        document.querySelectorAll("#statOptBudgetControl .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      });
    });

    // Stat Optimizer Inspect, Constraints Reset & Reforge quick pills
    $("btnInspectStats").addEventListener("click", inspectSecondaryStats);
    $("btnStatConstraintsReset").addEventListener("click", () => {
      state.statConstraints = {
        crit: { mode: "free", value: null },
        haste: { mode: "free", value: null },
        mastery: { mode: "free", value: null },
        versatility: { mode: "free", value: null },
      };
      renderStatConstraintsPanel();
      toast("已将全部四项副属性重置为自由分配", "ok");
    });
    document.querySelectorAll(".reforge-quick-pills .preset-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        const [a, b] = btn.getAttribute("data-rf").split(",");
        $("selReforgeA").value = a;
        $("selReforgeB").value = b;
        $("chkEnableReforge").checked = true;
      });
    });

    // Fight length preset pills
    document.querySelectorAll(".pill-presets .preset-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        $("optMaxTime").value = pill.getAttribute("data-time");
        document.querySelectorAll(".pill-presets .preset-pill").forEach((p) => p.classList.toggle("active", p === pill));
      });
    });

    // Target stepper
    document.querySelectorAll(".step-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const inp = $("optTargets");
        const next = Math.max(1, Math.min(10, (Number(inp.value) || 1) + Number(btn.getAttribute("data-step"))));
        inp.value = String(next);
      });
    });

    // Threads slider
    $("optThreads").addEventListener("input", (e) => {
      e.target.dataset.userTouched = "1";
      $("threadsVal").textContent = `${e.target.value} 线程`;
    });

    // Consumables master toggle & hints
    $("optConsumables").addEventListener("change", () => {
      syncConsumablesMasterToggle();
      if (state.mode === "stat_optimize" && state.parsed?.valid) inspectSecondaryStats();
    });
    $("optFlask").addEventListener("change", () => {
      updateConsumableHint("optFlask", "flask", "hintFlask");
      if (state.mode === "stat_optimize" && state.parsed?.valid) inspectSecondaryStats();
    });
    $("optPotion").addEventListener("change", () => {
      updateConsumableHint("optPotion", "potion", "hintPotion");
    });
    for (const id of ["optFood", "optAugmentation", "optTempEnchant"]) {
      $(id).addEventListener("change", () => {
        if (state.mode === "stat_optimize" && state.parsed?.valid) inspectSecondaryStats();
      });
    }

    // Omnium Tome panel controls
    $("btnToggleOmnium").addEventListener("click", () => {
      state.omniumExpanded = !state.omniumExpanded;
      $("omniumEditorWrap").classList.toggle("hidden", !state.omniumExpanded);
      $("btnToggleOmnium").textContent = state.omniumExpanded ? "收起配置面板" : "展开配置面板";
    });
    $("btnOmniumReset").addEventListener("click", () => {
      state.omniumSlotSelected = parseOmniumStringToSlotMap(state.omniumProfileDefault);
      state.omniumModified = false;
      renderOmniumPanel();
      renderAllJointDimsWidgets();
      toast("已重置万奥宝典为档案默认配置", "ok");
    });
    $("btnOmniumClear").addEventListener("click", () => {
      state.omniumSlotSelected = {};
      state.omniumModified = buildCanonicalOmniumString() !== state.omniumProfileDefault;
      renderOmniumPanel();
      renderAllJointDimsWidgets();
    });
    $("omniumStringInput").addEventListener("input", (e) => {
      state.omniumSlotSelected = parseOmniumStringToSlotMap(e.target.value);
      state.omniumModified = buildCanonicalOmniumString() !== state.omniumProfileDefault;
      renderOmniumPanel();
      renderAllJointDimsWidgets();
    });
    $("btnOmniumCompareStats").addEventListener("click", generateOmniumStatCompareInCompareTab);
    $("btnOmniumCompareCores").addEventListener("click", generateOmniumCoreCompareInCompareTab);

    // Profile input & local loader
    $("simcInput").addEventListener("input", scheduleParse);
    $("btnLoadLocal").addEventListener("click", loadSelectedLocalProfile);
    $("btnClearProfile").addEventListener("click", () => {
      $("simcInput").value = "";
      state.parsed = null;
      state.inspectedStats = null;
      state.selectedBagUids.clear();
      renderCharPreview(null);
      renderBagSlots(null);
      syncOmniumFromParsed(null);
      renderStatInspectBox(null);
      refreshComboPreview();
    });
    $("btnToggleEditor").addEventListener("click", () => {
      state.editorCollapsed = !state.editorCollapsed;
      $("editorWrap").classList.toggle("hidden", state.editorCollapsed);
      $("btnToggleEditor").textContent = state.editorCollapsed ? "展开代码" : "收起代码";
    });

    // Top Gear helpers
    $("bagSearchInput").addEventListener("input", () => renderBagSlots(state.parsed));
    $("chkEmptyOffhand").addEventListener("change", refreshComboPreview);
    $("btnClearBagSelection").addEventListener("click", () => {
      state.selectedBagUids.clear();
      clearJointDims("top_gear");
      renderBagSlots(state.parsed);
      renderJointDimsWidget("top_gear");
      refreshComboPreview();
      updateRunButtonLabel();
    });
    $("btnSelectTopTrinkets").addEventListener("click", () => {
      const grp = (state.parsed?.bag_groups || []).find((g) => g.group === "trinket");
      if (!grp || !grp.items.length) {
        toast("背包中未发现饰品", "err");
        return;
      }
      grp.items.slice(0, 4).forEach((it) => state.selectedBagUids.add(it.uid));
      renderBagSlots(state.parsed);
      refreshComboPreview();
      toast(`已勾选装等最高的 ${Math.min(4, grp.items.length)} 件背包饰品`, "ok");
    });

    // Compare helpers & 12.1.7 one-click generators
    $("btnCompareRunNow").addEventListener("click", startSimulation);
    $("btnCompareBannerRun").addEventListener("click", startSimulation);
    $("btnAddCompareSet").addEventListener("click", () => {
      const letter = String.fromCharCode(65 + (state.compareSets.length % 26));
      state.compareSets.push({ id: state.nextCompareId++, name: `方案 ${letter}`, snippet: "" });
      renderCompareSets();
    });
    $("compareLoadoutImport").addEventListener("change", (e) => {
      const idx = e.target.value;
      if (idx === "") return;
      const lo = state.parsed?.saved_loadouts?.[Number(idx)];
      if (lo) {
        state.compareSets.push({
          id: state.nextCompareId++,
          name: lo.name,
          snippet: `talents=${lo.talents}`,
        });
        renderCompareSets();
      }
      e.target.value = "";
    });
    $("btnImportAllLoadouts").addEventListener("click", () => {
      const loadouts = state.parsed?.saved_loadouts || [];
      if (!loadouts.length) return;
      state.compareSets = loadouts.map((lo) => ({
        id: state.nextCompareId++,
        name: lo.name,
        snippet: `talents=${lo.talents}`,
      }));
      renderCompareSets();
      toast(`已一键导入 ${loadouts.length} 套已保存天赋方案`, "ok");
    });

    $("btnCmpAllFlasks").addEventListener("click", () => {
      const flasks = (state.gamedata?.consumables?.flask || []).filter((f) => f.value !== "auto" && f.value !== "disabled");
      state.compareSets = flasks.map((f) => ({
        id: state.nextCompareId++,
        name: f.label_zh,
        snippet: `flask=${f.value}`,
      }));
      revealCompareBanner(`已生成 ${flasks.length} 款 12.1.7 合剂对比方案，点击右侧按钮立即测算：`);
      toast(`已生成 ${flasks.length} 款 12.1.7 合剂横向对比方案`, "ok");
    });

    $("btnCmpAllPotions").addEventListener("click", () => {
      const potions = (state.gamedata?.consumables?.potion || []).filter((p) => p.value !== "auto" && p.value !== "disabled");
      state.compareSets = potions.map((p) => ({
        id: state.nextCompareId++,
        name: p.label_zh,
        snippet: `potion=${p.value}`,
      }));
      revealCompareBanner(`已生成 ${potions.length} 款 12.1.7 爆发药水对比方案，点击右侧按钮立即测算：`);
      toast(`已生成 ${potions.length} 款 12.1.7 爆发药水横向对比方案`, "ok");
    });

    $("btnCmpOmniumStats").addEventListener("click", generateOmniumStatCompareInCompareTab);

    $("btnCmpOmniumCores").addEventListener("click", generateOmniumCoreCompareInCompareTab);

    $("btnCmpSnapshotOmnium").addEventListener("click", () => {
      const canon = buildCanonicalOmniumString();
      if (!canon) {
        toast("当前万奥面板为空，请先点选节点", "err");
        return;
      }
      const coreEnt = getOmniumEntryById(state.omniumSlotSelected.core);
      const statEnt = getOmniumEntryById(state.omniumSlotSelected.stat);
      const capEnt = getOmniumEntryById(state.omniumSlotSelected.capstone);
      const label = [coreEnt, statEnt, capEnt]
        .filter(Boolean)
        .map((e) => e.name_zh.replace("符文", ""))
        .join(" + ") || "自定义万奥配置";
      state.compareSets.push({
        id: state.nextCompareId++,
        name: `万奥 · ${label}`,
        snippet: `omnium_talents=${canon}`,
      });
      renderCompareSets();
      toast(`已将当前万奥配置加入对比列表`, "ok");
    });

    // Run & Cancel & Log
    $("btnRunSim").addEventListener("click", startSimulation);
    $("btnRefreshHistory").addEventListener("click", loadHistory);
    $("btnToggleLog").addEventListener("click", () => {
      const con = $("liveLogConsole");
      const nowHidden = con.classList.toggle("hidden");
      $("btnToggleLog").textContent = nowHidden ? "展开实时日志" : "收起实时日志";
    });
    $("btnCancelRun").addEventListener("click", async () => {
      if (!state.activeRunId) return;
      try {
        await api(`/api/runs/${encodeURIComponent(state.activeRunId)}/cancel`, { method: "POST" });
        toast("已发送取消信号", "ok");
      } catch (err) {
        toast(err.message, "err");
      }
    });

    // Engine modal
    $("btnCheckEngine").addEventListener("click", openEngineModal);
    $("btnCloseEngineModal").addEventListener("click", () => $("engineModal").classList.add("hidden"));
    $("engineModal").addEventListener("click", (e) => {
      if (e.target === $("engineModal")) $("engineModal").classList.add("hidden");
    });
  }

  // ---- Boot ----
  async function boot() {
    initEvents();
    renderCompareSets();
    await Promise.all([loadGamedata(), loadEngineStatus(), loadLocalProfiles(), loadHistory()]);

    const sel = $("localProfileSelect");
    if (sel.options.length > 0 && sel.value) {
      const prefer = [...sel.options].find((o) => o.value === "qiyede-yu-shadow.simc");
      if (prefer) sel.value = prefer.value;
      await loadSelectedLocalProfile();
    }
  }

  boot();
})();
