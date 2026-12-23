(() => {
  "use strict";
  const frame = document.getElementById("frame");
  const bar = document.querySelector(".progress");
  const subtitle = document.getElementById("caption");
  const scenes = [...document.querySelectorAll("[data-scene]")];
  const labels = [...document.querySelectorAll("[data-label]")];
  let cues, current = -1, zoom = 1;

  function load(story) {
    if (cues) throw new Error("Reload to view another run");
    cues = Object.freeze(story.cues.map(cue => Object.freeze(cue)));
    frame.classList.toggle("test", story.fields.mode === "LOCAL TEST");
    document.querySelector(".screen .original").src = story.lab.initial;
    document.querySelector(".screen .after").src = story.lab.ready;
    const cursor = document.querySelector(".point");
    cursor.style.left = (story.lab.labX * 100) + "%";
    cursor.style.top = (story.lab.labY * 100) + "%";
    for (const tag of document.querySelectorAll("[data-key]")) {
      const value = story.fields[tag.dataset.key];
      if (typeof value !== "string") throw new Error("Missing display field");
      tag.textContent = value;
    }
    for (const cue of cues) {
      const progress = document.createElement("i");
      progress.style.flex = String(cue.seconds);
      progress.style.setProperty("--duration", cue.seconds + "s");
      bar.append(progress);
    }
  }

  function show(index) {
    if (!cues || index < 0 || index >= cues.length || index === current) return;
    const cue = cues[index];
    frame.dataset.active = cue.key;
    for (const scene of scenes) {
      const wasHidden = scene.hidden;
      scene.hidden = !scene.dataset.scene.split(" ").includes(cue.key);
      scene.classList.toggle("in", wasHidden && !scene.hidden && current >= 0);
    }
    for (const item of labels) item.hidden = !item.dataset.label.split(" ").includes(cue.key);
    subtitle.textContent = cue.caption;
    [...bar.children].forEach((segment, i) => {
      segment.className = i === index ? "active" : i < index ? "played" : "";
    });
    current = index;
  }

  function fit() {
    const scale = Math.min(innerWidth / 1920, innerHeight / 1080) * zoom;
    frame.style.transform = "scale(" + scale + ")";
    frame.style.left = Math.max((innerWidth - 1920 * scale) / 2, 0) + "px";
    frame.style.top = Math.max((innerHeight - 1080 * scale) / 2, 0) + "px";
  }

  function preview(story) {
    load(story);
    show(0);
    fit();
    addEventListener("resize", fit);
    addEventListener("keydown", event => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      switch (event.key) {
        case "ArrowLeft": show(current - 1); break;
        case "ArrowRight": case " ": show(current + 1); break;
        case "Home": show(0); break;
        case "End": show(cues.length - 1); break;
        case "+": case "=": zoom = Math.min(3, zoom + .25); fit(); break;
        case "-": zoom = Math.max(.5, zoom - .25); fit(); break;
        case "0": zoom = 1; fit(); break;
        default: return;
      }
      event.preventDefault();
    });
  }
  window.replay = Object.freeze({load, show, preview});
})();
