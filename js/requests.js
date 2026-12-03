document.querySelectorAll('[data-validate-request]').forEach((form) => {
  const controls = [...form.querySelectorAll('input[required], select[required]')];
  function validate(control) {
    control.setCustomValidity('');
    if (control.type === 'text' && !control.value.trim()) {
      control.setCustomValidity('This field is required. Enter more than spaces.');
    }
    if (control.type === 'number' && control.value && !/^[0-9]{4}$/.test(control.value)) {
      control.setCustomValidity('Enter a four-digit whole year.');
    }
    const message = control.validationMessage;
    document.getElementById(`${control.id}-error`).textContent = message;
    control.setAttribute('aria-invalid', String(Boolean(message)));
  }
  controls.forEach((control) => {
    control.addEventListener('blur', () => validate(control));
    control.addEventListener('input', () => validate(control));
    control.addEventListener('invalid', () => validate(control));
  });
  form.addEventListener('submit', (event) => {
    controls.forEach(validate);
    if (!form.reportValidity()) { event.preventDefault(); return; }
    form.querySelector('button[type="submit"]').disabled = true;
  });
  window.addEventListener('pageshow', () => {
    form.querySelector('button[type="submit"]').disabled = false;
  });
});
