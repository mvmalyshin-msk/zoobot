const signup = document.getElementById('signup');
const order = document.getElementById('order');
const feedback = document.getElementById('feedback');
let nonce = crypto.randomUUID();

function openForm() {
  signup.hidden = true;
  order.hidden = false;
}

async function submitBeta(event, route, extra, onSuccess) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button');
  button.disabled = true;
  try {
    const body = {...Object.fromEntries(new FormData(form)), ...extra};
    const response = await fetch('/request-desk/api/' + route, {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    onSuccess(data);
  } catch (error) {
    feedback.textContent = error.message || 'Не удалось сохранить данные.';
  } finally {
    button.disabled = false;
  }
}

signup.onsubmit = event => submitBeta(event, 'register', {}, () => {
  openForm();
  feedback.textContent = 'Профиль создан. Можно заполнить заявку.';
});
order.onsubmit = event => submitBeta(event, 'requests', {nonce}, data => {
  feedback.textContent = 'Заявка №' + data.id + ' сохранена в бете.';
  order.reset();
  nonce = crypto.randomUUID();
});
