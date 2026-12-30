// The file and its metadata stay in the browser. Only normalized, bounded
// pixels are sent to the local editor. No network service or account.
const $ = id => document.getElementById(id);

export function bottleDialog(accept) {
  const dialog = $('fit-dialog'), form = $('fit-form'), canvas = $('fit-photo');
  const input = $('fit-file'), error = $('fit-error'), submit = $('fit-submit');
  let pending = false, epoch = 0;

  // Keep the guides out of the bitmap sent to Studio.
  const manual = $('fit-manual'), overlay = $('fit-guide-lines'), controls = $('fit-guides');
  const cap = $('fit-cap'), fill = $('fit-fill');
  const rows = () => ({ cap: cap.valueAsNumber, fill: fill.valueAsNumber });
  function position() {
    error.textContent = '';
    for (const [name, y] of Object.entries(rows())) {
      $('fit-' + name + '-line').style.top = (y + .5) * 100 / canvas.height + '%';
      $('fit-' + name + '-value').textContent = y;
      $('fit-' + name).setAttribute('aria-valuetext', 'Row ' + y + ' from top');
    }
  }
  function mode() {
    controls.hidden = overlay.hidden = !manual.checked;
    error.textContent = '';
    position();
  }
  manual.addEventListener('change', mode);
  $('fit-faint').addEventListener('change', position);
  for (const slider of [cap, fill]) slider.addEventListener('input', position);

  let drag = null;
  function move(event) {
    if (!drag || pending || event.pointerId !== drag.pointerId) return;
    const rect = overlay.getBoundingClientRect();
    const y = Math.floor((event.clientY - rect.top) / rect.height * canvas.height);
    drag.slider.value = y;
    position();
  }
  overlay.addEventListener('pointerdown', event => {
    if (pending || !event.isPrimary || event.button !== 0) return;
    const rect = overlay.getBoundingClientRect();
    const y = (event.clientY - rect.top) / rect.height * canvas.height;
    const slider = Math.abs(y - cap.valueAsNumber) <= Math.abs(y - fill.valueAsNumber) ? cap : fill;
    drag = { slider, pointerId: event.pointerId };
    overlay.setPointerCapture(event.pointerId);
    move(event);
  });
  overlay.addEventListener('pointermove', move);
  overlay.addEventListener('lostpointercapture', () => { drag = null; });

  function lock(value) {
    pending = value;
    $('fit-faint').disabled = manual.disabled = cap.disabled = fill.disabled = value;
    $('fit-cancel').disabled = $('fit-height').disabled = input.disabled = value;
    submit.disabled = value || canvas.hidden;
    submit.textContent = value ? 'Fitting…' : 'Create bottle';
  }
  async function preview(file) {
    const ticket = ++epoch;
    error.textContent = '';
    drag = null;
    $('fit-faint').checked = manual.checked = false;
    mode();
    $('fit-choice').hidden = $('fit-stage').hidden = canvas.hidden = true;
    submit.disabled = true;
    if (!file) return;
    let image;
    try {
      if (!['image/png', 'image/jpeg'].includes(file.type)) throw Error('Choose a PNG or JPEG.');
      if (file.size > 32 * 1024 * 1024) throw Error('Choose a photo up to 32 MiB.');
      image = await createImageBitmap(file);
      if (ticket !== epoch) return;
      const scale = Math.min(1, 2048 / Math.max(image.width, image.height));
      canvas.width = Math.max(1, Math.round(image.width * scale));
      canvas.height = Math.max(1, Math.round(image.height * scale));
      const ctx = canvas.getContext('2d');
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      cap.max = fill.max = canvas.height - 1;
      cap.value = Math.round(canvas.height * .2);
      fill.value = Math.round(canvas.height * .5);
      $('fit-choice').hidden = $('fit-stage').hidden = canvas.hidden = false;
      submit.disabled = false;
    } catch (err) {
      if (ticket === epoch) error.textContent = err.message || 'Could not decode the image.';
    } finally {
      image?.close();
    }
  }
  dialog.addEventListener('cancel', e => { if (pending) e.preventDefault(); });
  dialog.addEventListener('close', () => {
    // A close event runs in a later task. A new import may already have
    // reopened this dialog and started decoding a different file.
    if (dialog.open) return;
    epoch++;
    form.reset();
    canvas.hidden = true;
    canvas.width = canvas.height = 1;
    error.textContent = '';
  });
  $('fit-cancel').addEventListener('click', () => dialog.close());
  input.addEventListener('change', () => preview(input.files[0]));
  form.addEventListener('submit', async e => {
    e.preventDefault();
    if (pending || canvas.hidden) return;
    const guides = manual.checked ? { ...rows(), threshold: $('fit-faint').checked ? 6 : 10 } : null;
    if (guides && guides.cap + 2 > guides.fill) {
      error.textContent = 'Place the liquid line below the cap.';
      return;
    }
    lock(true);
    error.textContent = '';
    try {
      const png = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
      if (!png) throw Error('Could not prepare the photo.');
      await accept(png, $('fit-height').valueAsNumber, guides);
      dialog.close();
      // The mobile opener sits below the scene and is now in a hidden tab.
      const view = $('viewport');
      view.focus({ preventScroll: true });
      view.scrollIntoView({ block: 'nearest' });
    } catch (err) {
      error.textContent = err.message;
    } finally {
      lock(false);
    }
  });
  return file => {
    form.reset();
    dialog.showModal();
    preview(file);
  };
}
