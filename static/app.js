// Small browser-side helpers; all important checks are repeated on the server.
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('[data-print]').forEach((button) => {
    button.addEventListener('click', () => window.print());
  });

  document.querySelectorAll('form[data-confirm]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  document.querySelectorAll('form[data-validate]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      const emptyRequired = [...form.querySelectorAll('[required]')].find((field) => {
        return field.type === 'submit' ? false : field.value.trim() === '';
      });
      if (emptyRequired) {
        event.preventDefault();
        emptyRequired.focus();
        emptyRequired.reportValidity();
      }
    });
  });

  document.querySelectorAll('button[value="publish_report"]').forEach((button) => {
    button.addEventListener('click', (event) => {
      if (!window.confirm('Publish these results and recommendations to the farmer?')) {
        event.preventDefault();
      }
    });
  });
});
