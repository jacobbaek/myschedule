"use strict";

const $ = (selector) => document.querySelector(selector);
const colors = { blue: "#4f6ef7", purple: "#9561de", green: "#209c81", orange: "#e78b36", pink: "#db6392", slate: "#64748b" };
const weekdays = ["월", "화", "수", "목", "금", "토", "일"];
const hourHeight = 64;
const form = $("#event-form");
const dialog = $("#event-dialog");
let selectedDate = new Date();
let events = [];
let editingId = null;
let loading = false;
let saving = false;
let loadController = null;

function dateKey(date) {
  return `${String(date.getFullYear()).padStart(4, "0")}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function addDays(date, days) {
  const result = new Date(date);
  result.setDate(result.getDate() + days);
  return result;
}

function weekStart() {
  const start = new Date(selectedDate);
  start.setHours(0, 0, 0, 0);
  return addDays(start, -((start.getDay() + 6) % 7));
}

function minutes(value) {
  const [hours, mins] = value.split(":").map(Number);
  return hours * 60 + mins;
}

function timeText(value) {
  return `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (response.status === 204) return null;
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "요청을 처리하지 못했습니다.");
  return data;
}

function showStatus(message) {
  $("#status").textContent = message;
  $("#status").hidden = !message;
}

function renderCalendar() {
  const start = weekStart();
  const end = addDays(start, 6);
  const sameMonth = start.getFullYear() === end.getFullYear() && start.getMonth() === end.getMonth();
  const endLabel = sameMonth
    ? `${end.getDate()}일`
    : `${start.getFullYear() === end.getFullYear() ? "" : `${end.getFullYear()}년 `}${end.getMonth() + 1}월 ${end.getDate()}일`;
  $("#week-title").textContent = `${start.getFullYear()}년 ${start.getMonth() + 1}월 ${start.getDate()}일 – ${endLabel}`;
  $("#jump-date").value = dateKey(selectedDate);
  $("#day-headings").replaceChildren(element("div", "time-heading", "TIME"));
  $("#day-columns").replaceChildren();
  $("#time-axis").replaceChildren();
  const today = dateKey(new Date());
  for (let hour = 0; hour < 24; hour++) {
    const label = element("div", "time-label", `${String(hour).padStart(2, "0")}:00`);
    label.style.top = `${hour * hourHeight}px`;
    $("#time-axis").append(label);
  }
  for (let index = 0; index < 7; index++) {
    const date = addDays(start, index);
    const key = dateKey(date);
    const heading = element("button", `day-heading${key === today ? " today" : ""}${index > 4 ? " weekend" : ""}`);
    heading.type = "button";
    heading.setAttribute("aria-label", `${key} ${weekdays[index]}요일 일정 추가`);
    heading.append(element("span", "day-label", weekdays[index]), element("span", "day-number", date.getDate()));
    heading.addEventListener("click", () => openEditor(key, 9 * 60));
    $("#day-headings").append(heading);
    const column = element("div", `day-column${key === today ? " today" : ""}`);
    column.dataset.date = key;
    for (let slot = 0; slot < 48; slot++) {
      const button = element("button", "time-slot");
      button.type = "button";
      button.setAttribute("aria-label", `${key} ${timeText(slot * 30)} 일정 추가`);
      button.addEventListener("click", () => openEditor(key, slot * 30));
      column.append(button);
    }
    $("#day-columns").append(column);
  }
  renderEvents();
}

// Each connected group of overlapping intervals shares its available columns.
function layoutEvents(dayEvents) {
  const sorted = [...dayEvents].sort((a, b) => minutes(a.start_time) - minutes(b.start_time) || a.id - b.id);
  const result = [];
  let group = [];
  let columnEnds = [];
  let groupEnd = -1;
  function flush() {
    for (const item of group) result.push({ ...item, columns: columnEnds.length });
    group = [];
    columnEnds = [];
  }
  for (const event of sorted) {
    const start = minutes(event.start_time);
    // Include the visual minimum height so very short adjacent events don't cover each other.
    const end = Math.max(minutes(event.end_time), start + 24);
    if (start >= groupEnd) flush();
    let column = columnEnds.findIndex((value) => value <= start);
    if (column === -1) column = columnEnds.length;
    columnEnds[column] = end;
    group.push({ event, column });
    groupEnd = group.length === 1 ? end : Math.max(groupEnd, end);
  }
  flush();
  return result;
}

