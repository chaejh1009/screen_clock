import {createPlaylist} from "./playlist.js";

const form = document.querySelector("#editor-form");
const playlist = document.querySelector("#playlist");
const newSlide = document.querySelector("#new-slide");
const draftVisible = document.querySelector("#draft-visible");
const playlistStatus = document.querySelector("#playlist-status");
const playlistLogin = document.querySelector("#playlist-login");
const nameInput = document.querySelector("#slide-name");
const itemList = document.querySelector("#item-list");
const fileInput = document.querySelector("#photo");
const captionInput = document.querySelector("#caption");
const clockLabelInput = document.querySelector("#clock-label");
const sizeFields = document.querySelector("#size-fields");
const sizeInputs = sizeFields.querySelectorAll("input[type=range]");
const xInput = document.querySelector("#position-x");
const yInput = document.querySelector("#position-y");
const frame = document.querySelector("#preview");
const frameBox = document.querySelector("#preview-frame");
const surface = document.querySelector("#position-surface");
const save = document.querySelector("#save");
const statusLine = document.querySelector("#editor-status");
const loginAgain = document.querySelector("#login-again");
const viewLink = document.querySelector("#view-slide");
const restorePhoto = document.querySelector("#restore-photo");
const clockUrl = new URL(document.querySelector("#back").href);
const labels = {photo: "사진", caption: "흰색 멘트", clock: "시계"};
const types = Object.keys(labels);

let library = [];
let originals = new Map();
let serverReady = false;
let selected;
let initialItems = [];
let items = new Map();
let removed = new Map();
let target;
let mediaFile;
let fileUrl;
let fileGeneration = 0;
let decoding = false;
let uploadId;
let grab;

const renderPlaylist = createPlaylist(playlist, {
  select(id) {
    if (selected?.id !== id) loadSelection(id);
    focusRow(id, "select");
  },
  move(id, before) { changePlayback(id, {before}, "move"); },
  setVisible(id, visible) { changePlayback(id, {visible}, "visible"); },
  remove(id) {
    const slide = library.find(entry => entry.id === id);
    if (slide && window.confirm("‘" + slide.name + "’ 슬라이드 전체를 삭제할까요?")) changePlayback(id, null, "delete");
  }
});

function report(message, error = false) {
  statusLine.textContent = message;
  statusLine.dataset.error = String(error);
  loginAgain.hidden = true;
}

function reportPlaylist(message, error = false, signIn = false) {
  playlistStatus.textContent = message;
  playlistStatus.dataset.error = String(error);
  playlistLogin.hidden = !signIn;
}

function focusRow(id, action) {
  const row = Array.from(playlist.children).find(element => element.dataset.id === id);
  (row?.querySelector('[data-action="' + action + '"]') ?? newSlide).focus();
}

function original(type) {
  return originals.get(selected?.id)?.items.find(item => item.type === type);
}

function freshItem(type) {
  const bundled = original(type);
  if (bundled) return {...bundled};
  if (type === "caption") return {type, text: ""};
  return {type};
}

function percent(distance, space) {
  return space > 0 ? Math.max(0, Math.min(100, Math.round(100 * distance / space))) : 50;
}

function widgetBounds(type) {
  const doc = frame.contentDocument;
  const widget = doc?.querySelector('[data-widget="' + type + '"]');
  const stage = doc?.querySelector(".screen-content");
  if (!stage || !widget || widget.hidden) return null;
  const box = widget.getBoundingClientRect();
  if (!box.width || !box.height) return null;
  return {stage: stage.getBoundingClientRect(), box};
}

function updatePreview() {
  const previewItems = types.filter(type => items.has(type)).map(type => {
    const item = items.get(type);
    if (type === "caption" && !item.style && !item.text.trim()) return {...item, text: "멘트"};
    return item;
  });
  frame.contentWindow?.renderClockPreview?.({
    id: selected?.id ?? "draft", name: selected?.name ?? "새 슬라이드", items: previewItems
  }, target);

  const active = items.get(target);
  if (!active || target === "photo") return;
  let point = active.position ?? active.defaultPosition;
  if (!point) {
    const bounds = widgetBounds(target);
    if (bounds) {
      const {stage, box} = bounds;
      point = {x: percent(box.left - stage.left, stage.width - box.width),
               y: percent(box.top - stage.top, stage.height - box.height)};
    }
  }
  xInput.value = point?.x ?? 50;
  yInput.value = point?.y ?? 50;
  document.querySelector("#value-x").value = xInput.value + "%";
  document.querySelector("#value-y").value = yInput.value + "%";
}

