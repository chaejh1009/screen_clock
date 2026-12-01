const form = document.querySelector("#editor-form");
const choice = document.querySelector("#slide-choice");
const fileInput = document.querySelector("#photo");
const caption = document.querySelector("#caption");
const xInput = document.querySelector("#clock-x");
const yInput = document.querySelector("#clock-y");
const frame = document.querySelector("#preview");
const frameBox = document.querySelector("#preview-frame");
const surface = document.querySelector("#position-surface");
const empty = document.querySelector("#empty-preview");
const save = document.querySelector("#save");
const statusLine = document.querySelector("#editor-status");
const viewLink = document.querySelector("#view-slide");
const kiosk = new URLSearchParams(location.search).get("kiosk") === "1";
const clockUrl = new URL("/", location.href);
if (kiosk) clockUrl.searchParams.set("kiosk", "1");
document.querySelector("#back").href = clockUrl;

let library = [];
let serverReady = false;
let selected;
let fileUrl;
let readyFile;
let uploadId;
let position = { x: 50, y: 50 };
let grab;

function report(message, error = false) {
  statusLine.textContent = message;
  statusLine.dataset.error = String(error);
}

function draft() {
  const slide = selected ?? { id: "draft", src: fileUrl, name: readyFile?.name ?? "", uploaded: true };
  return { ...slide, caption: caption.value, clock: position };
}

function clockBounds() {
  const doc = frame.contentDocument;
  const stage = doc?.querySelector(".screen-content");
  const clock = doc?.querySelector(".clock");
  if (!stage || !clock) return null;
  return { stage: stage.getBoundingClientRect(), clock: clock.getBoundingClientRect() };
}

function percent(distance, space) {
  return space > 0 ? Math.max(0, Math.min(100, Math.round(100 * distance / space))) : 50;
}

function render() {
  const hasPhoto = Boolean(selected || readyFile);
  empty.hidden = hasPhoto;
  save.disabled = !serverReady || !hasPhoto;
  if (hasPhoto) frame.contentWindow?.renderClockPreview?.(draft());
  let point = position ?? selected?.defaultClock;
  if (!point && hasPhoto) {
    const bounds = clockBounds();
    if (bounds) {
      const { stage, clock } = bounds;
      point = { x: percent(clock.left - stage.left, stage.width - clock.width),
                y: percent(clock.top - stage.top, stage.height - clock.height) };
    }
  }
  xInput.value = point?.x ?? 50;
  yInput.value = point?.y ?? 50;
  document.querySelector("#value-x").value = xInput.value + "%";
  document.querySelector("#value-y").value = yInput.value + "%";
}

function loadSelection() {
  selected = library.find(slide => slide.id === choice.value);
  if (fileUrl) URL.revokeObjectURL(fileUrl);
  fileUrl = undefined;
  readyFile = undefined;
  fileInput.value = "";
  caption.value = selected?.caption ?? "";
  position = selected ? selected.clock ?? null : { x: 50, y: 50 };
  document.querySelector("#file-field").hidden = Boolean(selected);
  save.textContent = selected ? "변경 저장" : "슬라이드 추가";
  viewLink.hidden = !selected;
  if (selected) {
    const url = new URL(clockUrl);
    url.searchParams.set("slide", selected.id);
    viewLink.href = url;
  }
  report("");
  render();
}

function listChoices(id = "") {
  choice.replaceChildren(new Option("＋ 새 사진 업로드", ""));
  for (const [uploaded, label] of [[true, "업로드한 사진"], [false, "기본 사진"]]) {
    const group = document.createElement("optgroup");
    group.label = label;
    for (const slide of library.filter(slide => Boolean(slide.uploaded) === uploaded)) {
      group.append(new Option(slide.name, slide.id));
    }
    if (group.children.length) choice.append(group);
  }
  choice.value = id;
  loadSelection();
}