function renderEvents() {
  document.querySelectorAll(".calendar-event, .now-line").forEach((node) => node.remove());
  $("#event-count").textContent = events.filter((event) => event.kind === "event").length;
  $("#task-count").textContent = events.filter((event) => event.kind === "task").length;
  $("#done-count").textContent = events.filter((event) => event.kind === "task" && event.completed).length;
  document.querySelectorAll(".day-column").forEach((column) => {
    const dayEvents = events.filter((event) => event.date === column.dataset.date);
    for (const { event, column: position, columns } of layoutEvents(dayEvents)) {
      const button = element("button", `calendar-event${event.completed ? " completed" : ""}`);
      button.type = "button";
      const top = minutes(event.start_time) / 60 * hourHeight;
      button.style.top = `${top}px`;
      button.style.height = `${Math.min(Math.max((minutes(event.end_time) - minutes(event.start_time)) / 60 * hourHeight - 2, 24), 24 * hourHeight - top)}px`;
      button.style.left = `calc(${position / columns * 100}% + 3px)`;
      button.style.width = `calc(${100 / columns}% - 6px)`;
      button.style.setProperty("--event-color", colors[event.color]);
      const prefix = event.kind === "task" ? (event.completed ? "☑ " : "☐ ") : "";
      button.append(element("strong", "", `${prefix}${event.title}`), element("small", "", `${event.start_time} – ${event.end_time}`));
      button.setAttribute("aria-label", `${event.kind === "task" ? "할 일" : "일정"} ${event.title}, ${event.start_time}부터 ${event.end_time}${event.completed ? ", 완료" : ""}`);
      button.title = `${event.title}\n${event.start_time} – ${event.end_time}${event.notes ? `\n${event.notes}` : ""}`;
      button.addEventListener("click", () => openEditor(event.date, minutes(event.start_time), event));
      column.append(button);
    }
  });
  renderNow();
}

function renderNow() {
  document.querySelectorAll(".now-line").forEach((node) => node.remove());
  const now = new Date();
  const column = document.querySelector(`.day-column[data-date="${dateKey(now)}"]`);
  if (!column) return;
  const line = element("div", "now-line");
  line.style.top = `${(now.getHours() + now.getMinutes() / 60) * hourHeight}px`;
  column.append(line);
}

async function loadWeek() {
  if (loadController) loadController.abort();
  const controller = new AbortController();
  loadController = controller;
  events = [];
  loading = true;
  renderCalendar();
  showStatus("");
  $("#calendar-scroll").setAttribute("aria-busy", "true");
  try {
    const start = weekStart();
    const data = await api(`/api/events?start=${dateKey(start)}&end=${dateKey(addDays(start, 7))}`, { signal: controller.signal });
    events = data.events;
    renderEvents();
  } catch (error) {
    if (error.name !== "AbortError") showStatus(`일정을 불러오지 못했습니다. ${error.message} 주를 이동하거나 새로고침해 다시 시도해 주세요.`);
  } finally {
    if (loadController === controller) {
      loading = false;
      $("#calendar-scroll").setAttribute("aria-busy", "false");
    }
  }
}

function openEditor(date, start, event = null) {
  if (saving || loading) return;
  editingId = event ? event.id : null;
  form.reset();
  $("#form-error").hidden = true;
  $("#dialog-title").textContent = event ? "계획 수정하기" : "새 일정 만들기";
  $("#delete-event").hidden = !event;
  const values = event || { date, start_time: timeText(start), end_time: timeText(Math.min(start + 60, 1439)), kind: "event", color: "blue", title: "", notes: "" };
  for (const name of ["title", "date", "start_time", "end_time", "kind", "color", "notes"]) {
    form.elements.namedItem(name).value = values[name];
  }
  form.elements.completed.checked = !!values.completed;
  form.elements.until.value = date;
  updateFormState();
  dialog.showModal();
  $("#event-title").focus();
}