const rows = new Map();
for (const type of types) {
  const row = document.createElement("li");
  const select = document.createElement("button");
  select.type = "button";
  select.className = "item-select";
  select.textContent = labels[type];
  select.setAttribute("aria-label", labels[type] + " 선택");
  select.addEventListener("click", () => {
    target = type;
    render();
  });
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "item-toggle";
  toggle.addEventListener("click", () => {
    if (items.has(type)) {
      removed.set(type, items.get(type));
      items.delete(type);
      if (target === type) target = types.find(kind => items.has(kind));
      if (type === "photo") {
        fileGeneration++;
        decoding = false;
      }
    } else {
      items.set(type, removed.get(type) ?? freshItem(type));
      target = type;
    }
    report("");
    render();
  });
  row.append(select, toggle);
  itemList.append(row);
  rows.set(type, {row, select, toggle});
}

function render() {
  const text = items.get("caption");
  const photo = items.get("photo");
  const isReview = text?.style?.endsWith("-review");
  const movable = target === "caption" || target === "clock";
  for (const [type, {row, select, toggle}] of rows) {
    const present = items.has(type);
    row.dataset.present = String(present);
    select.disabled = !present;
    select.setAttribute("aria-pressed", String(target === type));
    toggle.textContent = present ? "삭제" : "추가";
    toggle.setAttribute("aria-label", labels[type] + " " + toggle.textContent);
  }
  document.querySelector("#file-field").hidden = target !== "photo";
  restorePhoto.hidden = !original("photo") || original("photo").src === photo?.src;
  document.querySelector("#caption-field").hidden = target !== "caption";
  document.querySelector("#caption-label").textContent = isReview ? "회고 안내에 덧붙일 흰색 멘트" : "흰색 멘트 내용";
  captionInput.maxLength = 240 + (text?.style === "welcome" ? original("caption").text.length + 1 : 0);
  if (captionInput.value !== (text?.text ?? "")) captionInput.value = text?.text ?? "";
  document.querySelector("#clock-label-field").hidden = target !== "clock";
  const clock = items.get("clock");
  const label = clock?.label ?? clock?.place?.toUpperCase() ?? "";
  if (clockLabelInput.value !== label) clockLabelInput.value = label;
  sizeFields.hidden = !movable;
  if (movable) {
    document.querySelector("#item-size-label").textContent = labels[target] + " 크기";
    document.querySelector("#label-size-row").hidden = target !== "clock";
    for (const input of sizeInputs) {
      input.value = items.get(target)[input.name] ?? 100;
      input.nextElementSibling.value = input.value + "%";
      input.setAttribute("aria-valuetext", input.value + "%");
    }
  }
  document.querySelector("#position-fields").hidden = !movable;
  if (movable) document.querySelector("#position-label").textContent = labels[target] + " 위치";
  surface.classList.toggle("can-move", items.has("caption") || items.has("clock"));
  save.textContent = selected ? "변경 저장" : "슬라이드 추가";
  save.disabled = !serverReady || decoding || (selected && !library.includes(selected)) || (!selected && !items.size) ||
    Boolean(photo && !photo.src) || Boolean(text && !isReview && !text.text.trim());
  updatePreview();
}

function discardFile() {
  fileGeneration++;
  decoding = false;
  if (fileUrl) URL.revokeObjectURL(fileUrl);
  fileUrl = undefined;
  mediaFile = undefined;
  fileInput.value = "";
}

function loadSelection(id = "", preferredTarget) {
  discardFile();
  grab = undefined;
  selected = library.find(slide => slide.id === id);
  nameInput.value = selected?.name ?? "";
  initialItems = selected?.items ?? [{type: "clock"}];
  items = new Map(initialItems.map(item => [item.type, {...item}]));
  removed = new Map();
  target = items.has(preferredTarget) ? preferredTarget : types.find(type => items.has(type));
  if (!selected) {
    uploadId = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, "0")).join("");
    draftVisible.checked = true;
  }
  document.querySelector("#draft-visibility").hidden = Boolean(selected);
  newSlide.setAttribute("aria-pressed", String(!selected));
  viewLink.hidden = !selected?.visible || !selected.items.length;
  if (selected) {
    const url = new URL(clockUrl);
    url.searchParams.set("slide", selected.id);
    viewLink.href = url;
  }
  report("");
  renderPlaylist(library, selected?.id);
  render();
}

function acceptPlaylist(next, deletedId) {
  const index = library.findIndex(slide => slide.id === deletedId);
  library = next;
  if (selected && selected.id === deletedId) {
    loadSelection(library[Math.min(index, library.length - 1)]?.id);
    return;
  }
  // Preserve the unsaved item draft, file and controls while managing the list.
  if (selected) {
    const current = library.find(slide => slide.id === selected.id);
    if (current) {
      if (nameInput.value === selected.name) nameInput.value = current.name;
      selected = current;
    } else {
      report("편집 중인 슬라이드가 삭제되었습니다. 다른 슬라이드를 선택해 주세요.", true);
    }
    viewLink.hidden = !current?.visible || !current.items.length;
  }
  renderPlaylist(library, selected?.id);
  render();
}

