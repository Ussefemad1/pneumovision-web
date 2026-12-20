const $ = (id) => document.getElementById(id);
const input = $("file");
const drop = $("drop");
const errorBox = $("error");
const loading = $("loading");
const result = $("result");

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.hidden = false;
}

function reset() {
  result.hidden = true;
  errorBox.hidden = true;
  input.value = "";
  drop.focus();
}

async function analyse(file) {
  errorBox.hidden = true;
  result.hidden = true;
  if (!["image/jpeg", "image/png"].includes(file.type)) {
    showError("Please choose a JPG or PNG image.");
    return;
  }
  if (file.size > 10 * 1024 * 1024) {
    showError("The image is larger than 10 MB.");
    return;
  }
  loading.hidden = false;
  const body = new FormData();
  body.append("file", file);
  try {
    const res = await fetch("/api/predict", { method: "POST", body });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "The server could not process this image.");
    render(data);
  } catch (e) {
    showError(e.message === "Failed to fetch" ? "Could not reach the server. Check your connection and try again." : e.message);
  } finally {
    loading.hidden = true;
  }
}

function render(d) {
  const pct = (d.probability * 100).toFixed(1);
  const positive = d.label === "pneumonia";
  const label = $("label");
  label.textContent = positive ? "Pneumonia" : "No pneumonia";
  label.className = "verdict " + (positive ? "pos" : "neg");
  $("prob").textContent = pct + "%";
  $("meter").style.width = pct + "%";
  $("thr-mark").style.left = d.threshold * 100 + "%";
  $("thr-text").textContent = "(decision threshold " + Math.round(d.threshold * 100) + "%)";
  $("meter-wrap").setAttribute("aria-label", "Pneumonia probability " + pct + " percent");
  $("img-in").src = d.input_image;
  $("img-cam").src = d.gradcam_image;
  $("demo").hidden = !d.demo_mode;
  result.hidden = false;
  result.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}

input.addEventListener("change", () => input.files[0] && analyse(input.files[0]));
$("reset").addEventListener("click", reset);

drop.tabIndex = 0;
drop.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    input.click();
  }
});
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => e.dataTransfer.files[0] && analyse(e.dataTransfer.files[0]));
