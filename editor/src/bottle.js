// The file and its metadata stay in the browser. Only normalized, bounded
// pixels are sent to the local editor. No network service or account.
const $ = id => document.getElementById(id);

export function bottleDialog(accept) {
  const dialog = $('fit-dialog'), form = $('fit-form'), canvas = $('fit-photo');
  const input = $('fit-file'), error = $('fit-error'), submit = $('fit-submit');
  let pending = false, epoch = 0;

  function lock(value) {
    pending = value;
    $('fit-cancel').disabled = $('fit-height').disabled = input.disabled = value;
    submit.disabled = value || canvas.hidden;
    submit.textContent = value ? 'Fitting…' : 'Create bottle';
  }
  async function preview(file) {
    const ticket = ++epoch;
    error.textContent = '';
    canvas.hidden = true;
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
      canvas.hidden = false;
      submit.disabled = false;
    } catch (err) {
      if (ticket === epoch) error.textContent = err.message || 'Could not decode the image.';
    } finally {
      image?.close();
    }
  }
  dialog.addEventListener('cancel', e => { if (pending) e.preventDefault(); });
  dialog.addEventListener('close', () => {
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
    lock(true);
    error.textContent = '';
    try {
      const png = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
      if (!png) throw Error('Could not prepare the photo.');
      await accept(png, $('fit-height').valueAsNumber);
      dialog.close();
    } catch (err) {
      error.textContent = err.message;
    } finally {
      lock(false);
    }
  });
  return file => {
    dialog.showModal();
    preview(file);
  };
}