async function adminSlides() {
  const response = await fetch("/api/admin/slides", {cache: "no-store"});
  if (!response.ok) throw new Error("관리자 재생 목록을 불러올 수 없습니다.");
  return response.json();
}

async function changePlayback(id, changes, action) {
  if (form.inert) return;
  const index = library.findIndex(slide => slide.id === id);
  const deleting = action === "delete";
  const options = deleting ? {method: "DELETE"} : {
    method: "PATCH", headers: {"Content-Type": "application/json"}, body: JSON.stringify(changes)
  };
  form.inert = true;
  reportPlaylist("저장 중…");
  try {
    const response = await fetch("/api/admin/slides/" + id, options);
    if (response.status === 401) {
      reportPlaylist("다시 로그인한 뒤 목록을 변경해 주세요.", true, true);
      return;
    }
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 404 || response.status === 409) acceptPlaylist(await adminSlides());
      throw new Error(result.error || "재생 목록을 변경할 수 없습니다.");
    }
    acceptPlaylist(result.slides, deleting ? id : undefined);
    if (deleting) reportPlaylist("슬라이드를 삭제했습니다.");
    else if (action === "move") reportPlaylist("재생 순서를 저장했습니다.");
    else reportPlaylist(changes.visible ? "노출로 저장했습니다." : "비노출로 저장했습니다.");
  } catch (error) {
    reportPlaylist(error.message || "재생 목록을 저장할 수 없습니다. 다시 시도해 주세요.", true);
  } finally {
    form.inert = false;
    renderPlaylist(library, selected?.id);
    const remaining = library.some(slide => slide.id === id);
    focusRow(remaining ? id : library[Math.min(index, library.length - 1)]?.id, remaining ? action : "select");
  }
}

newSlide.addEventListener("click", () => { if (selected) loadSelection(); });
restorePhoto.addEventListener("click", () => {
  discardFile();
  items.set("photo", {...original("photo")});
  report("");
  render();
});

fileInput.addEventListener("change", async () => {
  const file = fileInput.files[0];
  if (!file) return;
  const version = ++fileGeneration;
  decoding = false;
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 10 * 1024 * 1024) {
    fileInput.value = "";
    report("10MB 이하의 JPG, PNG, WebP 사진을 선택해 주세요.", true);
    render();
    return;
  }
  decoding = true;
  render();
  const url = URL.createObjectURL(file);
  const image = new Image();
  image.src = url;
  try {
    await image.decode();
    if (version !== fileGeneration) return;
    if (fileUrl) URL.revokeObjectURL(fileUrl);
    fileUrl = url;
    mediaFile = file;
    items.set("photo", {type: "photo", src: url});
    report("");
  } catch {
    if (version === fileGeneration) {
      fileInput.value = "";
      report("사진을 열 수 없습니다. 다른 파일을 선택해 주세요.", true);
    }
  } finally {
    if (fileUrl !== url) URL.revokeObjectURL(url);
    if (version === fileGeneration) {
      decoding = false;
      render();
    }
  }
});

captionInput.addEventListener("input", () => {
  items.get("caption").text = captionInput.value;
  render();
});

clockLabelInput.addEventListener("input", () => {
  items.get("clock").label = clockLabelInput.value;
  updatePreview();
});

for (const input of sizeInputs) {
  input.addEventListener("input", () => {
    items.get(target)[input.name] = input.valueAsNumber;
    render();
  });
}

function setPosition(x, y) {
  items.get(target).position = {x, y};
  updatePreview();
}
for (const input of [xInput, yInput]) {
  input.addEventListener("input", () => setPosition(Number(xInput.value), Number(yInput.value)));
}
document.querySelector("#reset-position").addEventListener("click", () => {
  const active = items.get(target);
  delete active.position;
  updatePreview();
});

function pointerInPreview(event) {
  const box = frameBox.getBoundingClientRect();
  const scale = frame.contentWindow.innerWidth / box.width;
  return {x: (event.clientX - box.left) * scale, y: (event.clientY - box.top) * scale};
}

