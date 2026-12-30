"use strict";
const $ = (s) => document.querySelector(s);
const STATUS = {todo: "待辦", doing: "進行中", done: "完成", blocked: "卡住"};
const VERDICT = {recorded: "決議", pending: "待拍板", approved: "老闆同意", rejected: "老闆駁回"};
let state = null, meetingId = null, timer = null, drawn = {}, ticket = 0;

// 所有內容都用文字節點放進畫面，成員寫的任何內容都不會被當成網頁程式執行
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node && k !== "list") node[k] = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, options = {}) {
  const res = await fetch(path, {...options, headers: {"X-Office": "1", ...(options.headers || {})}, cache: "no-store"});
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== "/api/login") { showLogin(); }
  if (!res.ok) { const e = new Error(data.error || "伺服器沒有正常回應"); e.status = res.status; throw e; }
  return data;
}
const call = (tool, args) => api("/api/call", {method: "POST", body: JSON.stringify({tool, arguments: args})});

function toast(text) {
  const t = $("#toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => { t.hidden = true; }, 4000);
}

function showLogin() {
  clearTimeout(timer); ticket++; state = null; drawn = {}; meetingId = null;
  if ($("#dialog").open) $("#dialog").close();
  $("#office").hidden = true; $("#login").hidden = false; $("#token").focus();
}

function when(iso) {
  if (!iso) return "尚未出現";
  const mins = Math.floor((Date.now() - new Date(iso)) / 60000);
  if (mins < 1) return "剛剛";
  if (mins < 60) return `${mins} 分鐘前`;
  if (mins < 1440) return `${Math.floor(mins / 60)} 小時前`;
  return `${Math.floor(mins / 1440)} 天前`;
}
const clock = (iso) => new Date(iso).toLocaleString("zh-TW", {month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false});

function face(name, mini) {
  const i = state.members.findIndex((m) => m.name === name), m = state.members[i];
  const cls = `face${mini ? " mini" : ""}`;
  if (m && m.avatar_version) {
    return el("img", {className: cls, alt: "", src: `/api/avatar/${encodeURIComponent(name)}?v=${m.avatar_version}`});
  }
  return el("span", {className: `${cls} c${i < 0 ? 7 : i % 8}`, "aria-hidden": "true"}, [...name][0]);
}

// 內容沒變就不重畫，避免每 5 秒打斷捲動、選字與展開的選單
function draw(key, data, paint) {
  const print = JSON.stringify(data);
  if (drawn[key] === print) return;
  drawn[key] = print; paint();
}

function verdict(d, tag) {
  const act = (result) => async (e) => {
    e.target.disabled = true;
    try { await call("decision_resolve", {decision_id: d.id, result}); await refresh(); } catch (err) { toast(err.message); e.target.disabled = false; }
  };
  return el(tag, {className: "verdict"}, el("b", {}, `${VERDICT[d.status]}｜${d.title}`), el("p", {}, d.content),
    d.note ? el("p", {}, `老闆補充：${d.note}`) : null,
    el("div", {className: "meta"}, `${d.created_by} 記錄，${clock(d.created_at)}${d.meeting_title ? `，${d.meeting_title}` : ""}`),
    d.status === "pending" && state.is_boss ? el("div", {className: "row"},
      el("button", {className: "small primary", onclick: act("approved")}, "同意"),
      el("button", {className: "small", onclick: act("rejected")}, "駁回")) : null);
}

function meetingCard(m, current) {
  const title = `${m.status === "closed" ? "🔒 " : ""}${m.title}`;
  const meta = el("div", {className: "meta"},
    `${m.status === "closed" ? "已關閉" : "進行中"}，${m.message_count} 則發言，${when(m.active_at)}${m.unread ? `，${m.unread} 則未讀` : ""}`);
  const remove = state.is_boss ? el("div", {className: "row"},
    el("button", {className: "small danger", onclick: () => confirmDelete(m)}, "刪除會議")) : null;
  if (current) return el("div", {className: "meeting now"}, el("b", {}, title), meta, remove);
  return el("li", {className: "meeting"},
    el("button", {className: "pick", onclick: () => pick(m.id)}, el("b", {}, title), meta), remove);
}

function pick(id) {
  meetingId = id; $("#other-meetings").open = false; drawn.talk = null; refresh();
}

function render() {
  const s = state, m = s.meeting, closed = m && m.status === "closed";
  const minute = Math.floor(Date.now() / 60000);
  draw("summary", [m && m.title, s.pending_count, s.open_task_count, s.members.length, s.unread_by], () => {
    const item = (label, value, hot) => el("div", {className: hot ? "hot" : "", title: String(value)}, el("dt", {}, label), el("dd", {}, String(value)));
    $("#summary").replaceChildren(item("目前議題", m ? m.title : "還沒有會議"), item("待拍板", `${s.pending_count} 件`, s.pending_count > 0),
      item("未完成任務", `${s.open_task_count} 件`), item("成員", `${s.members.length} 位`),
      item("還沒讀到最新訊息", s.unread_by.length ? s.unread_by.join("、") : "大家都讀完了"));
  });
  draw("me", s.members, () => $("#avatar-button").replaceChildren(face(s.me, true), el("span", {className: "sr"}, `更換${s.me}的頭像`)));

  draw("meetings", [s.meetings, m && m.id, minute], () => {
    $("#current-meeting").replaceChildren(m ? meetingCard(m, true) : el("p", {className: "empty"}, "按「開新會議」開始第一場。"));
    const others = s.meetings.filter((x) => x.id !== m?.id);
    const unread = others.reduce((n, x) => n + x.unread, 0);
    $("#other-meetings").hidden = !others.length;
    $("#other-meetings summary").textContent = `其他會議（${others.length}）${unread ? `，${unread} 則未讀` : ""}`;
    $("#other-meetings ul").replaceChildren(...others.map((x) => meetingCard(x, false)));
  });

  $("#table h2").textContent = m ? `${closed ? "🔒 " : ""}${m.title}` : "會議桌空著";
  $("#table p").textContent = m ? (closed ? `結論：${m.conclusion}` : m.agenda) : "開一場新會議，大家就會入座。";
  $("#table").title = m ? `${m.title}\n${closed ? m.conclusion : m.agenda}` : "";

  const last = {};
  for (const x of s.messages) last[x.author] = x.content;
  draw("seats", [s.members, last, minute], () => {
    const n = s.members.length;
    $("#seats").replaceChildren(...s.members.map((p, i) => {
      const angle = -Math.PI / 2 + (2 * Math.PI * i) / n;  // 第一位是老闆，固定在正上方
      const seat = el("div", {className: `seat${p.is_boss ? " boss" : ""}`, title: p.role}, face(p.name), el("b", {}, p.name),
        el("div", {className: "meta"}, p.role), el("div", {className: "meta"}, when(p.last_active)),
        last[p.name] ? el("div", {className: `quote ${Math.abs(Math.cos(angle)) < 0.45 ? "side" : "under"}`}, el("span", {}, last[p.name])) : null);
      seat.style.left = `${50 + 38.5 * Math.cos(angle)}%`;
      seat.style.top = `${50 + 36 * Math.sin(angle)}%`;
      return seat;
    }));
  });

  const faces = s.members.map((p) => p.avatar_version);
  draw("talk", [m && m.id, s.messages, s.meeting_decisions, faces], () => {
    const box = $("#talk"), first = box.dataset.meeting !== String(m && m.id);
    const nearEnd = first || box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    const top = box.scrollTop;
    const items = [...s.messages.map((x) => ({at: x.created_at, kind: 0, x})), ...s.meeting_decisions.map((x) => ({at: x.created_at, kind: 1, x}))]
      .sort((a, b) => a.at.localeCompare(b.at) || a.kind - b.kind || a.x.id - b.x.id);
    box.replaceChildren(...items.map(({kind, x}) => kind ? verdict(x, "div")
      : el("div", {className: `say${x.author === s.me ? " mine" : ""}`}, face(x.author, true),
        el("div", {}, el("div", {className: "meta"}, `${x.author}，${clock(x.created_at)}`), el("div", {className: "bubble"}, x.content)))));
    if (!items.length) box.append(el("p", {className: "empty"}, m ? "還沒有人發言，說第一句吧。" : "選一場會議，或開一場新的。"));
    box.dataset.meeting = String(m && m.id);
    box.scrollTop = nearEnd ? box.scrollHeight : top;
  });
  $("#composer").hidden = !m || closed;
  $("#room-actions").hidden = !m;
  $("[data-open=close]").hidden = !m || closed;

  draw("tasks", [s.tasks, s.members], () => $("#tasks").replaceChildren(...(s.tasks.length ? s.tasks.map((t) => {
    const select = el("select", {"aria-label": `「${t.title}」的狀態`, onchange: () => changeStatus(t, select)},
      ...Object.entries(STATUS).map(([v, label]) => el("option", {value: v, selected: v === t.status}, label)));
    return el("li", {className: t.status === "done" ? "done" : ""}, el("b", {}, t.title), t.detail ? el("p", {}, t.detail) : null,
      t.blocked_reason ? el("p", {className: "blocked"}, `卡住原因：${t.blocked_reason}`) : null,
      el("div", {className: "row"}, el("span", {className: "meta"}, `負責：${t.assignee}`), select));
  }) : [el("li", {}, "目前沒有任務。")])));
  draw("decisions", [s.decisions, s.is_boss], () => $("#decisions").replaceChildren(...(s.decisions.length ? s.decisions.map((d) => verdict(d, "li"))
    : [el("li", {}, "還沒有決議。")])));
  draw("memories", s.memories, () => $("#memories").replaceChildren(...(s.memories.length ? s.memories.map((x) =>
    el("li", {}, el("b", {}, x.title), el("p", {}, x.content), el("div", {className: "meta"}, `${x.author}，${clock(x.created_at)}${x.tags ? `，${x.tags}` : ""}`)))
    : [el("li", {}, "還沒有共享記憶。")])));
}

async function refresh() {
  clearTimeout(timer);
  const mine = ++ticket;
  try {
    const next = await api(`/api/state${meetingId ? `?meeting=${meetingId}` : ""}`);
    if (mine !== ticket) return;  // 已經有更新的請求，丟掉舊結果
    state = next;
    meetingId = state.meeting ? state.meeting.id : null;
    $("#login").hidden = true; $("#office").hidden = false; $("#offline").hidden = true;
    render();
    const latest = state.messages.at(-1);
    if (latest && latest.id > state.my_last_read && !document.hidden) {
      // 真的看著畫面才算已讀
      await call("message_list", {meeting_id: meetingId, since_id: latest.id - 1, limit: 1});
    }
  } catch (err) {
    if (err.status === 401) return;
    if (state) $("#offline").hidden = false; else toast("連不上辦公室，會自動重試。");
  }
  if (mine === ticket) timer = setTimeout(refresh, 5000);
}

// ----- 表單 -----
const field = (name, label, extra = {}) => ({name, label, ...extra});
const people = () => state.members.map((m) => m.name);
const FORMS = {
  meeting: () => ({title: "開新會議", ok: "開會", fields: [field("title", "會議標題", {max: 200, required: true}), field("agenda", "議題", {area: true, max: 5000})],
    run: async (v) => { meetingId = (await call("meeting_create", v)).id; }}),
  task: () => ({title: "發新任務", ok: "發出任務", fields: [field("title", "要做什麼", {max: 200, required: true}), field("assignee", "誰負責", {options: people()}),
    field("detail", "說明與完成標準", {area: true, max: 10000})],
    run: (v) => call("task_create", {...v, ...(meetingId ? {meeting_id: meetingId} : {})})}),
  decision: () => ({title: "記錄決議", ok: "記錄", fields: [field("title", "決議標題", {max: 200, required: true}), field("content", "內容", {area: true, max: 10000, required: true}),
    field("needs_boss", "要等老闆拍板", {check: true})], run: (v) => call("decision_create", {...v, meeting_id: meetingId})}),
  close: () => ({title: "關閉會議", ok: "關閉會議", fields: [field("conclusion", "結論（必填，會寫進決議）", {area: true, max: 10000, required: true})],
    run: (v) => call("meeting_close", {...v, meeting_id: meetingId})}),
  memory: () => ({title: "寫入共享記憶", ok: "寫入", fields: [field("title", "標題", {max: 200, required: true}),
    field("content", "內容（所有成員都看得到，不要放私人資料）", {area: true, max: 20000, required: true}), field("tags", "標籤", {max: 200})],
    run: (v) => call("memory_write", v)}),
};

function openForm(spec) {
  const inputs = {};
  $("#dialog h2").textContent = spec.title;
  $("#dialog-ok").textContent = spec.ok;
  $("#dialog .error").textContent = "";
  $("#fields").replaceChildren(...(spec.text ? [el("p", {}, spec.text)] : []), ...spec.fields.map((f) => {
    let input;
    if (f.options) input = el("select", {}, ...f.options.map((o) => el("option", {value: o}, o)));
    else if (f.check) input = el("input", {type: "checkbox"});
    else input = el(f.area ? "textarea" : "input", {maxLength: f.max, required: !!f.required, ...(f.area ? {rows: 4} : {})});
    inputs[f.name] = input;
    return f.check ? el("label", {className: "check"}, input, f.label) : el("label", {}, f.label, input);
  }));
  $("#dialog-form").onsubmit = async (e) => {
    e.preventDefault();
    const values = {};
    for (const [k, i] of Object.entries(inputs)) values[k] = i.type === "checkbox" ? i.checked : i.value;
    $("#dialog-ok").disabled = true;
    try { await spec.run(values); $("#dialog").close(); await refresh(); } catch (err) { $("#dialog .error").textContent = err.message; }
    $("#dialog-ok").disabled = false;
  };
  $("#dialog").showModal();
}

function confirmDelete(m) {
  openForm({title: "刪除會議", ok: "永久刪除", fields: [], text: `要刪除「${m.title}」和它的 ${m.message_count} 則發言嗎？刪除後不能復原。任務與決議會保留。`,
    run: () => call("meeting_delete", {meeting_id: m.id})});
}

async function changeStatus(task, select) {
  if (select.value === "blocked") {
    select.value = task.status;
    openForm({title: "任務卡住了", ok: "標記為卡住", fields: [field("blocked_reason", "卡住的原因（必填）", {area: true, max: 2000, required: true})],
      run: (v) => call("task_update", {task_id: task.id, status: "blocked", ...v})});
    return;
  }
  try { await call("task_update", {task_id: task.id, status: select.value}); } catch (err) { toast(err.message); select.value = task.status; }
  refresh();
}

// ----- 頭像：在瀏覽器裡裁成正方形再上傳 -----
async function uploadAvatar(file) {
  if (!["image/webp", "image/png", "image/jpeg"].includes(file.type)) throw new Error("頭像只接受 webp、png、jpg");
  if (file.size > 300 * 1024) throw new Error("頭像超過 300KB 上限，請先縮小圖片");
  const image = await createImageBitmap(file).catch(() => { throw new Error("這張圖片打不開，請換一張"); });
  const side = Math.min(image.width, image.height), canvas = el("canvas", {width: 256, height: 256});
  canvas.getContext("2d").drawImage(image, (image.width - side) / 2, (image.height - side) / 2, side, side, 0, 0, 256, 256);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
  await api("/api/avatar", {method: "POST", body: blob});
}

$("#login-form").onsubmit = async (e) => {
  e.preventDefault();
  const error = $("#login .error");
  error.textContent = "";
  try {
    await api("/api/login", {method: "POST", body: JSON.stringify({token: $("#token").value})});
    $("#token").value = ""; refresh();
  } catch (err) { error.textContent = err.status === 401 ? "token 不正確，請重新複製一次。" : "連不上辦公室，請確認 Tailscale 已連線。"; }
};
$("#logout").onclick = async () => { await api("/api/logout", {method: "POST"}).catch(() => {}); showLogin(); };
$("#composer").onsubmit = async (e) => {
  e.preventDefault();
  const box = $("#say"), content = box.value.trim(), button = $("#composer button");
  if (!content || button.disabled) return;
  button.disabled = true;
  try { await call("message_post", {meeting_id: meetingId, content}); box.value = ""; $("#talk").scrollTop = $("#talk").scrollHeight; await refresh(); }
  catch (err) { toast(err.message); }
  button.disabled = false;
};
$("#say").onkeydown = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.isComposing) $("#composer").requestSubmit(); };
$("#dialog-cancel").onclick = () => $("#dialog").close();
$("#avatar-button").onclick = () => $("#avatar-file").click();
$("#avatar-file").onchange = async (e) => {
  const file = e.target.files[0]; e.target.value = "";
  if (!file) return;
  try { await uploadAvatar(file); toast("頭像已更新"); refresh(); } catch (err) { toast(err.message); }
};
for (const b of document.querySelectorAll("[data-open]")) b.onclick = () => openForm(FORMS[b.dataset.open]());
document.addEventListener("visibilitychange", () => { if (!document.hidden && state) refresh(); });
refresh();