choice.addEventListener("change", loadSelection);
fileInput.addEventListener("change", async () => {
  if (fileUrl) URL.revokeObjectURL(fileUrl);
  fileUrl = undefined;
  readyFile = undefined;
  render();
  const file = fileInput.files[0];
  if (!file) return;
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 10 * 1024 * 1024) {
    report("10MB 이하의 JPG, PNG, WebP 사진을 선택해 주세요.", true);
    return;
  }
  const url = URL.createObjectURL(file);
  fileUrl = url;
  const image = new Image();
  image.src = url;
  try {
    await image.decode();
    if (fileUrl !== url) return;
    readyFile = file;
    uploadId = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, "0")).join("");
    report("");
    render();
  } catch {
    if (fileUrl === url) report("사진을 열 수 없습니다. 다른 파일을 선택해 주세요.", true);
  }
});

caption.addEventListener("input", render);
for (const input of [xInput, yInput]) {
  input.addEventListener("input", () => {
    position = { x: Number(xInput.value), y: Number(yInput.value) };
    render();
  });
}
document.querySelector("#reset-position").addEventListener("click", () => {
  position = selected && !selected.uploaded ? null : { x: 50, y: 50 };
  render();
});

function pointerInPreview(event) {
  const box = frameBox.getBoundingClientRect();
  const scale = frame.contentWindow.innerWidth / box.width;
  return { x: (event.clientX - box.left) * scale, y: (event.clientY - box.top) * scale };
}

function moveClock(event) {
  if (!grab || grab.id !== event.pointerId) return;
  const { stage, clock } = clockBounds();
  const pointer = pointerInPreview(event);
  position = {
    x: percent(pointer.x - stage.left - clock.width * grab.x, stage.width - clock.width),
    y: percent(pointer.y - stage.top - clock.height * grab.y, stage.height - clock.height)
  };
  render();
}

surface.addEventListener("pointerdown", event => {
  if (event.button !== 0 || !event.isPrimary) return;
  const bounds = clockBounds();
  if (!bounds) return;
  const pointer = pointerInPreview(event);
  const { clock } = bounds;
  const inside = pointer.x >= clock.left && pointer.x <= clock.right && pointer.y >= clock.top && pointer.y <= clock.bottom;
  grab = { id: event.pointerId, x: inside ? (pointer.x - clock.left) / clock.width : 0.5,
           y: inside ? (pointer.y - clock.top) / clock.height : 0.5 };
  position = { x: Number(xInput.value), y: Number(yInput.value) };
  render();
  surface.setPointerCapture(event.pointerId);
  moveClock(event);
});
surface.addEventListener("pointermove", moveClock);
surface.addEventListener("lostpointercapture", () => { grab = undefined; });

new ResizeObserver(() => {
  frame.style.transform = `scale(${frameBox.clientWidth / frame.clientWidth})`;
}).observe(frameBox);
frame.addEventListener("load", render);

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (save.disabled || form.inert) return;
  const settings = { caption: caption.value.trim(), clock: position };
  let url = "/api/slides";
  let options;
  if (selected) {
    url += "/" + selected.id;
    options = { method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(settings) };
  } else {
    const body = new FormData();
    body.append("photo", readyFile);
    body.append("settings", JSON.stringify({ ...settings, uploadId }));
    options = { method: "POST", body };
  }
  form.inert = true;
  report("저장 중…");
  try {
    const response = await fetch(url, options);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "저장할 수 없습니다.");
    if (selected) {
      Object.assign(selected, settings);
    } else {
      library.push({ ...settings, id: result.id, name: readyFile.name.replace(/\.[^.]+$/, "") || "업로드한 사진",
                     src: "/api/slides/" + result.id + "/photo", uploaded: true });
    }
    listChoices(result.id);
    report("저장했습니다. 시계의 사진 목록에 반영됩니다.");
  } catch (error) {
    report(error.message || "서버에 연결할 수 없습니다. 다시 시도해 주세요.", true);
  } finally {
    form.inert = false;
  }
});

async function startEditor() {
  try {
    const response = await fetch("/api/slides", {cache: "no-store"});
    if (!response.ok) throw new Error();
    library = await response.json();
    serverReady = true;
    listChoices();
  } catch {
    report("사진 관리 서버에 연결할 수 없습니다. python3 start.py --serve 로 실행해 주세요.", true);
  }
}
startEditor();