function moveWidget(event) {
  if (!grab || grab.id !== event.pointerId) return;
  if (!grab.started) {
    if (grab.inside && Math.hypot(event.clientX - grab.startX, event.clientY - grab.startY) < 3) return;
    grab.started = true;
    if (!items.get(target).position) setPosition(Number(xInput.value), Number(yInput.value));
  }
  const bounds = widgetBounds(target);
  if (!bounds) return;
  const {stage, box} = bounds;
  const pointer = pointerInPreview(event);
  setPosition(percent(pointer.x - stage.left - box.width * grab.x, stage.width - box.width),
              percent(pointer.y - stage.top - box.height * grab.y, stage.height - box.height));
}

surface.addEventListener("pointerdown", event => {
  if (event.button !== 0 || !event.isPrimary) return;
  const pointer = pointerInPreview(event);
  const hit = frame.contentDocument.elementFromPoint(pointer.x, pointer.y)?.closest("[data-widget]")?.dataset.widget;
  if (hit && items.has(hit)) {
    target = hit;
    render();
  }
  if (target !== "clock" && target !== "caption") return;
  const bounds = widgetBounds(target);
  if (!bounds) return;
  const box = bounds.box;
  const inside = hit === target;
  grab = {id: event.pointerId, inside, startX: event.clientX, startY: event.clientY,
          x: inside ? (pointer.x - box.left) / box.width : 0.5,
          y: inside ? (pointer.y - box.top) / box.height : 0.5};
  surface.setPointerCapture(event.pointerId);
  moveWidget(event);
});
surface.addEventListener("pointermove", moveWidget);
surface.addEventListener("lostpointercapture", () => { grab = undefined; });
new ResizeObserver(() => {
  frame.style.transform = "scale(" + frameBox.clientWidth / frame.clientWidth + ")";
}).observe(frameBox);
frame.addEventListener("load", updatePreview);

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (save.disabled || form.inert) return;
  const withFile = items.has("photo") && mediaFile;
  const settings = {items: types.filter(type => items.has(type)).map(type => {
    const item = items.get(type);
    if (type === "photo") return withFile ? {type} : {type, src: item.src};
    const value = {type};
    if (type === "caption") {
      value.text = item.text.trim();
      if (item.style) value.style = item.style;
    }
    if (type === "clock" && item.label !== undefined) value.label = item.label.trim();
    if (item.size !== undefined) value.size = item.size;
    if (type === "clock" && item.labelSize !== undefined) value.labelSize = item.labelSize;
    if (item.position) value.position = item.position;
    return value;
  })};
  const name = nameInput.value.trim();
  if (name !== (selected?.name ?? "")) {
    settings.name = name;
    // A rename alone should preserve content another editor may have saved.
    if (selected && !withFile && JSON.stringify([...items.values()]) === JSON.stringify(initialItems)) {
      delete settings.items;
    }
  }
  if (!selected) {
    settings.uploadId = uploadId;
    settings.visible = draftVisible.checked;
  }
  const options = {method: selected ? "PUT" : "POST"};
  if (withFile) {
    options.body = new FormData();
    options.body.append("photo", mediaFile);
    options.body.append("settings", JSON.stringify(settings));
  } else {
    options.headers = {"Content-Type": "application/json"};
    options.body = JSON.stringify(settings);
  }
  form.inert = true;
  report("저장 중…");
  try {
    const url = selected ? "/api/slides/" + selected.id : "/api/slides";
    const response = await fetch(url, options);
    if (response.status === 401) {
      report("로그인한 뒤 이 화면에서 다시 저장해 주세요.", true);
      loginAgain.hidden = false;
      return;
    }
    const result = await response.json();
    if (!response.ok) {
      if (selected && response.status === 404) acceptPlaylist(await adminSlides());
      throw new Error(result.error || "저장할 수 없습니다.");
    }
    const index = library.findIndex(slide => slide.id === result.id);
    if (index >= 0) library[index] = result.slide;
    else library.push(result.slide);
    loadSelection(result.id, target);
    report(result.slide.items.length ? "저장했습니다." : "항목이 없어 이 슬라이드는 재생에서 제외됩니다.");
  } catch (error) {
    report(error.message || "서버에 연결할 수 없습니다. 다시 시도해 주세요.", true);
  } finally {
    form.inert = false;
  }
});

async function startEditor() {
  try {
    const [list, bundled] = await Promise.all([adminSlides(), fetch("/slides.json", {cache: "no-store"})]);
    if (!bundled.ok) throw new Error();
    library = list;
    originals = new Map((await bundled.json()).map(slide => [slide.id, slide]));
    serverReady = true;
    newSlide.disabled = false;
    loadSelection();
  } catch {
    report("슬라이드 관리 서버에 연결할 수 없습니다. python3 start.py --serve 로 실행해 주세요.", true);
  }
}
startEditor();
window.addEventListener("pageshow", event => {
  if (event.persisted) location.reload();
});
