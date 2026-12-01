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

function setSlides(list, selectedId) {
  const previous = slides[currentPhoto]?.id;
  const existing = new Map(Array.from(landscapeBox.children, image => [image.dataset.id, image]));
  slides = list;
  photos = list.map(slide => {
    const image = existing.get(slide.id) ?? new Image();
    image.className = "landscape";
    image.alt = "";
    image.decoding = "async";
    image.dataset.id = slide.id;
    if (!slide.src) image.removeAttribute("src");
    image.toggleAttribute("data-welcome", Boolean(slide.welcome));
    image.toggleAttribute("data-poster", Boolean(slide.poster));
    image.style.setProperty("--focus", slide.focus ?? "50% 50%");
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
  landscapeBox.replaceChildren(...photos);
  photoSteps.replaceChildren(...steps);
  const index = list.findIndex(slide => slide.id === (selectedId ?? previous));
  currentPhoto = Math.max(0, index);
  photoControls.hidden = !previewMode && list.length < 2;
  showPhoto(currentPhoto, !previous || previous !== slides[currentPhoto].id);
}

function schedulePhoto() {
  window.clearTimeout(photoTimer);
  if (playing && photos.length > 1 && !document.hidden) {
    photoTimer = window.setTimeout(() => showPhoto((currentPhoto + 1) % photos.length), photoInterval);
  }
}

function updatePhotoLayout() {
  const slide = slides[currentPhoto];
  if (!slide) return;
  const selectedReview = reviewReady ? slide.review : undefined;
  welcomeMessage.hidden = !slide.welcome;
  clockScreen.classList.toggle("is-welcome", Boolean(slide.welcome));
  clockScreen.classList.toggle("is-review", Boolean(selectedReview));
  clockScreen.classList.toggle("is-poster", Boolean(slide.poster));
  clockScreen.classList.toggle("is-uploaded", Boolean(slide.uploaded));
  clockScreen.dataset.tone = slide.tone ?? "";
  const position = slide.clock ?? slide.defaultClock;
  clockScreen.classList.toggle("is-positioned", Boolean(position));
  if (position) {
    clockScreen.style.setProperty("--clock-x", position.x + "%");
    clockScreen.style.setProperty("--clock-y", position.y + "%");
  }
  clockPlace.textContent = slide.place ?? "";
  clockPlace.hidden = !slide.place;
  slideCaption.textContent = slide.caption ?? "";
  slideCaption.hidden = !slide.caption;
  clockScreen.classList.toggle("has-caption", Boolean(slide.caption));
  photoDescription.textContent = slide.description ?? "";
  photoName.textContent = slide.name;
  photoRegion.textContent = slide.region ?? "";
  photoLocation.hidden = Boolean(slide.welcome || slide.review || slide.uploaded || slide.poster || slide.caption);
  for (const panel of reviewPanels) {
    panel.hidden = panel.id !== selectedReview;
  }
}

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
    updatePhotoLayout();
  } catch {
    // Keep the last rendered announcement while its data source is unavailable.
  } finally {
    loadingReview = false;
  }
}

function loadPhoto(index) {
  const src = slides[index].src;
  if (src && photos[index].getAttribute("src") !== src) photos[index].src = src;
}

function showPhoto(index, restartTimer = true) {
  photos[currentPhoto].classList.remove("is-current");
  steps[currentPhoto].removeAttribute("aria-current");
  currentPhoto = index;

  loadPhoto(index);
  photos[index].classList.add("is-current");
  if (slides.length > 1) loadPhoto((index + 1) % slides.length);
  steps[currentPhoto].setAttribute("aria-current", "true");
  if (photoSteps.scrollWidth > photoSteps.clientWidth) {
    const offset = steps[index].offsetLeft;
    photoSteps.scrollLeft = offset - (photoSteps.clientWidth - steps[index].offsetWidth) / 2;
  }
  updatePhotoLayout();
  if (slides[index].review) refreshReview();
  if (restartTimer) schedulePhoto();
}

playback.addEventListener("click", () => {
  playing = !playing;
  playback.classList.toggle("is-paused", !playing);
  playback.title = playing ? "사진 일시 정지" : "사진 자동 재생";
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
async function refreshSlides() {
  if (loadingSlides) return;
  loadingSlides = true;
  try {
    let response;
    try {
      response = await fetch("api/slides", { cache: "no-store" });
      if (!response.ok) throw new Error();
    } catch {
      if (slides.length) return;
      response = await fetch("slides.json");
    }
    const list = await response.json();
    if (!Array.isArray(list) || !list.length) return;
    const snapshot = JSON.stringify(list);
    if (snapshot !== lastLibrary) {
      setSlides(list, slides.length ? undefined : options.get("slide"));
      lastLibrary = snapshot;
    }
    manageSlides.hidden = !new URL(response.url).pathname.endsWith("/api/slides");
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
  window.renderClockPreview = (slide) => {
    if (slides[0]?.id === slide.id && slides[0].src === slide.src) {
      slides[0] = slide;
      updatePhotoLayout();
    } else {
      setSlides([slide], slide.id);
    }
  };
} else {
  if (kioskMode) manageSlides.href = "manage.html?kiosk=1";
  refreshSlides();
  window.setInterval(() => {
    if (!document.hidden) refreshSlides();
  }, photoInterval);
}
