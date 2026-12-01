// Keep slide IDs as drag targets so a move does not depend on a stale row number.
export function createPlaylist(list, {select, move, setVisible, remove}) {
  const template = document.querySelector("#playlist-row");
  let order = [];
  let source;
  let marker;
  let touch;

  function clearMarker() {
    if (marker) marker.classList.remove("drop-before", "drop-after");
    marker = undefined;
  }

  function markAt(y) {
    clearMarker();
    const others = Array.from(list.children).filter(row => row.dataset.id !== source.dataset.id);
    const sourceTop = source.getBoundingClientRect().top;
    const next = others.find(row => {
      const box = row.getBoundingClientRect();
      // Dropping on the center of a row takes its place in either direction.
      return y < box.top + box.height * (box.top < sourceTop ? 0.6 : 0.4);
    });
    marker = next ?? others.at(-1);
    marker?.classList.add(next ? "drop-before" : "drop-after");
    return next?.dataset.id ?? null;
  }

  function finish() {
    clearMarker();
    source?.classList.remove("dragging");
    if (touch) cancelAnimationFrame(touch.frame);
    source = undefined;
    touch = undefined;
  }

  function moveBefore(id, before) {
    const index = order.indexOf(id);
    if (index >= 0 && before !== id && before !== (order[index + 1] ?? null)) move(id, before);
  }

  list.addEventListener("dragstart", event => {
    if (touch || order.length < 2 || !event.target.closest("[draggable=true]")) {
      event.preventDefault();
      return;
    }
    source = event.target.closest("li");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", source.dataset.id);
    event.dataTransfer.setDragImage(source, 16, source.offsetHeight / 2);
    source.classList.add("dragging");
  });
  list.addEventListener("dragover", event => {
    if (!source || touch) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    markAt(event.clientY);
  });
  list.addEventListener("dragleave", event => {
    if (!(event.relatedTarget instanceof Node) || !list.contains(event.relatedTarget)) clearMarker();
  });
  list.addEventListener("drop", event => {
    if (!source || touch) return;
    event.preventDefault();
    const id = source.dataset.id;
    const before = markAt(event.clientY);
    finish();
    moveBefore(id, before);
  });
  list.addEventListener("dragend", finish);

  // On touch screens the handle drags; the rest of the list can be scrolled normally.
  function scrollTouch() {
    if (!touch || !touch.moved) return;
    const box = list.getBoundingClientRect();
    const step = touch.y < box.top + 28 ? -7 : touch.y > box.bottom - 28 ? 7 : 0;
    if (step) {
      list.scrollTop += step;
      markAt(touch.y);
    }
    touch.frame = requestAnimationFrame(scrollTouch);
  }
  list.addEventListener("pointerdown", event => {
    const handle = event.target.closest(".drag-handle");
    if (!handle || event.pointerType === "mouse" || !event.isPrimary || order.length < 2) return;
    event.preventDefault();
    source = handle.closest("li");
    touch = {id: event.pointerId, startY: event.clientY, y: event.clientY, moved: false};
    handle.setPointerCapture(event.pointerId);
  });
  list.addEventListener("pointermove", event => {
    if (!touch || touch.id !== event.pointerId) return;
    touch.y = event.clientY;
    if (!touch.moved) {
      if (Math.abs(touch.y - touch.startY) < 5) return;
      touch.moved = true;
      source.classList.add("dragging");
      scrollTouch();
    }
    markAt(touch.y);
  });
  list.addEventListener("pointerup", event => {
    if (!touch || touch.id !== event.pointerId) return;
    const box = list.getBoundingClientRect();
    const inside = event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
    const id = source.dataset.id;
    const before = touch.moved && inside ? markAt(event.clientY) : undefined;
    finish();
    if (before !== undefined) moveBefore(id, before);
  });
  for (const name of ["pointercancel", "lostpointercapture"]) {
    list.addEventListener(name, event => { if (touch?.id === event.pointerId) finish(); });
  }

  list.addEventListener("keydown", event => {
    if (!event.target.closest(".drag-handle") || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    const id = event.target.closest("li").dataset.id;
    const index = order.indexOf(id);
    if (event.key === "ArrowUp" && index > 0) moveBefore(id, order[index - 1]);
    if (event.key === "ArrowDown" && index < order.length - 1) moveBefore(id, order[index + 2] ?? null);
  });
  list.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    const id = button.closest("li").dataset.id;
    if (button.dataset.action === "select") select(id);
    if (button.dataset.action === "delete") remove(id);
  });
  list.addEventListener("change", event => {
    if (event.target.matches("input[type=checkbox]")) setVisible(event.target.closest("li").dataset.id, event.target.checked);
  });

  return function render(slides, selectedId) {
    finish();
    order = slides.map(slide => slide.id);
    const rows = slides.map((slide, index) => {
      const row = template.content.firstElementChild.cloneNode(true);
      row.dataset.id = slide.id;
      const title = row.querySelector(".slide-title");
      title.setAttribute("aria-pressed", String(slide.id === selectedId));
      title.setAttribute("aria-label", slide.name + " 편집");
      const name = slide.name + (slide.items.length ? "" : " (항목 없음)");
      title.title = name;
      row.querySelector(".slide-name").textContent = name;
      row.querySelector(".slide-index").textContent = index + 1;
      const handle = row.querySelector(".drag-handle");
      handle.disabled = slides.length < 2;
      handle.setAttribute("aria-label", slide.name + " 순서 변경");
      handle.title = "끌어서 순서 변경";
      const checkbox = row.querySelector("input");
      checkbox.checked = slide.visible;
      checkbox.setAttribute("aria-label", slide.name + " 노출");
      row.querySelector(".slide-delete").setAttribute("aria-label", slide.name + " 슬라이드 삭제");
      return row;
    });
    list.replaceChildren(...rows);
    document.querySelector("#playlist-empty").hidden = slides.length !== 0;
  };
}