function updateFormState() {
  const repeating = !editingId && form.elements.frequency.value !== "none";
  $("#repeat-options").hidden = !!editingId;
  form.elements.frequency.disabled = !!editingId;
  $("#repeat-until-field").hidden = !repeating;
  form.elements.until.disabled = !repeating;
  form.elements.until.required = repeating;
  form.elements.until.min = form.elements.date.value;
  $("#repeat-hint").hidden = !repeating;
  $("#single-edit-note").hidden = !editingId;
  $("#completed-field").hidden = form.elements.kind.value !== "task" || repeating;
  form.elements.completed.disabled = repeating;
}

function setSaving(value) {
  saving = value;
  for (const button of dialog.querySelectorAll("button")) button.disabled = value;
  $("#save-event").textContent = value ? "처리 중…" : "저장하기";
}

function formError(error) {
  $("#form-error").textContent = error.message;
  $("#form-error").hidden = false;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (saving) return;
  const data = Object.fromEntries(new FormData(form));
  const repeating = !editingId && data.frequency !== "none";
  data.completed = !repeating && form.elements.completed.checked;
  if (data.start_time >= data.end_time) {
    formError(new Error("종료 시간은 시작 시간보다 늦어야 합니다. 자정을 넘는 일정은 나누어 등록해 주세요."));
    return;
  }
  if (repeating && (!data.until || data.until < data.date)) {
    formError(new Error("반복 종료일은 시작일 이후로 지정해 주세요."));
    return;
  }
  if (repeating && !window.confirm(`${data.date}부터 ${data.until}까지 반복 등록할까요?\n날짜별 독립 항목으로 생성되며, 수정·삭제는 개별적으로 진행합니다.`)) return;
  setSaving(true);
  $("#form-error").hidden = true;
  try {
    const url = editingId ? `/api/events/${editingId}` : repeating ? "/api/events/repeat" : "/api/events";
    await api(url, { method: editingId ? "PUT" : "POST", body: JSON.stringify(data) });
    selectedDate = new Date(`${data.date}T12:00:00`);
    dialog.close();
    await loadWeek();
  } catch (error) {
    formError(error);
  } finally {
    setSaving(false);
  }
});

$("#delete-event").addEventListener("click", async () => {
  if (saving || !window.confirm("이 계획을 삭제할까요? 삭제 후에는 되돌릴 수 없습니다.")) return;
  setSaving(true);
  try {
    await api(`/api/events/${editingId}`, { method: "DELETE" });
    dialog.close();
    await loadWeek();
  } catch (error) {
    formError(error);
  } finally {
    setSaving(false);
  }
});

for (const selector of ["#close-dialog", "#cancel-dialog"]) $(selector).addEventListener("click", () => dialog.close());
dialog.addEventListener("cancel", (event) => { if (saving) event.preventDefault(); });
form.addEventListener("change", updateFormState);
$("#new-event").addEventListener("click", () => openEditor(dateKey(selectedDate), 9 * 60));
$("#prev").addEventListener("click", () => { selectedDate = addDays(selectedDate, -7); loadWeek(); });
$("#next").addEventListener("click", () => { selectedDate = addDays(selectedDate, 7); loadWeek(); });
$("#today").addEventListener("click", () => { selectedDate = new Date(); loadWeek(); });
$("#jump-date").addEventListener("change", (event) => {
  if (event.target.value && event.target.validity.valid) {
    selectedDate = new Date(`${event.target.value}T12:00:00`);
    loadWeek();
  }
});
$("#timezone").textContent = Intl.DateTimeFormat().resolvedOptions().timeZone;
loadWeek();
$("#calendar-scroll").scrollTop = 8 * hourHeight;
setInterval(renderNow, 60_000);
