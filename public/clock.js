const photoInterval = 20_000;

const calendarDate = document.querySelector("#calendar-date");
const clockPlace = document.querySelector("#clock-place");
const clockTime = document.querySelector("#clock-time");
const hourMinute = document.querySelector("#hour-minute");
const second = document.querySelector("#second");
const weekdayFormat = new Intl.DateTimeFormat("ko-KR", { weekday: "long" });
let clockTimer;

function twoDigits(number) {
  return String(number).padStart(2, "0");
}

function updateClock() {
  window.clearTimeout(clockTimer);
  const now = new Date();
  const today = `${now.getFullYear()}-${twoDigits(now.getMonth() + 1)}-${twoDigits(now.getDate())}`;
  const hoursAndMinutes = `${twoDigits(now.getHours())}:${twoDigits(now.getMinutes())}`;
  const seconds = twoDigits(now.getSeconds());

  if (calendarDate.dateTime !== today) {
    calendarDate.dateTime = today;
    calendarDate.textContent = `${today.replaceAll("-", ".")} · ${weekdayFormat.format(now)}`;
  }
  if (hourMinute.textContent !== hoursAndMinutes) {
    hourMinute.textContent = hoursAndMinutes;
  }
  second.textContent = seconds;
  clockTime.dateTime = `${hoursAndMinutes}:${seconds}`;

  if (!document.hidden) {
    clockTimer = window.setTimeout(updateClock, 1000 - now.getMilliseconds());
  }
}

const landscapeBox = document.querySelector(".landscapes");
const options = new URLSearchParams(window.location.search);
const previewMode = options.has("preview");
const kioskMode = options.get("kiosk") === "1";
const manageSlides = document.querySelector("#manage-slides");
const slideCaption = document.querySelector("#slide-caption");
const stage = document.querySelector(".screen-content");
const footer = document.querySelector(".photo-bar");
const clockWidget = document.querySelector(".clock");
const captionWidget = document.querySelector("#caption-widget");
const emptySlides = document.querySelector("#empty-slides");
const photoDescription = document.querySelector("#photo-description");
const clockScreen = document.querySelector(".screen");
const welcomeMessage = document.querySelector(".welcome-message");
const reviewPanels = document.querySelectorAll(".review-panel");
const photoLocation = document.querySelector("#photo-location");
const photoName = document.querySelector("#photo-name");
const photoRegion = document.querySelector("#photo-region");
const photoControls = document.querySelector("#photo-controls");
const photoSteps = document.querySelector("#photo-steps");
const playback = document.querySelector("#playback");
let slides = [];
let photos = [];
let steps = [];
let currentPhoto = 0;
let playing = !previewMode;
let photoTimer;
let reviewReady = false;
let loadingReview = false;

function itemOf(slide, type) {
  return slide?.items.find(item => item.type === type);
}

function setSlides(list, selectedId) {
  const previous = slides[currentPhoto]?.id;
  const previousCount = slides.length;
  const existing = new Map(Array.from(landscapeBox.children, image => [image.dataset.id, image]));
  slides = list;
  photos = list.map(slide => {
    const photo = itemOf(slide, "photo");
    if (!photo?.src) return null;
    const image = existing.get(slide.id) ?? new Image();
    image.className = "landscape";
    image.alt = "";
    image.decoding = "async";
    image.dataset.id = slide.id;
    image.toggleAttribute("data-welcome", Boolean(photo.welcome));
    image.toggleAttribute("data-poster", Boolean(photo.poster));
    image.style.setProperty("--focus", photo.focus ?? "50% 50%");
    return image;
  });
  steps = list.map((slide, index) => {
    const step = document.createElement("button");
    step.type = "button";
    step.className = "photo-step";
    step.title = `${slide.name} 보기`;
    step.setAttribute("aria-label", step.title);
    step.addEventListener("click", () => showPhoto(index));
    return step;
  });
  landscapeBox.replaceChildren(...photos.filter(Boolean));
  photoSteps.replaceChildren(...steps);
  const index = list.findIndex(slide => slide.id === (selectedId ?? previous));
  currentPhoto = index >= 0 ? index : (previous && list.length ? currentPhoto % list.length : 0);
  photoControls.hidden = !previewMode && list.length < 2;
  if (!list.length) {
    schedulePhoto();
    updatePhotoLayout();
    return;
  }
  showPhoto(currentPhoto, previousCount !== list.length || previous !== list[currentPhoto].id);
}

