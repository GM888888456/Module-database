/* ============================================================
   医院 · 健康页模块（2026-12-06 补全版）
   子页：总览 / 健康档案 / 健康记录 / 预约 / 药物·提醒 / 体征 /
         就诊历史 / 评估·医保。数据全走 /v1/health/*（含 059 扩展）。
   渲染策略：子页首次切入才拉数据并建 DOM；60s 内缓存，写操作后
   失效当前子页缓存；事件委托，无逐节点监听器。
   ============================================================ */
window.HospitalModule = (() => {
  "use strict";
  const RECORD_TYPES = [
    ["DIAGNOSIS", "诊断", "danger"], ["SYMPTOM", "症状", "warn"],
    ["ALLERGY", "过敏", "danger"], ["SURGERY", "手术", "accent"],
    ["MEDICATION_HISTORY", "用药史", "info"], ["IMMUNIZATION", "免疫", "ok"],
    ["FOLLOWUP", "随访", "info"], ["LAB_RESULT", "检验", "ok"],
    ["INSURANCE", "医保", "warn"], ["OTHER", "其他", ""],
  ];
  const APPT_STATUS = {
    SCHEDULED: ["待诊", "accent"], CONFIRMED: ["已确认", "info"],
    COMPLETED: ["已完成", "ok"], CANCELLED: ["已取消", ""], NO_SHOW: ["爽约", "danger"],
  };
  const MED_STATUS = {
    ACTIVE: ["在用", "ok"], COMPLETED: ["已完成", ""],
    PAUSED: ["暂停", "warn"], DISCONTINUED: ["停用", "danger"],
  };
  const VITAL_METRICS = [
    ["TEMPERATURE", "体温", "°C"], ["HEART_RATE", "心率", "次/分"],
    ["RESPIRATORY_RATE", "呼吸", "次/分"], ["BLOOD_OXYGEN", "血氧", "%"],
    ["BLOOD_GLUCOSE", "血糖", "mmol/L"], ["BLOOD_PRESSURE", "血压", "mmHg"],
    ["WEIGHT", "体重", "kg"], ["HEIGHT", "身高", "cm"],
    ["PAIN_SCALE", "疼痛评分", "分"], ["OTHER", "其他", ""],
  ];
  const VITAL_LABEL = Object.fromEntries(VITAL_METRICS.map(m => [m[0], m[1]]));
  const SLOT_LABELS = { MORNING: "上午", AFTERNOON: "下午", EVENING: "晚间" };
  const DOSE_OUTCOMES = { TAKEN: ["已服", "ok"], SKIPPED: ["跳过", "warn"], MISSED: ["漏服", "danger"], LATE: ["晚服", "warn"] };
  const VISIT_STAGES = [
    ["REGISTERED", "挂号"], ["TRIAGED", "分诊"], ["IN_CONSULT", "就诊"],
    ["PRESCRIBED", "开方"], ["DISPENSED", "取药"], ["FOLLOWUP_DUE", "复查"], ["CLOSED", "完成"],
  ];
  const VISIT_STAGE_LABEL = Object.fromEntries(VISIT_STAGES.map((s) => [s[0], s[1]]));
  const VISIT_STAGE_KIND = { REGISTERED: "accent", TRIAGED: "info", IN_CONSULT: "info", PRESCRIBED: "warn", DISPENSED: "ok", FOLLOWUP_DUE: "warn", CLOSED: "" };
  const VISIT_ACTIONS = {
    REGISTERED: [["triage", "分诊"]],
    TRIAGED: [["consult", "就诊"]],
    IN_CONSULT: [["prescribe", "开方"], ["close", "关闭"]],
    PRESCRIBED: [["dispense", "取药"], ["followup", "复查"], ["close", "关闭"]],
    DISPENSED: [["followup", "复查"], ["close", "关闭"]],
    FOLLOWUP_DUE: [["close", "关闭"]],
    CLOSED: [],
  };
  const SEVERITIES = ["MILD", "MODERATE", "SEVERE", "CRITICAL"];
  const SEVERITY_LABELS = { MILD: "轻度", MODERATE: "中度", SEVERE: "重度", CRITICAL: "危重" };
  const TTL = 60000;

  let root = null, opened = false, view = "overview";
  const cache = Object.create(null);
  let recordTypeFilter = "", medFilter = "ACTIVE", vitalFilter = "";

  /* ---- 基础 ---- */
  function owner() { return ownerDefault(); }
  function needOwner() {
    const o = owner();
    if (!o) throw new Error("请先在顶部工具栏填写 owner_entity_id 并保存");
    return o;
  }
  function authHeaders() {
    const h = { "Content-Type": "application/json" };
    const t = token();
    if (t) h["Authorization"] = "Bearer " + t;
    return h;
  }
  async function api(method, path, body) {
    const init = { method, headers: authHeaders() };
    if (body !== undefined) init.body = JSON.stringify(body);
    const resp = await fetch(path, init);
    const text = await resp.text();
    let data = null;
    try { data = JSON.parse(text); } catch (e) { data = text; }
    if (!resp.ok) {
      const d = data && data.detail !== undefined ? data.detail : text.slice(0, 200);
      throw new Error(typeof d === "string" ? d : JSON.stringify(d));
    }
    return data;
  }
  function qs(params) {
    const parts = [];
    for (const [k, v] of Object.entries(params || {})) {
      if (v !== undefined && v !== null && v !== "") parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(v));
    }
    return parts.length ? "?" + parts.join("&") : "";
  }
  function badge(text, kind) { return '<span class="hosp-badge ' + (kind || "") + '">' + esc(text) + "</span>"; }
  function fmtDT(iso) { return iso ? String(iso).replace("T", " ").slice(0, 16) : "—"; }
  function yuan(cents) { return "¥" + (Number(cents || 0) / 100).toFixed(2); }
  function nowIso() { return new Date().toISOString(); }
  function localToIso(v) { return v ? new Date(v).toISOString() : ""; }
  function todayStr() {
    const d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function nowLocalInput() {
    const d = new Date();
    return todayStr() + "T" + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }

  let noticeTimer = null;
  function say(msg, isErr) {
    const el = root && root.querySelector("#hospNotice");
    if (!el) return;
    el.textContent = msg || "";
    el.className = "hosp-note" + (isErr ? " hosp-err" : "");
    if (noticeTimer) clearTimeout(noticeTimer);
    if (msg && !isErr) noticeTimer = setTimeout(() => { el.textContent = ""; }, 6000);
  }
  function invalidate(v) { delete cache[v || view]; }

  /* ---- 总览 ---- */
  async function dataOverview() {
    const o = needOwner();
    return api("GET", "/v1/health/summary" + qs({ owner_entity_id: o }));
  }
  function htmlOverview(s) {
    const kpi = (k, v, sub) => '<div class="hosp-kpi"><div class="k">' + esc(k) + '</div><div class="v">' + esc(v) + '</div>' + (sub ? '<div class="s">' + esc(sub) + "</div>" : "") + "</div>";
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-kpis">'
      + kpi("健康记录", s.record_count, "只追加台账")
      + kpi("待诊预约", s.upcoming_appointment_count, "待诊 + 已确认")
      + kpi("在用药物", s.active_medication_count, "ACTIVE")
      + kpi("就诊历史", s.visit_count === null ? "未接入" : s.visit_count, s.visit_count === null ? "迁移 059 未应用" : "医疗就诊")
      + "</div>";
    const pipe = s.visit_pipeline || {};
    const inFlow = (pipe.TRIAGED || 0) + (pipe.IN_CONSULT || 0);
    if (s.visit_count !== null && s.visit_count !== undefined) {
      h += '<div class="hosp-kpis">'
        + kpi("诊疗中", inFlow, "分诊 + 就诊")
        + kpi("待取药", pipe.PRESCRIBED || 0, "已开方未取药")
        + kpi("待复查", pipe.FOLLOWUP_DUE || 0, "复查已安排")
        + kpi("待取处方", s.active_prescriptions === null ? "—" : s.active_prescriptions, "ACTIVE 处方")
        + "</div>";
    }
    const critAlerts = (s.vital_alerts || []).filter(a => a.alerts.some(x => x.level === "CRITICAL"));
    if (critAlerts.length) {
      h += '<div class="hosp-card" style="border-color:var(--t-risk)"><h3>⚠ 体征危重预警（' + critAlerts.length + "）</h3>";
      for (const a of critAlerts) {
        h += '<div class="hosp-row"><span class="grow">' + badge(a.label, "danger") + " <b>" + esc(a.display) + "</b> "
          + esc(a.alerts.filter(x => x.level === "CRITICAL").map(x => x.message).join("；")) + "</span></div>";
      }
      h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="vitals">去体征页</button></div></div>';
    }
    if (s.adherence_average !== null && s.adherence_average !== undefined) {
      h += '<div class="hosp-card"><h3>服药依从性</h3><div class="hosp-row"><span class="grow">近 30 天平均依从性 <b>'
        + Math.round(s.adherence_average * 100) + "%</b></span></div>"
        + '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="medications">去用药页</button></div></div>';
    }
    if (s.degraded && s.degraded.length) {
      h += '<div class="hosp-card"><span class="hosp-err">部分数据不可用（' + esc(s.degraded.join("、")) + '）——数据库迁移 059 可能尚未应用。</span></div>';
    }
    h += '<div class="hosp-card"><h3>健康档案</h3>';
    if (s.profile) {
      const p = s.profile;
      h += '<div class="hosp-row"><span class="grow">血型 ' + esc(p.blood_type || "—") + ' · 慢性病 ' + esc((p.chronic_conditions || []).join("、") || "无")
        + ' · 过敏 ' + esc((p.known_allergies || []).join("、") || "无") + '</span>'
        + '<span class="meta">' + esc(p.primary_institution || "") + (p.primary_doctor ? " · " + esc(p.primary_doctor) : "") + "</span></div>";
    } else {
      h += '<div class="hosp-empty">尚未建立健康档案。</div>';
    }
    h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="profile">去档案</button></div></div>';
    h += '<div class="hosp-card"><h3>近期预约</h3>';
    if (s.upcoming_appointments.length) {
      for (const a of s.upcoming_appointments) {
        h += '<div class="hosp-row"><span class="meta">' + esc(fmtDT(a.appointment_at)) + "</span>" + badge(SLOT_LABELS[a.time_slot] || a.time_slot, "info")
          + '<span class="grow">' + esc([a.department, a.doctor, a.institution].filter(Boolean).join(" · ") || "—") + "</span>"
          + badge((APPT_STATUS[a.status] || [a.status])[0], (APPT_STATUS[a.status] || ["", ""])[1]) + "</div>";
      }
    } else h += '<div class="hosp-empty">暂无待诊预约。</div>';
    h += "</div>";
    h += '<div class="hosp-card"><h3>在用药物</h3>';
    if (s.active_medications.length) {
      for (const m of s.active_medications) {
        const nd = m.next_dose ? (m.next_dose.today ? "今天 " : "明天 ") + m.next_dose.time : "无排期";
        h += '<div class="hosp-row"><span class="grow"><b>' + esc(m.name) + "</b> " + esc([m.dosage, m.frequency, m.route].filter(Boolean).join(" · ")) + "</span>"
          + '<span class="meta">下次服药：' + esc(nd) + "</span></div>";
      }
    } else h += '<div class="hosp-empty">暂无在用药物。</div>';
    h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="medications">去用药</button></div></div>';
    h += '<div class="hosp-card"><h3>最新体征</h3>';
    if (s.latest_vitals.length) {
      for (const v of s.latest_vitals) {
        h += '<div class="hosp-row"><span class="grow">' + badge(v.label || VITAL_LABEL[v.metric] || v.metric, "accent") + " <b>" + esc(v.display) + "</b></span>"
          + '<span class="meta">' + esc(fmtDT(v.measured_on)) + "</span></div>";
      }
    } else h += '<div class="hosp-empty">暂无体征记录。</div>';
    h += '<div class="hosp-formrow"><button class="hosp-btn" data-act="goto" data-view="vitals">去记体征</button></div></div>';
    h += "</div>";
    return h;
  }

  /* ---- 健康档案（含医生调用摘要） ---- */
  async function dataProfile() {
    const o = needOwner();
    const [profile, summary] = await Promise.all([
      api("GET", "/v1/health/profile/" + encodeURIComponent(o)),
      api("GET", "/v1/health/profile/" + encodeURIComponent(o) + "/clinical-summary")
        .catch(() => null),
    ]);
    return { profile, summary };
  }
  function htmlProfile(ctx) {
    const p = ctx.profile;
    const summary = ctx.summary;
    const v = (x) => esc(x == null ? "" : x);
    let h = '<div class="hosp-view"><div class="hosp-card"><h3>健康档案' + (p ? "" : "（尚未建立，填写后保存）") + "</h3>";
    h += '<form data-form="profile"><div class="hosp-form">'
      + '<label>血型<input name="blood_type" value="' + v(p && p.blood_type) + '" placeholder="A RhD阳性"/></label>'
      + '<label class="wide">慢性病（逗号分隔）<input name="chronic_conditions" value="' + v(p ? (p.chronic_conditions || []).join("，") : "") + '" placeholder="慢性胃炎，高血压"/></label>'
      + '<label class="wide">过敏（逗号分隔）<input name="known_allergies" value="' + v(p ? (p.known_allergies || []).join("，") : "") + '" placeholder="青霉素，海鲜"/></label>'
      + '<label class="wide">家族史（逗号分隔）<input name="family_history" value="' + v(p ? (p.family_history || []).join("，") : "") + '" placeholder="父亲：高血压，母亲：糖尿病"/></label>'
      + '<label class="wide">手术史（逗号分隔）<input name="surgical_history" value="' + v(p ? (p.surgical_history || []).join("，") : "") + '" placeholder="2019 阑尾切除术"/></label>'
      + '<label class="wide">体检报告（每行一条：日期|机构|摘要）<textarea name="checkup_reports" placeholder="2026-09-01|联合医院|年度体检未见重大异常">'
      + v(p ? (p.checkup_reports || []).map(r => [r.date, r.institution, r.summary].filter(Boolean).join("|")).join("\\n") : "") + "</textarea></label>"
      + '<label>常去机构<input name="primary_institution" value="' + v(p && p.primary_institution) + '"/></label>'
      + '<label>常去医生<input name="primary_doctor" value="' + v(p && p.primary_doctor) + '"/></label>'
      + '<label>紧急联系人<input name="emergency_contact_name" value="' + v(p && p.emergency_contact_name) + '"/></label>'
      + '<label>紧急联系电话<input name="emergency_contact_phone" value="' + v(p && p.emergency_contact_phone) + '"/></label>'
      + '<label class="wide">备注<textarea name="notes">' + v(p && p.notes) + "</textarea></label>"
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">保存档案</button>'
      + '<span class="hosp-note">PUT upsert：每人一份，重复保存覆盖。</span></div></form></div>';
    if (summary) {
      h += '<div class="hosp-card"><h3>医生调用摘要 <span class="hosp-note">（接诊时一次拉全：过敏 / 慢性病 / 近诊 / 在用药物 / 预警 / 待诊）</span></h3>';
      h += '<div class="hosp-row"><span class="grow">过敏：<b>' + esc((summary.allergies || []).join("、") || "无") + "</b></span></div>";
      h += '<div class="hosp-row"><span class="grow">慢性病：' + esc((summary.chronic_conditions || []).join("、") || "无") + "</span></div>";
      if ((summary.recent_diagnoses || []).length) {
        h += '<div class="hosp-row"><span class="grow">近诊：' + esc(summary.recent_diagnoses.map(d => (d.recorded_on || "") + " " + (d.title || "")).join("；")) + "</span></div>";
      }
      if ((summary.active_medications || []).length) {
        h += '<div class="hosp-row"><span class="grow">在用药物：' + esc(summary.active_medications.map(m => m.name + (m.dosage ? " " + m.dosage : "") + (m.frequency ? "（" + m.frequency + "）" : "")).join("、")) + "</span></div>";
      }
      for (const a of (summary.vital_alerts || [])) {
        h += '<div class="hosp-row"><span class="grow">' + badge("预警", "danger") + " " + esc(a.label) + " " + esc(a.display) + "：" + esc(a.alerts.map(x => x.message).join("；")) + "</span></div>";
      }
      if ((summary.upcoming_appointments || []).length) {
        h += '<div class="hosp-row"><span class="grow">待诊预约：' + esc(summary.upcoming_appointments.map(a => fmtDT(a.appointment_at) + " " + (a.department || "")).join("；")) + "</span></div>";
      }
      h += "</div>";
    }
    h += "</div>";
    return h;
  }

  /* ---- 健康记录 ---- */
  async function dataRecords() {
    const o = needOwner();
    return api("GET", "/v1/health/records" + qs({ owner_entity_id: o, record_type: recordTypeFilter, limit: 50 }));
  }
  function htmlRecords(data) {
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><div class="hosp-chips">'
      + '<button class="hosp-chip' + (recordTypeFilter === "" ? " active" : "") + '" data-act="rec-filter" data-type="">全部</button>'
      + RECORD_TYPES.map(t => '<button class="hosp-chip' + (recordTypeFilter === t[0] ? " active" : "") + '" data-act="rec-filter" data-type="' + t[0] + '">' + t[1] + "</button>").join("")
      + '</div></div>';
    h += '<div class="hosp-card"><h3>录入健康记录 <span class="hosp-note">（只追加；更正请录新记录）</span></h3>'
      + '<form data-form="record"><div class="hosp-form">'
      + '<label>类型<select name="record_type">' + RECORD_TYPES.map(t => '<option value="' + t[0] + '">' + t[1] + "</option>").join("") + "</select></label>"
      + '<label class="wide">标题<input name="title" required placeholder="如：急性胃炎复诊"/></label>'
      + '<label class="wide">描述<textarea name="description" placeholder="检查结果、医嘱…"></textarea></label>'
      + '<label>机构<input name="institution"/></label>'
      + '<label>科室<input name="department"/></label>'
      + '<label>记录日期<input type="date" name="recorded_on"/></label>'
      + '<label>发生日期<input type="date" name="occurred_on"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">录入</button></div></form></div>';
    h += '<div class="hosp-card"><h3>记录（' + data.count + "）</h3>";
    if (!data.items.length) h += '<div class="hosp-empty">暂无记录。</div>';
    for (const r of data.items) {
      const t = RECORD_TYPES.find(x => x[0] === r.record_type) || ["", r.record_type, ""];
      h += '<div class="hosp-row"><span class="grow">' + badge(t[1], t[2]) + " <b>" + esc(r.title) + "</b>"
        + '<div class="meta">' + esc([fmtDT(r.recorded_on ? r.recorded_on + "T00:00:00" : "") , r.institution, r.department].filter(x => x && x !== "—").join(" · ") || "—") + "</div></span>"
        + '<button class="hosp-btn" data-act="toggle" data-target="rd-' + esc(r.id) + '">详情</button></div>'
        + '<div class="hosp-detail" id="rd-' + esc(r.id) + '" hidden>' + esc(r.description || "（无描述）")
        + (r.source_ref ? "\\n来源：" + esc(r.source_ref) : "") + "</div>";
    }
    h += "</div></div>";
    return h;
  }

  /* ---- 预约 ---- */
  async function dataAppointments() {
    const o = needOwner();
    return api("GET", "/v1/health/appointments" + qs({ owner_entity_id: o, limit: 100 }));
  }
  function htmlAppointments(data) {
    const now = Date.now();
    const upcoming = data.items.filter(a => ["SCHEDULED", "CONFIRMED"].includes(a.status) && new Date(a.appointment_at).getTime() >= now)
      .sort((x, y) => new Date(x.appointment_at) - new Date(y.appointment_at));
    const history = data.items.filter(a => !upcoming.includes(a))
      .sort((x, y) => new Date(y.appointment_at) - new Date(x.appointment_at));
    const row = (a, editable) => {
      const st = APPT_STATUS[a.status] || [a.status, ""];
      let h = '<div class="hosp-row"><span class="meta">' + esc(fmtDT(a.appointment_at)) + "</span>"
        + badge(SLOT_LABELS[a.time_slot] || a.time_slot || "", "info")
        + '<span class="grow">' + esc([a.department, a.doctor, a.institution].filter(Boolean).join(" · ") || "—")
        + (a.note ? '<div class="meta">' + esc(a.note) + "</div>" : "") + "</span>"
        + badge(st[0], st[1]);
      if (editable) {
        h += '<span class="hosp-actions">';
        if (a.status === "SCHEDULED") h += '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="CONFIRMED">确认</button>';
        if (a.status === "SCHEDULED" || a.status === "CONFIRMED") {
          h += '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="COMPLETED">完成</button>'
            + '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="CANCELLED">取消</button>'
            + '<button class="hosp-btn" data-act="appt-status" data-id="' + esc(a.id) + '" data-status="NO_SHOW">爽约</button>'
            + '<button class="hosp-btn" data-act="toggle" data-target="ae-' + esc(a.id) + '">改期</button>';
        }
        h += "</span>";
      }
      h += "</div>";
      if (editable) {
        const dt = String(a.appointment_at).slice(0, 16);
        h += '<form class="hosp-form" data-form="appt-edit" data-id="' + esc(a.id) + '" id="ae-' + esc(a.id) + '" hidden style="margin:4px 0 8px">'
          + '<label>时间<input type="datetime-local" name="appointment_at" required value="' + esc(dt) + '"/></label>'
          + '<label>科室<input name="department" value="' + esc(a.department || "") + '"/></label>'
          + '<label>医生<input name="doctor" value="' + esc(a.doctor || "") + '"/></label>'
          + '<label>机构<input name="institution" value="' + esc(a.institution || "") + '"/></label>'
          + '<label class="wide">备注<input name="note" value="' + esc(a.note || "") + '"/></label>'
          + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">保存改期</button></div></form>';
      }
      return h;
    };
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><h3>新建预约</h3><form data-form="appt"><div class="hosp-form">'
      + '<label>时间<input type="datetime-local" name="appointment_at" required/></label>'
      + '<label>科室<input name="department" placeholder="消化内科"/></label>'
      + '<label>医生<input name="doctor"/></label>'
      + '<label>机构<input name="institution" placeholder="联合医院"/></label>'
      + '<label class="wide">备注<textarea name="note"></textarea></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">预约</button></div></form></div>';
    h += '<div class="hosp-card"><h3>待诊（' + upcoming.length + "）</h3>";
    if (!upcoming.length) h += '<div class="hosp-empty">没有待诊预约。</div>';
    for (const a of upcoming) h += row(a, true);
    h += "</div>";
    h += '<div class="hosp-card"><h3>历史（' + history.length + "）</h3>";
    if (!history.length) h += '<div class="hosp-empty">暂无历史预约。</div>';
    for (const a of history) h += row(a, false);
    h += "</div></div>";
    return h;
  }

  /* ---- 药物 · 提醒（含依从性） ---- */
  async function dataMedications() {
    const o = needOwner();
    const [meds, reminders, adherence] = await Promise.all([
      api("GET", "/v1/health/medications" + qs({ owner_entity_id: o, limit: 100 })),
      api("GET", "/v1/health/medications/reminders" + qs({ owner_entity_id: o, status: "ACTIVE", limit: 50 })),
      api("GET", "/v1/health/medications/adherence" + qs({ owner_entity_id: o, status: "ACTIVE", days: 30 }))
        .catch(() => ({ items: [], average_rate: null })),
    ]);
    return { meds, reminders, adherence };
  }
  function adherenceBadge(rate) {
    if (rate === null || rate === undefined) return badge("依从性 —", "");
    const pct = Math.round(rate * 100);
    const kind = pct >= 90 ? "ok" : pct >= 70 ? "warn" : "danger";
    return badge("依从性 " + pct + "%", kind);
  }
  function htmlMedications(ctx) {
    const meds = ctx.meds.items.filter(m => medFilter === "" || m.status === medFilter);
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><div class="hosp-chips">'
      + '<button class="hosp-chip' + (medFilter === "ACTIVE" ? " active" : "") + '" data-act="med-filter" data-f="ACTIVE">在用</button>'
      + '<button class="hosp-chip' + (medFilter === "" ? " active" : "") + '" data-act="med-filter" data-f="">全部</button>'
      + '</div></div>';
    h += '<div class="hosp-card"><h3>登记用药</h3><form data-form="med"><div class="hosp-form">'
      + '<label>药名<input name="name" required placeholder="奥美拉唑"/></label>'
      + '<label>剂量<input name="dosage" placeholder="20mg"/></label>'
      + '<label>频次<input name="frequency" list="freqList" placeholder="每日一次 / BID"/></label>'
      + '<datalist id="freqList"><option value="每日一次"><option value="每日两次"><option value="每日三次"><option value="QD"><option value="BID"><option value="TID"><option value="QID"></datalist>'
      + '<label>途径<input name="route" placeholder="口服"/></label>'
      + '<label>开始日期<input type="date" name="started_on" value="' + todayStr() + '"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">登记</button></div></form></div>';
    h += '<div class="hosp-card"><h3>用药提醒（ACTIVE）</h3>';
    if (!ctx.reminders.items.length) h += '<div class="hosp-empty">暂无在用药物。</div>';
    for (const r of ctx.reminders.items) {
      h += '<div class="hosp-row"><span class="grow"><b>' + esc(r.name) + "</b> " + esc([r.dosage, r.frequency, r.route].filter(Boolean).join(" · "))
        + '<div class="meta">' + (r.schedule.length ? "排期：" + r.schedule.join(" / ") : "频次无法解析，无排期")
        + (r.next_dose ? " · 下次：" + (r.next_dose.today ? "今天 " : "明天 ") + r.next_dose.time : "")
        + (r.days_remaining !== null && r.days_remaining !== undefined ? " · 剩余 " + r.days_remaining + " 天" : "") + "</div></span>";
      const taken = r.today_doses.filter(d => d.outcome === "TAKEN").length;
      if (r.today_doses.length) {
        h += '<span class="meta">今日：' + r.today_doses.map(d => {
          const o = DOSE_OUTCOMES[d.outcome] || [d.outcome, ""];
          return badge(o[0], o[1]);
        }).join(" ") + "（" + taken + "/" + r.today_doses.length + "）</span>";
      }
      h += '<span class="hosp-actions">'
        + '<button class="hosp-btn" data-act="dose" data-id="' + esc(r.medication_id) + '" data-outcome="TAKEN">已服</button>'
        + '<button class="hosp-btn" data-act="dose" data-id="' + esc(r.medication_id) + '" data-outcome="SKIPPED">跳过</button>'
        + "</span></div>";
    }
    h += "</div>";
    const adhByMed = {};
    for (const a of (ctx.adherence.items || [])) adhByMed[String(a.medication_id)] = a.adherence_rate;
    h += '<div class="hosp-card"><h3>药物清单（' + meds.length + "）"
      + (ctx.adherence.average_rate !== null && ctx.adherence.average_rate !== undefined
          ? ' <span class="hosp-note">平均依从性 ' + Math.round(ctx.adherence.average_rate * 100) + "%（近 30 天）</span>" : "")
      + "</h3>";
    if (!meds.length) h += '<div class="hosp-empty">暂无药物。</div>';
    for (const m of meds) {
      const st = MED_STATUS[m.status] || [m.status, ""];
      const fromRx = String(m.source_ref || "").startsWith("prescription:");
      h += '<div class="hosp-row"><span class="grow"><b>' + esc(m.name) + "</b> " + esc([m.dosage, m.frequency, m.route].filter(Boolean).join(" · "))
        + (fromRx ? " " + badge("处方", "info") : "")
        + '<div class="meta">开始 ' + esc(m.started_on || "—") + (m.ended_on ? " · 结束 " + esc(m.ended_on) : "") + "</div></span>"
        + (m.status === "ACTIVE" ? adherenceBadge(adhByMed[String(m.id)]) : "")
        + badge(st[0], st[1]);
      h += '<span class="hosp-actions">';
      if (m.status === "ACTIVE") h += '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="PAUSED">暂停</button>';
      if (m.status === "PAUSED") h += '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="ACTIVE">恢复</button>';
      if (m.status === "ACTIVE" || m.status === "PAUSED") {
        h += '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="COMPLETED">完成</button>'
          + '<button class="hosp-btn" data-act="med-status" data-id="' + esc(m.id) + '" data-status="DISCONTINUED">停用</button>';
      }
      h += "</span></div>";
    }
    h += "</div>";
    h += '<div class="hosp-card"><h3>药费估算</h3><form data-form="cost"><div class="hosp-form">'
      + '<label>药物<select name="medication_id"><option value="">（手动频次）</option>'
      + ctx.meds.items.filter(m => m.status === "ACTIVE").map(m => '<option value="' + esc(m.id) + '">' + esc(m.name) + (m.frequency ? "（" + esc(m.frequency) + "）" : "") + "</option>").join("")
      + "</select></label>"
      + '<label>频次（覆盖）<input name="frequency" placeholder="留空用药物频次"/></label>'
      + '<label>单次价格（元）<input name="price" type="number" step="0.01" min="0" required placeholder="1.50"/></label>'
      + '<label>天数<input name="days" type="number" min="1" value="14" required/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">估算</button><span class="hosp-note" id="costOut"></span></div></form></div>';
    h += "</div>";
    return h;
  }

  /* ---- 体征（含异常预警） ---- */
  async function dataVitals() {
    const o = needOwner();
    const [vitals, alerts] = await Promise.all([
      api("GET", "/v1/health/vitals" + qs({ owner_entity_id: o, metric: vitalFilter, limit: 50 })),
      api("GET", "/v1/health/vitals/alerts" + qs({ owner_entity_id: o, days: 7 }))
        .catch(() => ({ items: [], critical_count: 0, warn_count: 0 })),
    ]);
    return { vitals, alerts };
  }
  function sparkSvg(points) {
    if (points.length < 2) return "";
    const min = Math.min(...points), max = Math.max(...points);
    const span = max - min || 1;
    const pts = points.map((v, i) => {
      const x = (i / (points.length - 1)) * 100;
      const y = 22 - ((v - min) / span) * 20;
      return x.toFixed(1) + "," + y.toFixed(1);
    }).join(" ");
    return '<svg class="hosp-spark" width="100%" height="28" viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden="true">'
      + '<polyline points="' + pts + '" fill="none" stroke="currentColor" stroke-width="1.2" style="color:var(--t-accent)"/></svg>';
  }
  function htmlVitals(ctx) {
    const data = ctx.vitals;
    const alerts = ctx.alerts || { items: [], critical_count: 0, warn_count: 0 };
    let h = '<div class="hosp-view">';
    if (alerts.items.length) {
      const crit = alerts.critical_count > 0;
      h += '<div class="hosp-card" style="border-color:' + (crit ? "var(--t-risk)" : "var(--t-warn)") + '"><h3>'
        + (crit ? "⚠ 体征预警（危重 " + alerts.critical_count + " 项）" : "⚠ 体征预警（注意 " + alerts.warn_count + " 项）") + "</h3>";
      for (const a of alerts.items) {
        const hasCrit = a.alerts.some(x => x.level === "CRITICAL");
        h += '<div class="hosp-row"><span class="grow">' + badge(a.label || VITAL_LABEL[a.metric] || a.metric, hasCrit ? "danger" : "warn")
          + ' <b style="font-family:var(--mono)">' + esc(a.display) + "</b> "
          + esc(a.alerts.map(x => x.message).join("；"))
          + '</span><span class="meta">' + esc(fmtDT(a.measured_on)) + "</span></div>";
      }
      h += '<div class="hosp-note">近 7 天异常读数；阈值仅供参考，持续异常请就医。</div></div>';
    }
    h += '<div class="hosp-card"><h3>记体征</h3><form data-form="vital"><div class="hosp-form">'
      + '<label>指标<select name="metric" id="vitalMetric">' + VITAL_METRICS.map(m => '<option value="' + m[0] + '">' + m[1] + "（" + m[2] + "）</option>").join("") + "</select></label>"
      + '<label>数值<input name="value" type="number" step="any" required placeholder="如 36.8"/></label>'
      + '<label>舒张压（血压用）<input name="secondary_value" type="number" step="any" placeholder="如 80"/></label>'
      + '<label>测量时间<input type="datetime-local" name="measured_on" value="' + nowLocalInput() + '"/></label>'
      + '<label class="wide">备注<input name="note" placeholder="晨起自测…"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">记录</button>'
      + '<span class="hosp-note">血压需填两个值；录入即评估预警；体征入只追加台账（体征标记）。</span></div></form></div>';
    const metrics = [...new Set(data.items.map(i => i.metric))];
    if (metrics.length > 1) {
      h += '<div class="hosp-card"><div class="hosp-chips">'
        + '<button class="hosp-chip' + (vitalFilter === "" ? " active" : "") + '" data-act="vital-filter" data-m="">全部</button>'
        + metrics.map(m => '<button class="hosp-chip' + (vitalFilter === m ? " active" : "") + '" data-act="vital-filter" data-m="' + esc(m) + '">' + esc(VITAL_LABEL[m] || m) + "</button>").join("")
        + "</div></div>";
    }
    const alertByVital = {};
    for (const a of alerts.items) {
      if (a.vital_id) alertByVital[String(a.vital_id)] = a.alerts.some(x => x.level === "CRITICAL") ? "danger" : "warn";
    }
    h += '<div class="hosp-card"><h3>体征记录（' + data.count + "）</h3>";
    if (!data.items.length) h += '<div class="hosp-empty">暂无体征记录。</div>';
    for (const it of data.items) {
      const ab = alertByVital[String(it.id)];
      h += '<div class="hosp-row"' + (ab ? ' style="border-left:3px solid ' + (ab === "danger" ? "var(--t-risk)" : "var(--t-warn)") + ';padding-left:8px"' : "") + '><span class="grow">'
        + badge(it.label || VITAL_LABEL[it.metric] || it.metric, ab || "accent")
        + ' <b style="font-family:var(--mono)">' + esc(it.display) + "</b>"
        + (it.note ? '<span class="meta"> · ' + esc(it.note) + "</span>" : "")
        + '<div class="meta">' + esc(fmtDT(it.measured_on)) + "</div></span></div>";
    }
    const trendMetric = vitalFilter || (data.items.length && data.items[0].metric);
    const numeric = data.items.filter(i => {
      if (!trendMetric || i.metric !== trendMetric) return false;
      return i.value !== null && i.value !== undefined;
    });
    if (numeric.length >= 2) {
      const points = numeric.slice().reverse().map(i => i.value);
      h += '<div class="hosp-card"><h3>趋势 · ' + esc(VITAL_LABEL[trendMetric] || trendMetric) + "（最近 " + points.length + " 次）</h3>" + sparkSvg(points) + "</div>";
    }
    h += "</div></div>";
    return h;
  }

  /* ---- 就诊流程（挂号→分诊→就诊→开方→取药→复查→关闭） ---- */
  async function dataVisits() {
    const o = needOwner();
    return api("GET", "/v1/health/visits" + qs({ owner_entity_id: o, limit: 50 }));
  }
  function rxItemRow() {
    return '<div class="hosp-row rx-item" style="padding:4px 0">'
      + '<input name="rx_name" placeholder="药名" style="flex:2;min-width:90px"/>'
      + '<input name="rx_dosage" placeholder="剂量" style="flex:1;min-width:60px"/>'
      + '<input name="rx_frequency" placeholder="频次" style="flex:1;min-width:60px"/>'
      + '<input name="rx_quantity" type="number" min="1" value="1" style="width:64px"/>'
      + "</div>";
  }
  function htmlVisits(data) {
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><h3>挂号 · 新建就诊 <span class="hosp-note">（新建即 REGISTERED，随后按阶段推进）</span></h3>'
      + '<form data-form="visit"><div class="hosp-form">'
      + '<label>就诊日期<input type="date" name="visited_on" value="' + todayStr() + '"/></label>'
      + '<label>机构<input name="institution" placeholder="联合医院"/></label>'
      + '<label>科室<input name="department"/></label>'
      + '<label>医生<input name="doctor"/></label>'
      + '<label class="wide">主诉<input name="complaint" placeholder="反酸、上腹痛三天"/></label>'
      + '<label>总费用（元）<input name="total" type="number" step="0.01" min="0" placeholder="0"/></label>'
      + '<label>医保报销（元）<input name="reimbursed" type="number" step="0.01" min="0" placeholder="0"/></label>'
      + '<label>自付（元）<input name="self_pay" type="number" step="0.01" min="0" placeholder="0"/></label>'
      + '<label class="wide">备注<input name="note"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">挂号</button></div></form></div>';
    h += '<div class="hosp-card"><h3>就诊流程（' + data.count + "）</h3>";
    if (!data.items.length) h += '<div class="hosp-empty">暂无就诊。点上方「挂号」开始一段就医链。</div>';
    for (const v of data.items) {
      const stage = v.visit_status || "REGISTERED";
      const stageIdx = VISIT_STAGES.findIndex((s) => s[0] === stage);
      h += '<div class="hosp-row"><span class="grow"><b>' + esc(v.visited_on) + "</b> "
        + esc([v.institution, v.department, v.doctor].filter(Boolean).join(" · ") || "—")
        + (v.diagnosis ? '<div class="meta">诊断：' + esc(v.diagnosis) + "</div>" : "")
        + (v.triage_note ? '<div class="meta">分诊：' + esc(v.triage_note) + "</div>" : "")
        + (stage === "FOLLOWUP_DUE" && v.followup_on ? '<div class="meta">复查日：' + esc(v.followup_on) + (v.followup_note ? " · " + esc(v.followup_note) : "") + "</div>" : "")
        + (v.total_cost_cents ? '<div class="meta">费用 ' + esc(yuan(v.total_cost_cents)) + "（自付 " + esc(yuan(v.self_pay_cents)) + "）</div>" : "")
        + '</span>'
        + '<span class="hosp-note">' + VISIT_STAGES.map((s, i) =>
            '<span style="opacity:' + (i <= stageIdx ? "1" : ".3") + (i === stageIdx ? ";font-weight:700" : "") + '">' + esc(s[1]) + "</span>"
          ).join('<span style="opacity:.3">→</span>') + "</span>"
        + '<span class="hosp-badge ' + (VISIT_STAGE_KIND[stage] || "") + '">' + esc(VISIT_STAGE_LABEL[stage] || stage) + "</span>"
        + '<button class="hosp-btn" data-act="visit-journey" data-id="' + esc(v.id) + '" data-target="vj-' + esc(v.id) + '">就医链</button></div>';
      const actions = VISIT_ACTIONS[stage] || [];
      h += '<div class="hosp-formrow" style="margin-top:2px">';
      {
        h += '<button class="hosp-btn" data-act="toggle" data-target="ve-' + esc(v.id) + '">费用 / 备注</button>';
        h += '<form class="hosp-form" data-form="visit-edit" data-id="' + esc(v.id) + '" id="ve-' + esc(v.id) + '" hidden style="margin:4px 0 8px;width:100%">'
          + '<label>就诊日期<input type="date" name="visited_on" value="' + esc(v.visited_on) + '"/></label>'
          + '<label>机构<input name="institution" value="' + esc(v.institution || "") + '"/></label>'
          + '<label>科室<input name="department" value="' + esc(v.department || "") + '"/></label>'
          + '<label>医生<input name="doctor" value="' + esc(v.doctor || "") + '"/></label>'
          + '<label class="wide">主诉<input name="complaint" value="' + esc(v.complaint || "") + '"/></label>'
          + '<label class="wide">诊断<input name="diagnosis" value="' + esc(v.diagnosis || "") + '"/></label>'
          + '<label class="wide">治疗方案<textarea name="treatment_plan">' + esc(v.treatment_plan || "") + "</textarea></label>"
          + '<label>总费用（元）<input name="total" type="number" step="0.01" value="' + (v.total_cost_cents / 100) + '"/></label>'
          + '<label>医保报销（元）<input name="reimbursed" type="number" step="0.01" value="' + (v.reimbursed_cents / 100) + '"/></label>'
          + '<label>自付（元）<input name="self_pay" type="number" step="0.01" value="' + (v.self_pay_cents / 100) + '"/></label>'
          + '<label class="wide">备注<input name="note" value="' + esc(v.note || "") + '"/></label>'
          + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">保存</button></div></form>';
      }
      if (actions.length) {
        for (const [act, label] of actions) {
          if (act === "dispense" || act === "close") {
            h += '<button class="hosp-btn' + (act === "dispense" ? " primary" : "") + '" data-act="visit-act" data-id="' + esc(v.id) + '" data-vact="' + act + '">' + label + "</button>";
          } else {
            h += '<button class="hosp-btn" data-act="toggle" data-target="va-' + esc(v.id) + "-" + act + '">' + label + "</button>";
          }
        }
      }
      h += "</div>";
      if (actions.length) {
        if (actions.some((a) => a[0] === "triage")) {
          h += '<form class="hosp-form" data-form="visit-triage" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-triage" hidden style="margin:4px 0 8px">'
            + '<label class="wide">分诊记录（症状 / 初步评估 / 实测体征）<textarea name="note"></textarea></label>'
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">确认分诊</button></div></form>';
        }
        if (actions.some((a) => a[0] === "consult")) {
          h += '<form class="hosp-form" data-form="visit-consult" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-consult" hidden style="margin:4px 0 8px">'
            + '<label>主诉<input name="complaint" value="' + esc(v.complaint || "") + '"/></label>'
            + '<label>诊断<input name="diagnosis" value="' + esc(v.diagnosis || "") + '"/></label>'
            + '<label class="wide">治疗方案<textarea name="treatment_plan">' + esc(v.treatment_plan || "") + "</textarea></label>"
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">确认就诊</button></div></form>';
        }
        if (actions.some((a) => a[0] === "prescribe")) {
          h += '<form class="hosp-form" data-form="visit-prescribe" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-prescribe" hidden style="margin:4px 0 8px">'
            + '<label>诊断<input name="diagnosis" value="' + esc(v.diagnosis || "") + '"/></label>'
            + '<div class="wide" style="grid-column:1/-1">'
            + '<div class="hosp-note" style="margin-bottom:4px">处方明细（药名 / 剂量 / 频次 / 数量）</div>'
            + '<div id="rxItems-' + esc(v.id) + '">' + rxItemRow() + "</div>"
            + '<button class="hosp-btn" type="button" data-act="rx-add-item" data-target="rxItems-' + esc(v.id) + '" style="margin-top:6px">＋ 添加药品</button>'
            + "</div>"
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">开方</button>'
            + '<span class="hosp-note">开方后进入「待取药」。</span></div></form>';
        }
        if (actions.some((a) => a[0] === "followup")) {
          h += '<form class="hosp-form" data-form="visit-followup" data-id="' + esc(v.id) + '" id="va-' + esc(v.id) + '-followup" hidden style="margin:4px 0 8px">'
            + '<label>复查日期<input type="date" name="followup_on" value="' + todayStr() + '"/></label>'
            + '<label class="wide">医嘱<input name="note" placeholder="四周后复查胃镜"/></label>'
            + '<div class="hosp-formrow" style="grid-column:1/-1"><button class="hosp-btn primary" type="submit">安排复查</button></div></form>';
        }
      }
      h += '<div class="hosp-detail" id="vj-' + esc(v.id) + '" hidden></div>';
    }
    h += "</div></div>";
    return h;
  }

  /* ---- 评估 · 医保 ---- */
  function htmlTools() {
    let h = '<div class="hosp-view">';
    h += '<div class="hosp-card"><h3>病情分级评估</h3><form data-form="cond"><div class="hosp-form">'
      + '<label class="wide">病症<input name="condition" required placeholder="慢性胃炎"/></label>'
      + '<label>当前分级<select name="current_severity">' + SEVERITIES.map(s => '<option value="' + s + '">' + SEVERITY_LABELS[s] + " " + s + "</option>").join("") + "</select></label>"
      + '<label>拟评分级<select name="proposed_severity">' + SEVERITIES.map(s => '<option value="' + s + '">' + SEVERITY_LABELS[s] + " " + s + "</option>").join("") + "</select></label>"
      + '<label class="wide">备注<input name="note"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">评估</button>'
      + '<span class="hosp-note">恶化仅允许相邻档（跳档 409）；结果落 FOLLOWUP 台账。<span id="condOut"></span></span></div></form></div>';
    h += '<div class="hosp-card"><h3>医保报销测算</h3><form data-form="ins"><div class="hosp-form">'
      + '<label>总费用（元）<input name="total" type="number" step="0.01" min="0" required placeholder="300"/></label>'
      + '<label>报销比例（%）<input name="ratio" type="number" step="1" min="0" max="100" value="70" required/></label>'
      + '<label>起付线（元）<input name="deductible" type="number" step="0.01" min="0" value="0"/></label>'
      + '<label>年度封顶（元）<input name="cap" type="number" step="0.01" min="0" placeholder="可选"/></label>'
      + '<label>年度已用（元）<input name="used" type="number" step="0.01" min="0" value="0"/></label>'
      + '</div><div class="hosp-formrow"><button class="hosp-btn primary" type="submit">测算</button>'
      + '<span class="hosp-note" id="insOut"></span></div></form></div>';
    h += "</div>";
    return h;
  }

  /* ---- 视图调度 ---- */
  const VIEWS = {
    overview: { label: "总览", fetch: dataOverview, html: htmlOverview },
    profile: { label: "健康档案", fetch: dataProfile, html: htmlProfile },
    records: { label: "健康记录", fetch: dataRecords, html: htmlRecords },
    appointments: { label: "预约", fetch: dataAppointments, html: htmlAppointments },
    medications: { label: "药物 · 提醒", fetch: dataMedications, html: htmlMedications },
    vitals: { label: "体征", fetch: dataVitals, html: htmlVitals },
    visits: { label: "就诊流程", fetch: dataVisits, html: htmlVisits },
    tools: { label: "评估 · 医保", fetch: null, html: htmlTools },
  };

  async function renderView(force) {
    const v = VIEWS[view];
    if (!root) return;
    const host = root.querySelector("#hospView");
    if (!host) return;
    const cached = cache[view];
    if (!force && cached && Date.now() - cached.ts < TTL) {
      host.innerHTML = cached.html;
      return;
    }
    host.innerHTML = '<div class="hosp-empty">加载中…</div>';
    const vKey = view;
    try {
      const data = v.fetch ? await v.fetch() : null;
      const html = v.html(data);
      cache[vKey] = { ts: Date.now(), html };
      /* 异步返回时用户可能已切走子页：只回写仍然可见的视图 */
      if (view === vKey && root.querySelector("#hospView")) {
        root.querySelector("#hospView").innerHTML = html;
      }
    } catch (err) {
      if (view === vKey && host.isConnected) {
        host.innerHTML = '<div class="hosp-card"><span class="hosp-err">' + esc(String(err && err.message || err)) + "</span></div>";
      }
    }
  }

  function setView(next) {
    view = next;
    renderSubnav();
    renderView(false);
  }

  function renderSubnav() {
    const nav = root.querySelector("#hospSubnav");
    if (!nav) return;
    nav.innerHTML = Object.entries(VIEWS).map(([id, v]) =>
      '<button class="' + (view === id ? "active" : "") + '" data-act="goto" data-view="' + id + '">' + esc(v.label) + "</button>"
    ).join("");
  }

  /* ---- 事件 ---- */
  function onClick(e) {
    const btn = e.target.closest("[data-act]");
    if (!btn || !root.contains(btn)) return;
    const act = btn.dataset.act;
    if (act === "goto") { setView(btn.dataset.view); return; }
    if (act === "refresh") { invalidate(); renderView(true); return; }
    if (act === "toggle") {
      const el = root.querySelector("#" + btn.dataset.target);
      if (el) el.hidden = !el.hidden;
      return;
    }
    if (act === "rec-filter") { recordTypeFilter = btn.dataset.type; invalidate("records"); renderView(true); return; }
    if (act === "med-filter") { medFilter = btn.dataset.f; invalidate("medications"); renderView(true); return; }
    if (act === "vital-filter") { vitalFilter = btn.dataset.m; invalidate("vitals"); renderView(true); return; }
    if (act === "appt-status") { void run(api("PATCH", "/v1/health/appointments/" + btn.dataset.id, { status: btn.dataset.status }), "预约状态已更新"); return; }
    if (act === "med-status") { void run(api("PATCH", "/v1/health/medications/" + btn.dataset.id, { status: btn.dataset.status }), "用药状态已更新"); return; }
    if (act === "dose") {
      void run(api("POST", "/v1/health/medications/" + btn.dataset.id + "/doses",
        { outcome: btn.dataset.outcome, taken_at: nowIso() }), "服药记录已写入");
      return;
    }
    if (act === "visit-act") {
      const id = btn.dataset.id;
      if (btn.dataset.vact === "dispense") {
        void run(api("POST", "/v1/health/visits/" + id + "/dispense"), "已取药：处方转为在用药物，提醒/依从性已生效");
      } else if (btn.dataset.vact === "close") {
        void run(api("POST", "/v1/health/visits/" + id + "/close"), "就诊已关闭");
      }
      return;
    }
    if (act === "visit-journey") { void loadJourney(btn.dataset.id, btn.dataset.target); return; }
    if (act === "rx-add-item") {
      const host = root.querySelector("#" + btn.dataset.target);
      if (host) host.insertAdjacentHTML("beforeend", rxItemRow());
      return;
    }
  }

  async function loadJourney(id, targetId) {
    const el = root.querySelector("#" + targetId);
    if (!el) return;
    el.hidden = false;
    el.textContent = "就医链加载中…";
    try {
      const j = await api("GET", "/v1/health/visits/" + encodeURIComponent(id) + "/journey");
      const rxText = j.prescriptions.length
        ? j.prescriptions.map((rx) => {
            const st = rx.status === "ACTIVE" ? "待取药" : rx.status === "DISPENSED" ? "已取药" : "已作废";
            const items = rx.items.map((i) => esc(i.name) + (i.dosage ? " " + esc(i.dosage) : "") + (i.dispensed ? " ✓" : "")).join("、");
            return esc(st) + "：" + items;
          }).join("；")
        : "无处方";
      const tl = j.timeline.length
        ? j.timeline.map((e) => esc(e.action) + " " + esc(fmtDT(e.created_at))).join(" → ")
        : "（无审计记录）";
      el.innerHTML = "<b>处方</b>：" + rxText + "<br><b>时间线</b>：" + tl;
    } catch (err) {
      el.innerHTML = '<span class="hosp-err">' + esc(String(err && err.message || err)) + "</span>";
    }
  }

  async function run(promise, okMsg) {
    try {
      await promise;
      invalidate();
      say(okMsg || "已保存");
      await renderView(true);
    } catch (err) {
      say(String(err && err.message || err), true);
    }
  }

  function formValues(form) {
    const out = {};
    new FormData(form).forEach((v, k) => {
      const s = String(v).trim();
      if (s !== "") out[k] = s;
    });
    return out;
  }
  function splitList(s) {
    return String(s || "").split(/[,，、;；]/).map(x => x.trim()).filter(Boolean);
  }

  async function onSubmit(e) {
    const form = e.target.closest("form[data-form]");
    if (!form || !root.contains(form)) return;
    e.preventDefault();
    const kind = form.dataset.form;
    const vals = formValues(form);
    try {
      if (kind === "profile") {
        const owner_id = needOwner();
        const checkup_reports = String(vals.checkup_reports || "").split("\\n")
          .map((line) => line.trim()).filter(Boolean)
          .map((line) => {
            const [date, institution, summary] = line.split("|").map((x) => (x || "").trim());
            return { date: date || null, institution: institution || null, summary: summary || line };
          });
        const body = {
          owner_entity_id: owner_id,
          blood_type: vals.blood_type || null,
          chronic_conditions: splitList(vals.chronic_conditions),
          known_allergies: splitList(vals.known_allergies),
          family_history: splitList(vals.family_history),
          surgical_history: splitList(vals.surgical_history),
          checkup_reports: checkup_reports,
          primary_institution: vals.primary_institution || null,
          primary_doctor: vals.primary_doctor || null,
          emergency_contact_name: vals.emergency_contact_name || null,
          emergency_contact_phone: vals.emergency_contact_phone || null,
          notes: vals.notes || null,
        };
        await run(api("PUT", "/v1/health/profile", body), "健康档案已保存");
      } else if (kind === "record") {
        vals.owner_entity_id = needOwner();
        await run(api("POST", "/v1/health/records", vals), "健康记录已录入");
      } else if (kind === "appt") {
        vals.owner_entity_id = needOwner();
        vals.appointment_at = localToIso(vals.appointment_at);
        await run(api("POST", "/v1/health/appointments", vals), "预约已创建");
      } else if (kind === "appt-edit") {
        const id = form.dataset.id;
        if (vals.appointment_at) vals.appointment_at = localToIso(vals.appointment_at);
        await run(api("PATCH", "/v1/health/appointments/" + id, vals), "预约已更新");
      } else if (kind === "med") {
        vals.owner_entity_id = needOwner();
        await run(api("POST", "/v1/health/medications", vals), "用药已登记");
      } else if (kind === "vital") {
        vals.owner_entity_id = needOwner();
        if (vals.value !== undefined) vals.value = Number(vals.value);
        if (vals.secondary_value !== undefined) vals.secondary_value = Number(vals.secondary_value);
        if (vals.measured_on) vals.measured_on = localToIso(vals.measured_on);
        await run(api("POST", "/v1/health/vitals", vals), "体征已记录");
      } else if (kind === "visit") {
        vals.owner_entity_id = needOwner();
        const body = {
          owner_entity_id: vals.owner_entity_id,
          visited_on: vals.visited_on || null,
          institution: vals.institution || null, department: vals.department || null,
          doctor: vals.doctor || null, complaint: vals.complaint || null,
          diagnosis: vals.diagnosis || null, treatment_plan: vals.treatment_plan || null,
          total_cost_cents: Math.round(Number(vals.total || 0) * 100),
          reimbursed_cents: Math.round(Number(vals.reimbursed || 0) * 100),
          self_pay_cents: Math.round(Number(vals.self_pay || 0) * 100),
          note: vals.note || null,
        };
        await run(api("POST", "/v1/health/visits", body), "就诊已登记");
      } else if (kind === "visit-edit") {
        const id = form.dataset.id;
        const body = {};
        if (vals.visited_on) body.visited_on = vals.visited_on;
        for (const k of ["institution", "department", "doctor", "complaint", "diagnosis", "treatment_plan", "note"]) {
          if (vals[k] !== undefined) body[k] = vals[k];
        }
        for (const [src, dst] of [["total", "total_cost_cents"], ["reimbursed", "reimbursed_cents"], ["self_pay", "self_pay_cents"]]) {
          if (vals[src] !== undefined) body[dst] = Math.round(Number(vals[src]) * 100);
        }
        await run(api("PATCH", "/v1/health/visits/" + id, body), "就诊已更新");
      } else if (kind === "visit-triage") {
        await run(api("POST", "/v1/health/visits/" + form.dataset.id + "/triage",
          { note: vals.note || null }), "已分诊");
      } else if (kind === "visit-consult") {
        await run(api("POST", "/v1/health/visits/" + form.dataset.id + "/consult",
          { complaint: vals.complaint || null, diagnosis: vals.diagnosis || null, treatment_plan: vals.treatment_plan || null }),
          "就诊已记录");
      } else if (kind === "visit-prescribe") {
        const id = form.dataset.id;
        const items = [];
        form.querySelectorAll(".rx-item").forEach((row) => {
          const get = (n) => {
            const el = row.querySelector('[name="rx_' + n + '"]');
            return el ? el.value.trim() : "";
          };
          const name = get("name");
          if (!name) return;
          items.push({
            name: name,
            dosage: get("dosage") || null,
            frequency: get("frequency") || null,
            quantity: Math.max(Number(get("quantity") || 1), 1),
          });
        });
        if (!items.length) { say("请至少填写一种药品", true); return; }
        const body = { items: items };
        const dg = form.querySelector('[name="diagnosis"]');
        if (dg && dg.value.trim()) body.diagnosis = dg.value.trim();
        await run(api("POST", "/v1/health/visits/" + id + "/prescribe", body), "已开方：进入待取药");
      } else if (kind === "visit-followup") {
        const body = { note: vals.note || null };
        if (vals.followup_on) body.followup_on = vals.followup_on;
        await run(api("POST", "/v1/health/visits/" + form.dataset.id + "/followup", body), "复查已安排");
      } else if (kind === "cond") {
        vals.owner_entity_id = needOwner();
        const res = await api("POST", "/v1/health/conditions/assess", vals);
        const map = { DETERIORATED: "恶化（相邻档）", IMPROVED: "好转", UNCHANGED: "持平" };
        const out = root.querySelector("#condOut");
        if (out) out.textContent = " → " + (map[res.transition] || res.transition) + " · 台账记录 " + String(res.record_id).slice(0, 8) + "…";
        invalidate();
        say("评估已落 FOLLOWUP 台账");
      } else if (kind === "cost") {
        const body = { price_per_dose_cents: Math.round(Number(vals.price || 0) * 100), days: Number(vals.days || 1) };
        if (vals.medication_id) body.medication_id = vals.medication_id;
        if (vals.frequency) body.frequency = vals.frequency;
        const res = await api("POST", "/v1/health/medications/cost-estimates", body);
        const out = root.querySelector("#costOut");
        if (out) out.textContent = " → 共 " + res.total_doses + " 次 · " + yuan(res.total_cost_cents);
        say("估算完成");
      } else if (kind === "ins") {
        const body = {
          total_cost_cents: Math.round(Number(vals.total || 0) * 100),
          coverage_ratio: Number(vals.ratio || 0) / 100,
          deductible_cents: Math.round(Number(vals.deductible || 0) * 100),
          used_cap_cents: Math.round(Number(vals.used || 0) * 100),
        };
        if (vals.cap) body.cap_cents = Math.round(Number(vals.cap) * 100);
        const res = await api("POST", "/v1/health/insurance/assess", body);
        const out = root.querySelector("#insOut");
        if (out) out.textContent = " → 可报 " + yuan(res.reimbursable_cents) + " · 自付 " + yuan(res.out_of_pocket_cents)
          + (res.remaining_cap_cents !== null && res.remaining_cap_cents !== undefined ? " · 封顶剩余 " + yuan(res.remaining_cap_cents) : "");
        say("测算完成");
      }
    } catch (err) {
      say(String(err && err.message || err), true);
    }
  }

  /* ---- 生命周期 ---- */
  function open() {
    if (!root) root = document.getElementById("hospital-module");
    if (!root) return;
    if (!opened) {
      opened = true;
      root.addEventListener("click", onClick);
      root.addEventListener("submit", onSubmit);
      root.innerHTML = '<div class="hosp-view">'
        + '<div class="hosp-subnav" id="hospSubnav" role="tablist"></div>'
        + '<div class="hosp-formrow" style="margin-top:0"><button class="hosp-btn" data-act="refresh">刷新当前页</button>'
        + '<span class="hosp-note" id="hospNotice" role="status" aria-live="polite"></span></div>'
        + '<div id="hospView"></div></div>';
      renderSubnav();
    }
    renderView(false);
  }
  function onToolbarSave() {
    for (const k of Object.keys(cache)) delete cache[k];
    if (root && root.closest(".panel") && root.closest(".panel").classList.contains("show")) {
      renderView(true);
    }
  }
  return { open, onToolbarSave, ensureMounted: open, setView };
})();
