// Local CPU campaign editor. Only explicit requests run the solver.
const el = (id) => document.getElementById(id);
const form = el("controls");
const controls = form.elements;
const names = {
  two_way: "Vertical · two-way",
  free: "Free · 3D",
  kinematic: "Directed",
  draft: "Draft · 25 × 89",
  full: "Full · 49 × 177",
  original: "Original",
};
let catalog,
  busy = false,
  previewKey = "";
function message(text, tone = "") {
  el("status").textContent = text;
  el("status").dataset.tone = tone;
}
function setBusy(text) {
  busy = Boolean(text);
  el("working").textContent = text;
  el("working").hidden = !busy;
  form.setAttribute("aria-busy", String(busy));
  for (const fieldset of form.querySelectorAll("fieldset")) fieldset.disabled = busy;
  for (const id of ["frame", "reset", "download"]) el(id).disabled = busy;
  el("render").disabled = el("inspect").disabled = busy || !catalog.ready;
  for (const id of ["contact", "bottom"]) el(id).disabled = busy || !el(id).dataset.frame;
}
function describe() {
  const glass = controls.surface.value.includes("glass");
  if (!glass) controls.liquid.value = "off";
  controls.liquid.disabled = !glass;
  controls.fill.disabled = !glass || controls.liquid.value === "off";
  controls.viscosity.disabled = controls.fill.disabled;
  controls.grooves.disabled = controls.surface.value !== "fluted_glass";
  const artwork = catalog.subjects[controls.product.value].label || el("artwork").files.length;
  for (const field of ["print", "foil", "emboss", "varnish"]) controls[field].disabled = !artwork;
  controls.stiffness.disabled = controls.damping.disabled = controls.suspension.value === "fixed";
  el("frame-label").textContent = el("frame").value + " / " + el("frame").max;
}
function reset() {
  const example = catalog.subjects[controls.product.value];
  for (const [key, value] of Object.entries(example.defaults)) controls[key].value = value;
  el("artwork").value = "";
  for (const id of ["contact", "bottom"]) delete el(id).dataset.frame;
  for (const id of ["contact", "bottom", "descent", "recovery"]) el(id).textContent = "–";
  el("beauty").hidden = true;
  el("frame").max = example.frames - 1;
  el("frame").value = example.frame;
  el("duration").textContent = example.frames / example.fps + " s · " + example.fps + " fps";
  describe();
}
async function input() {
  const args = Object.fromEntries(new FormData(form));
  for (const field of [...Object.keys(catalog.ranges), "frame"])
    if (field in args) args[field] = Number(args[field]);
  const file = el("artwork").files[0];
  if (file) {
    if (file.size > 8 * 1024 * 1024) throw Error("Choose a PNG up to 8 MiB.");
    args.png = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(Error("Cannot read the artwork."));
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.readAsDataURL(file);
    });
  }
  return args;
}
function show(result) {
  const { metrics, frame, png } = result;
  el("beauty").alt = catalog.subjects[controls.product.value].title + ", frame " + frame;
  el("beauty").src = "data:image/png;base64," + png;
  el("beauty").hidden = false;
  for (const key of ["contact", "bottom", "descent", "recovery"]) {
    const n = metrics[key];
    el(key).textContent =
      n == null ? "–" : ["contact", "bottom"].includes(key) ? "F " + n : n.toFixed(2) + " mm";
    if (key === "contact" || key === "bottom") {
      if (n == null) delete el(key).dataset.frame;
      else el(key).dataset.frame = n;
    }
  }
  const notes = metrics.warnings.map((w) => w.code.replaceAll("_", " "));
  message(
    "Frame " +
      frame +
      " · " +
      (notes.join(", ") || result.width + " × " + result.height + " CPU preview"),
    notes.length ? "warning" : "",
  );
}
async function act(action) {
  if (busy || !form.reportValidity()) return;
  try {
    const request = input();
    if (action === "preview" && matchMedia("(max-width:700px)").matches) el("preview").scrollIntoView();
    const text = {
      preview: "Rendering preview…",
      download: "Packaging project…",
      inspect: "Simulating three masses…",
    }[action];
    setBusy(text);
    message(text);
    const body = JSON.stringify(await request);
    const response = await fetch("/api/campaign/" + action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
    });
    if (!response.ok) throw Error((await response.json()).error || "Request failed");
    if (action === "preview") {
      show(await response.json());
      previewKey = body;
    } else {
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download =
        controls.product.value + (action === "inspect" ? "-inspector.html" : "-campaign.zip");
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      message("Download ready." + (previewKey !== body ? " Preview not updated." : ""));
    }
  } catch (error) {
    message(error.message, "error");
    if (el("beauty").hidden) el("beauty").alt = "Preview not available";
  } finally {
    setBusy("");
    describe();
  }
}
async function start() {
  const response = await fetch("/api/campaign");
  if (!response.ok) throw Error("Start the local Prisma Studio editor to work with campaigns.");
  catalog = await response.json();
  for (const [key, [min, max]] of Object.entries(catalog.ranges)) {
    Object.assign(controls[key], { min, max, step: key === "grooves" ? 1 : 0.001, required: true });
  }
  for (const id of ["contact", "bottom"])
    el(id).onclick = () => {
      el("frame").value = el(id).dataset.frame;
      describe();
      act("preview");
    };
  for (const [key, values] of Object.entries(catalog.choices)) {
    for (const value of values) {
      const label =
        catalog.subjects[value]?.title ??
        names[value] ??
        value.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
      controls[key].add(new Option(label, value));
    }
  }
  form.oninput = () => {
    describe();
    for (const id of ["contact", "bottom"]) {
      el(id).disabled = true;
      delete el(id).dataset.frame;
    }
    message("Settings changed. Render to update the preview.", "warning");
  };
  controls.product.onchange = () => {
    reset();
    if (catalog.ready) act("preview");
  };
  el("reset").onclick = () => {
    reset();
    if (catalog.ready) act("preview");
  };
  el("frame").oninput = form.oninput;
  form.onsubmit = (event) => {
    event.preventDefault();
    act("preview");
  };
  for (const id of ["inspect", "download"]) el(id).onclick = () => act(id);
  reset();
  setBusy("");
  if (catalog.ready) await act("preview");
  else message("Run make build/campaign and reload. Project download is still available.", "warning");
}
start().catch((error) => {
  el("working").textContent = error.message;
  message(error.message, "error");
});