function schedulePhoto() {
  window.clearTimeout(photoTimer);
  if (playing && photos.length > 1 && !document.hidden) {
    photoTimer = window.setTimeout(() => showPhoto((currentPhoto + 1) % photos.length), photoInterval);
  }
}

function positionWidget(widget, position) {
  widget.classList.toggle("placed-widget", Boolean(position));
  if (position) {
    widget.style.setProperty("--widget-x", position.x + "%");
    widget.style.setProperty("--widget-y", position.y + "%");
  }
}

function renderCaption(caption) {
  const style = caption?.style;
  const isWelcome = style === "welcome";
  const isLocation = style === "location";
  const review = reviewReady && (style === "project-review" || style === "blog-review");
  const text = caption?.text ?? "";
  const lines = text.split("\n");
  const inFooter = caption && !caption.position && (!style || isLocation);
  const parent = inFooter ? footer : stage;
  if (captionWidget.parentElement !== parent) parent.prepend(captionWidget);
  captionWidget.hidden = !caption;
  captionWidget.classList.toggle("location-caption", isLocation);
  positionWidget(captionWidget, caption?.position);
  welcomeMessage.hidden = !isWelcome;
  photoLocation.hidden = !isLocation;
  if (isWelcome) {
    const intro = document.querySelector("#welcome-intro");
    intro.hidden = lines.length < 2;
    intro.textContent = lines.length > 1 ? lines[0] : "";
    document.querySelector("#welcome-heading").textContent = lines[1] || lines[0];
  }
  if (isLocation) {
    photoName.textContent = lines[0];
    photoRegion.textContent = lines.slice(1).join("\n");
  }
  slideCaption.textContent = isWelcome ? lines.slice(2).join("\n") : text;
  slideCaption.hidden = isLocation || !slideCaption.textContent;
  for (const panel of reviewPanels) {
    panel.hidden = !review || panel.id !== style;
  }
  clockScreen.classList.toggle("is-review", Boolean(review));
  clockScreen.classList.toggle("is-welcome", isWelcome);
}

function sizesFit() {
  const viewport = document.documentElement;
  if (clockScreen.scrollWidth > viewport.clientWidth + 1 || clockScreen.scrollHeight > viewport.clientHeight + 1) return false;
  if (clockWidget.hidden) return true;
  const box = clockWidget.getBoundingClientRect();
  const area = stage.getBoundingClientRect();
  return clockTime.scrollWidth <= clockWidget.clientWidth + 1 &&
    box.left >= area.left - 1 && box.right <= area.right + 1 &&
    box.top >= area.top - 1 && box.bottom <= area.bottom + 1;
}

function sizeWidgets() {
  const slide = slides[currentPhoto];
  const clock = itemOf(slide, "clock");
  const parts = [
    [clockWidget, clock?.size],
    [clockPlace, clock?.labelSize],
    [captionWidget, itemOf(slide, "caption")?.size]
  ];
  const setSize = (widget, percent) => widget.style.setProperty("--font-scale", percent / 100);
  const enlarged = [];
  for (const [widget, value] of parts) {
    const percent = Number.isInteger(value) && value >= 50 && value <= 200 ? value : 100;
    setSize(widget, percent);
    if (!widget.hidden && percent > 100) enlarged.push([widget, percent]);
  }
  if (!enlarged.length || sizesFit()) return;

  // Start at the normal layout, then give each part as much of its requested enlargement as fits.
  for (const [widget] of enlarged) setSize(widget, 100);
  for (const [widget, requested] of enlarged) {
    setSize(widget, requested);
    if (sizesFit()) continue;
    let low = 100;
    let high = requested - 1;
    while (low < high) {
      const percent = Math.ceil((low + high) / 2);
      setSize(widget, percent);
      if (sizesFit()) low = percent;
      else high = percent - 1;
    }
    setSize(widget, low);
  }
}

