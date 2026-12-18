"use strict";

const $ = (selector) => document.querySelector(selector);
const maxBackupSize = 32 * 1024 * 1024;
let backupData = null;
let readingFile = 0;
let busy = false;

function localDateKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function status(selector, message, error = false) {
  const node = $(selector);
  node.textContent = message;
  node.hidden = !message;
  node.classList.toggle("error", error);
  node.setAttribute("role", error ? "alert" : "status");
}

function updateRestoreButton() {
  $("#restore-button").disabled = busy || !backupData || !$("#restore-consent").checked;
}

function setBusy(value) {
  busy = value;
  document.querySelectorAll("button, input, select, textarea").forEach((node) => {
    node.disabled = value;
  });
  updateRestoreButton();
}

async function requestJSON(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "요청을 처리하지 못했습니다.");
  return data;
}

$("#download-backup").addEventListener("click", async () => {
  if (busy) return;
  setBusy(true);
  status("#backup-status", "백업 파일을 준비하고 있습니다.");
  try {
    const response = await fetch("/api/admin/backup");
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.error || "백업을 생성하지 못했습니다.");
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `myschedule-${localDateKey(new Date())}.json`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status("#backup-status", "백업 다운로드를 요청했습니다. 다운로드 폴더를 확인하세요.");
  } catch (error) {
    status("#backup-status", `백업하지 못했습니다. ${error.message}`, true);
  } finally {
    setBusy(false);
  }
});

$("#backup-file").addEventListener("change", async (event) => {
  const revision = ++readingFile;
  backupData = null;
  $("#restore-consent").checked = false;
  updateRestoreButton();
  status("#restore-status", "");
  const file = event.target.files[0];
  if (!file) {
    $("#file-summary").textContent = "myschedule에서 다운로드한 JSON 파일을 선택하세요.";
    return;
  }
  $("#file-summary").textContent = "파일을 확인하고 있습니다.";
  try {
    if (file.size > maxBackupSize) throw new Error("최대 32 MiB 파일까지 복원할 수 있습니다.");
    const data = JSON.parse(await file.text());
    if (revision !== readingFile) return;
    if (!data || data.format !== "myschedule" || data.version !== 1 || !Array.isArray(data.events)) {
      throw new Error("지원하는 myschedule JSON 백업 파일이 아닙니다.");
    }
    backupData = data;
    $("#file-summary").textContent = `${file.name} · ${data.events.length}개 항목. 복원 시 서버가 모든 항목을 검증합니다.`;
  } catch (error) {
    if (revision !== readingFile) return;
    $("#file-summary").textContent = "올바른 백업 파일을 다시 선택하세요.";
    status("#restore-status", `파일을 읽지 못했습니다. ${error.message}`, true);
  }
  updateRestoreButton();
});

$("#restore-consent").addEventListener("change", updateRestoreButton);
$("#restore-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || !backupData || !$("#restore-consent").checked) return;
  if (!window.confirm(`현재 모든 일정을 삭제하고 백업의 ${backupData.events.length}개 항목으로 교체할까요?\n이 작업은 되돌릴 수 없습니다.`)) return;
  setBusy(true);
  status("#restore-status", "데이터를 검증하고 복원하고 있습니다.");
  try {
    const result = await requestJSON("/api/admin/restore", backupData);
    status("#restore-status", `${result.restored}개 항목을 복원했습니다. 열린 주간 달력은 새로고침해 주세요.`);
    backupData = null;
    $("#restore-form").reset();
    $("#file-summary").textContent = "myschedule에서 다운로드한 JSON 파일을 선택하세요.";
  } catch (error) {
    status("#restore-status", `복원하지 못했습니다. ${error.message}`, true);
  } finally {
    setBusy(false);
  }
});