function updatePhotoLayout() {
  const slide = slides[currentPhoto];
  const clock = itemOf(slide, "clock");
  const photo = itemOf(slide, "photo");
  const caption = itemOf(slide, "caption");
  renderCaption(caption);
  const position = clock?.position ?? clock?.defaultPosition;
  positionWidget(clockWidget, position);
  clockWidget.hidden = !clock;
  const label = (clock?.label ?? clock?.place?.toUpperCase() ?? "").trim();
  clockPlace.textContent = label;
  clockPlace.hidden = !label;
  clockPlace.style.setProperty("--label-length", Math.max(1, label.length));
  photoDescription.textContent = photo?.description ?? "";
  clockScreen.dataset.tone = photo?.tone ?? "";
  clockScreen.classList.toggle("is-poster", Boolean(photo?.poster));
  clockScreen.classList.toggle("has-welcome-photo", Boolean(photo?.welcome));
  clockScreen.classList.toggle("no-clock", !clock);
  clockScreen.classList.toggle("is-positioned", Boolean(position));
  clockScreen.classList.toggle("has-positioned-widget", Boolean(position || caption?.position));
  emptySlides.hidden = Boolean(slide?.items.length);
  sizeWidgets();
}

window.addEventListener("resize", sizeWidgets);
document.fonts.addEventListener("loadingdone", sizeWidgets);

async function refreshReview() {
  if (loadingReview) return;
  loadingReview = true;
  try {
    const response = await fetch("review.json", { cache: "no-store" });
    if (!response.ok) return;
    const { project, publication } = await response.json();

    const checklist = project.checklist.map((item) => {
      const entry = document.createElement("li");
      entry.textContent = item;
      return entry;
    });
    const rules = publication.rules.map(({ label, value }) => {
      const row = document.createElement("div");
      const term = document.createElement("dt");
      const detail = document.createElement("dd");
      term.textContent = label;
      detail.textContent = value;
      row.append(term, detail);
      return row;
    });

    document.getElementById("project-review-heading").textContent = project.heading;
    document.getElementById("project-review-intro").textContent = project.intro;
    document.getElementById("project-review-checklist").replaceChildren(...checklist);
    document.getElementById("blog-review-heading").textContent = publication.heading;
    document.getElementById("review-title-label").textContent = publication.titleLabel;
    document.getElementById("review-title-note").textContent = publication.titleNote;
    document.getElementById("review-publish-rules").replaceChildren(...rules);

    const example = document.getElementById("review-title-example");
    example.textContent = publication.title ?? "";
    example.hidden = !example.textContent.trim();
    reviewReady = true;
    if (slides.length) updatePhotoLayout();
  } catch {
    // Keep the last rendered announcement while its data source is unavailable.
  } finally {
    loadingReview = false;
  }
}

function loadPhoto(index) {
  const src = itemOf(slides[index], "photo")?.src;
  if (src && photos[index].getAttribute("src") !== src) photos[index].src = src;
}

function showPhoto(index, restartTimer = true) {
  photos[currentPhoto]?.classList.remove("is-current");
  steps[currentPhoto].removeAttribute("aria-current");
  currentPhoto = index;

  loadPhoto(index);
  photos[index]?.classList.add("is-current");
  if (slides.length > 1) loadPhoto((index + 1) % slides.length);
  steps[currentPhoto].setAttribute("aria-current", "true");
  if (photoSteps.scrollWidth > photoSteps.clientWidth) {
    const offset = steps[index].offsetLeft;
    photoSteps.scrollLeft = offset - (photoSteps.clientWidth - steps[index].offsetWidth) / 2;
  }
  updatePhotoLayout();
  if (itemOf(slides[index], "caption")?.style?.endsWith("-review")) refreshReview();
  if (restartTimer) schedulePhoto();
}

playback.addEventListener("click", () => {
  playing = !playing;
  playback.classList.toggle("is-paused", !playing);
  playback.title = playing ? "슬라이드 일시 정지" : "슬라이드 자동 재생";
  playback.setAttribute("aria-label", playback.title);
  schedulePhoto();
});

const fullscreen = document.querySelector("#fullscreen");
const fullscreenLabel = document.querySelector("#fullscreen-label");
const toolbarStatus = document.querySelector("#toolbar-status");
if (kioskMode) {
  const exitButton = document.querySelector("#exit-kiosk");
  exitButton.hidden = false;

  async function exitKiosk() {
    if (exitButton.disabled) return;
    exitButton.disabled = true;
    toolbarStatus.textContent = "";

    try {
      const response = await fetch("/exit", { method: "POST", mode: "same-origin" });
      if (response.ok) return;
    } catch {
      // Keep the exit button available if the request could not reach the server.
    }
    exitButton.disabled = false;
    toolbarStatus.textContent = "시계를 종료할 수 없습니다.";
  }

  exitButton.addEventListener("click", exitKiosk);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      exitKiosk();
    }
  });
} else if (document.fullscreenEnabled) {
  fullscreen.hidden = false;
  fullscreen.addEventListener("click", async () => {
    toolbarStatus.textContent = "";
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch {
      toolbarStatus.textContent = "브라우저에서 전체 화면을 전환할 수 없습니다.";
    }
  });

  document.addEventListener("fullscreenchange", () => {
    fullscreenLabel.textContent = document.fullscreenElement ? "전체 화면 닫기" : "전체 화면";
  });
}

document.addEventListener("visibilitychange", () => {
  updateClock();
  schedulePhoto();
  if (!document.hidden && !manageSlides.hidden) refreshSlides();
});

let loadingSlides = false;
let lastLibrary = "";

async function readSlides(path, allowStatic = false) {
  const response = await fetch(path, {cache: "no-store"});
  if (allowStatic && (response.status === 404 || response.status === 405 ||
      (response.ok && response.headers.get("content-type")?.startsWith("text/html")))) return null;
  if (!response.ok) throw new Error();
  const list = await response.json();
  if (!Array.isArray(list) || !list.every(slide => Array.isArray(slide?.items))) throw new Error();
  return list;
}

async function refreshSlides() {
  if (loadingSlides) return;
  loadingSlides = true;
  try {
    let list = await readSlides("api/slides", true);
    const canManage = list !== null;
    if (!canManage) {
      if (lastLibrary && !manageSlides.hidden) return;
      list = await readSlides("slides.json");
    }
    const snapshot = JSON.stringify(list);
    if (snapshot !== lastLibrary) {
      setSlides(list.filter(slide => slide.visible !== false && slide.items.length), lastLibrary ? undefined : options.get("slide"));
      lastLibrary = snapshot;
    }
    manageSlides.hidden = !canManage;
  } catch {
    // Keep the displayed photo during a temporary server outage.
  } finally {
    loadingSlides = false;
  }
}

updateClock();
refreshReview();
if (previewMode) {
  clockScreen.classList.add("is-preview");
  window.renderClockPreview = (slide, target) => {
    if (slides[0]?.id === slide.id && itemOf(slides[0], "photo")?.src === itemOf(slide, "photo")?.src) {
      slides[0] = slide;
      updatePhotoLayout();
    } else {
      setSlides([slide], slide.id);
    }
    for (const widget of [captionWidget, clockWidget]) {
      widget.classList.toggle("editing-target", widget.dataset.widget === target);
    }
  };
} else {
  if (kioskMode) manageSlides.href = "manage.html?kiosk=1";
  refreshSlides();
  window.setInterval(() => {
    if (!document.hidden) refreshSlides();
  }, photoInterval);
}
