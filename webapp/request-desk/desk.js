const orders = [];
function initialState(order) {
  return {
  terms: [order.service, order.pet, order.place, order.time, order.care].join('\n'),
  proposal: '', proposedTerms: '', agreed: '', channel: 'База исполнителей', requests: {}, provider: '', searching: false, total: '', clientTime: '', tier: 'Эконом', messages: {client:[], provider:[]}, confirmation: null, approved: false,
  };
}
const state = new Map(orders.map(order => [order.id, initialState(order)]));
const get = id => document.getElementById(id);
let active = orders[0];
let betaAdminKey = '';
const money = amount => amount.toLocaleString('ru-RU') + ' ₽';

function renderInbox() {
  get('inbox').replaceChildren();
  for (const order of orders.filter(order => !get('source').value || order.source === get('source').value)) {
    const button = document.createElement('button');
    button.className = 'inbox-item';
    button.setAttribute('aria-pressed', order === active);
    button.textContent = order.title;
    const caption = document.createElement('small');
    caption.textContent = order.source + ' · ' + (state.get(order.id).approved ? 'Готово к отправке' : state.get(order.id).confirmation ? 'Сверка сторон' : state.get(order.id).agreed ? 'Подбор исполнителя' : 'Условия с клиентом');
    button.append(caption);
    button.onclick = () => { active = order; render(); get('case-title').focus(); };
    get('inbox').append(button);
  }
}

function render() {
  renderInbox();
  if (!active) {
    get('case').innerHTML = '<h2 id="case-title">Входящих заявок пока нет</h2>';
    return;
  }
  const order = active;
  const item = state.get(order.id);
  const fields = [['Клиент', order.client], ['Телефон', order.phone], ['Услуга', order.service],
    ['Питомец', order.pet], ['Адрес / маршрут', order.place], ['Когда нужно', order.time], ['Комментарий', order.care]];
  get('case').innerHTML = '<p class="muted"></p><h2 id="case-title" tabindex="-1"></h2><details open><summary>Исходная заявка</summary><dl></dl></details>';
  get('case').querySelector('p').textContent = order.source + ' · ' + order.id;
  get('case-title').textContent = order.title;
  if (order.betaId) {
    const save = document.createElement('button');
    save.type = 'button';
    save.textContent = 'Сохранить работу';
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    get('case').append(save, status);
    save.onclick = async () => {
      save.disabled = true;
      try {
        const {revision = 0, ...workspace} = item;
        const response = await fetch('/request-desk/api/workspace', {
          method:'POST', headers:{'Content-Type':'application/json', Authorization:'Bearer ' + betaAdminKey},
          body:JSON.stringify({id:order.betaId, revision, workspace}),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error);
        item.revision = result.revision;
        status.textContent = 'Работа сохранена.';
      } catch (error) {
        status.textContent = error.message || 'Не удалось сохранить работу.';
      } finally {
        save.disabled = false;
      }
    };
  }
  renderDeskTools(order, item);
  for (const [label, value] of fields) {
    const term = document.createElement('dt');
    const data = document.createElement('dd');
    term.textContent = label;
    data.textContent = value;
    const group = document.createElement('div');
    group.append(term, data);
    get('case').querySelector('dl').append(group);
  }
  get('customer-step').toggleAttribute('aria-current', !item.agreed);
  get('provider-step').toggleAttribute('aria-current', !!item.agreed && !item.confirmation);
  get('sync-step').toggleAttribute('aria-current', !!item.confirmation);
  if (item.agreed) showProviders(item);
  else showCustomer(order, item);
}

function showCustomer(order, item) {
  get('workflow').innerHTML = `<div class="panel">
    <h3>Ставки исполнителей по заявке</h3>
    <p id="intake-status" role="status"></p><button id="retry-intake" hidden>Повторить разбор</button>
    <div id="market-bands"></div>
    <div id="basis" class="note"></div><div id="reference"></div>
    <label>Условия для предложения<textarea id="terms"></textarea></label>
    <p class="muted">Уточните даты, адрес и задачу по итогам разговора с клиентом.</p>
    <div class="actions"><button id="generate" class="primary">Подготовить с ИИ</button></div>
    <details><summary>Черновик для клиента</summary><label>Текст для клиента<textarea id="proposal" placeholder="Здесь появится черновик"></textarea></label></details>
    <label>График, согласованный с клиентом<input id="client-time"></label>
    <label>Тариф подбора<select id="tier"><option>Эконом</option><option>Комфорт</option><option>Профессиональный</option></select></label>
    <label>Согласованная сумма для клиента, ₽<input id="total" type="number" min="0" step="1" placeholder="Если уже согласовали"></label>
    <div class="actions"><button id="agree">Клиент согласовал условия</button></div><p id="status" role="status"></p>
  </div>`;
  get('basis').textContent = order.screenshot
    ? 'Разбор скрина: четыре визита за три дня. 30 минут — предложение для согласования. Порода на скрине не указана.'
    : order.rate === null
    ? 'Стоимость работы уточняется у исполнителя.'
    : 'Для проверки цены сравните предложения на часовой визит в нужном районе.';
  enqueueIntake(order);
  showMarketBands(get('market-bands'), order, item);
  get('retry-intake').onclick = () => {
    intakeQueue.delete(order.id);
    enqueueIntake(order);
    refreshIntake(order, item);
  };
  if (order.screenshot) {
    get('reference').innerHTML = `<details><summary>Четыре результата по примеру DeepSeek</summary>
      <dl><div><dt>Первый отклик</dt><dd>Короткое сообщение клиенту в поле ниже. Уточняет длительность и время визитов.</dd></div>
      <div><dt>Варианты для клиента</dt><dd>Ставку за четыре визита подтверждает исполнитель.</dd></div>
      <div><dt>Расчёт для владельца</dt><dd>Цена исполнителя за четыре визита плюс сбор по выбранному тарифу.</dd></div>
      <div><dt>Подбор и запрос</dt><dd>Алтуфьево, Бибирево, Отрадное. Проверьте доступность на все четыре окна, опыт ухода за кошками и ставку за весь заказ.</dd></div></dl>
    </details>`;
  }
  get('terms').value = item.terms;
  get('proposal').value = item.proposal;
  get('agree').disabled = item.terms !== item.proposedTerms;
  get('terms').oninput = event => {
    item.terms = event.target.value;
    get('status').textContent = 'Условия изменились. Обновите текст перед согласованием.';
    get('agree').disabled = true;
  };
  get('proposal').oninput = event => {
    item.proposal = event.target.value;
    item.proposedTerms = item.terms;
    get('agree').disabled = !item.proposal.trim();
  };
  refreshIntake(order, item);
  get('client-time').value = item.clientTime || order.time;
  get('tier').value = item.tier;
  get('tier').onchange = event => {
    item.tier = event.target.value;
    item.total = '';
    item.proposedTerms = '';
    render();
  };
  get('total').value = item.total;
  if (order.screenshot) {
    const example = document.createElement('button');
    example.textContent = 'Заполнить учебное согласование';
    example.onclick = () => {
      get('client-time').value = order.time;
      get('total').value = String(1800 + matchingFees[item.tier]);
      item.total = String(1800 + matchingFees[item.tier]);
      get('status').textContent = 'Учебный ответ клиента: четыре визита за ' + money(Number(item.total)) + '.';
    };
    get('agree').before(example);
  }
  get('total').oninput = event => { item.total = event.target.value; };
  get('generate').onclick = async () => {
    if (!item.terms.trim()) { get('terms').focus(); return; }
    const pricing = order.rate !== null && item.terms === [order.service, order.pet, order.place, order.time, order.care].join('\n')
      ? 'Предварительная стоимость — ' + money(order.rate + matchingFees[item.tier]) + ' за визит. Итог подтвердим после ответа исполнителя.'
      : 'Подтвердим стоимость после проверки условий и ответа исполнителя.';
    const terms = item.terms;
    const example = order.client + ', здравствуйте! Предлагаю согласовать условия заявки:\n' + terms.trim()
      + '\n\n' + pricing + ' Всё верно?';
    const text = await prepare(get('generate'), get('status'), 'client',
      {client: order.client, terms, pricing}, example);
    if (!text || state.get(active.id) !== item || get('terms')?.value !== terms) return;
    item.proposal = text;
    get('proposal').value = item.proposal;
    item.proposedTerms = item.terms;
    get('agree').disabled = false;

  };
  get('agree').onclick = () => {
    if (!item.proposal.trim() || !item.terms.trim() || item.terms !== item.proposedTerms) {
      get('status').textContent = 'Сначала заполните условия и подготовьте текст для клиента.';
      return;
    }
    if (!get('client-time').value.trim()) { get('client-time').focus(); return; }
    item.clientTime = get('client-time').value.trim();
    item.agreed = item.terms.trim();
    render();
    get('find').focus();
  };
}

function showProviders(item) {
  get('workflow').innerHTML = `<div class="panel">
    <h3>Согласованные условия</h3><div class="note" id="agreed"></div>
    <details><summary>Текст предложения клиенту</summary><p id="approved-proposal"></p></details>
    <div class="actions"><button id="edit">Вернуться к условиям</button></div>
  </div><div class="panel">
    <h3>Подбор исполнителя</h3>
    <label>Где искать <select id="channel"><option>База исполнителей</option><option>Авито</option><option>Профи.ру</option><option>Другая площадка</option></select></label>
    <button id="find" class="primary">Найти исполнителей</button>
    <div id="matches" aria-live="polite"></div><div id="request"></div>
  </div><div id="sync"></div>`;
  for (const [id, value] of [['agreed', item.agreed], ['approved-proposal', item.proposal]]) {
    get(id).textContent = value;
    get(id).style.whiteSpace = 'pre-line';
  }
  get('edit').onclick = () => {
    item.agreed = ''; item.searching = false; item.provider = ''; item.requests = {}; item.confirmation = null; item.approved = false;
    render();
    get('terms').focus();
  };
  get('channel').value = item.channel;
  get('channel').onchange = event => {
    item.channel = event.target.value; item.provider = ''; item.searching = false; item.confirmation = null; item.approved = false;
    showSync(item);
    get('matches').replaceChildren(); get('request').replaceChildren();
  };
  get('find').onclick = () => { item.searching = true; showMatches(item); };
  if (item.searching) showMatches(item);
  showSync(item);
}

async function showMatches(item) {
  const matches = get('matches');
  matches.replaceChildren();
  if (item.channel === 'База исполнителей') {
    const order = active;
    const category = Object.entries({sitter:/нян|визит/i, boarding:/передерж|гостиниц/i, walk:/выгул/i, taxi:/такси|перевоз/i})
      .find(([, pattern]) => pattern.test(order.service))?.[0];
    const query = new URLSearchParams({category:category || '', place:order.area});
    const message = document.createElement('p');
    message.textContent = 'Проверяю базу исполнителей…';
    matches.append(message);
    let candidates;
    try {
      const response = await fetch('/request-desk/api/providers?' + query);
      if (!response.ok) throw new Error();
      candidates = await response.json();
    } catch {
      message.textContent = 'База исполнителей сейчас недоступна.';
      return;
    }
    if (!matches.isConnected || active !== order || item.channel !== 'База исполнителей') return;
    message.textContent = candidates.length
      ? 'Совпадение по услуге и району. Опыт с породой, даты и ставку нужно подтвердить.'
      : 'Совпадений по услуге и району не найдено. Проверьте адрес или выберите внешнюю площадку.';
    for (const candidate of candidates) {
      candidate.notes = candidate.rate ? 'Ставка в анкете: ' + money(candidate.rate) + ' за заказ. Требует подтверждения.'
        : 'Фиксированная ставка в анкете не указана.';
    }
    if (candidates.length) {
      const review = document.createElement('button');
      review.textContent = 'Оценить кандидатов с ИИ';
      const explanation = document.createElement('p');
      explanation.setAttribute('role', 'status');
      review.onclick = async () => {
        const example = candidates.map(person => person.name + ' подходит по услуге и району. ' + person.notes).join(' ');
        const text = await prepare(review, explanation, 'match', {terms:item.agreed, candidates}, example);
        if (text) explanation.textContent = text;
      };
      matches.append(review, explanation);
    }
    for (const provider of candidates) {
      const row = document.createElement('div');
      row.className = 'match';
      const name = document.createElement('strong');
      name.textContent = provider.name + ' · ' + provider.area;
      const note = document.createElement('p');
      note.textContent = provider.notes;
      const button = document.createElement('button');
      button.textContent = 'Подготовить запрос';
      button.onclick = () => { item.providerNotes = provider.notes; selectProvider(item, provider.name); };
      row.append(name, note, button);
      matches.append(row);
    }
  } else {
    matches.innerHTML = '<p>Поиск на площадке вручную. Найденного исполнителя можно привязать к этой заявке.</p><div class="actions" id="market"></div><label>Имя или ссылка на профиль<input id="candidate"></label><button id="attach">Подготовить запрос</button>';
    const destination = { 'Авито': 'https://www.avito.ru/', 'Профи.ру': 'https://profi.ru/' }[item.channel];
    if (destination) {
      const link = document.createElement('a');
      link.className = 'link';
      link.href = destination; link.target = '_blank'; link.rel = 'noopener noreferrer';
      link.textContent = 'Открыть ' + item.channel;
      get('market').append(link);
    }
    get('attach').onclick = () => {
      const candidate = get('candidate').value.trim();
      if (!candidate) { get('candidate').focus(); return; }
      item.providerNotes = '';
      selectProvider(item, candidate);
    };
  }
  if (item.provider) showRequest(item);
}

function selectProvider(item, provider) {
  if (item.provider !== provider) { item.confirmation = null; item.approved = false; }
  item.provider = provider;
  showRequest(item);
  showSync(item);
}

function showRequest(item) {
  get('request').innerHTML = `<p class="muted" id="recipient"></p>
    <div class="actions"><button id="generate-request" class="primary">Подготовить запрос с ИИ</button></div>
    <label>Черновик для исполнителя<textarea id="provider-message"></textarea></label>
    <p id="request-status" role="status"></p>
    <form class="panel" id="provider-reply">
      <h3>Ответ исполнителя</h3>
      <label>Ставка за весь заказ, ₽<input id="provider-rate" type="number" min="0" step="1" required></label>
      <label>Подтверждённое время или даты<input id="provider-time" required></label>
      <label>Условия и оговорки исполнителя<textarea id="provider-notes" required></textarea></label>
      <label class="inline"><input id="scope" type="checkbox"> Исполнитель подтвердил весь состав услуги</label>
      <button>Зафиксировать ответ</button>
    </form>`;
  get('recipient').textContent = item.channel + ' · ' + item.provider;
  const provider = item.provider;
  const key = item.channel + ' / ' + provider;
  const providerTerms = item.agreed.replace(/(?:\+7|8)[\s(.-]*(?:\d[\s().-]*){10}/g, '').trim();
  get('provider-message').value = item.requests[key] || '';
  get('provider-message').oninput = event => { item.requests[key] = event.target.value; };
  get('generate-request').onclick = async event => {
    const example = 'Здравствуйте! Ищем исполнителя на заявку ' + active.id + '.\n' + providerTerms +
      '\n\nПодтвердите доступность, опыт по задаче и полную стоимость.';
    const text = await prepare(event.currentTarget, get('request-status'), 'provider',
      {terms:providerTerms, experience:item.providerNotes}, example);
    if (!text || state.get(active.id) !== item || item.provider !== provider) return;
    item.requests[key] = text;
    get('provider-message').value = text;
  };
  if (active.screenshot) {
    const example = document.createElement('button');
    example.type = 'button';
    example.textContent = 'Подставить учебный ответ исполнителя';
    example.onclick = () => {
      get('provider-rate').value = '1800';
      get('provider-time').value = item.clientTime;
      get('provider-notes').value = 'Кормление и уборка лотка. Все четыре визита подтверждены.';
      get('scope').checked = true;
    };
    get('provider-reply').prepend(example);
  }
  if (item.confirmation) {
    get('scope').checked = item.confirmation.scope;
    get('provider-rate').value = item.confirmation.rate;
    get('provider-time').value = item.confirmation.time;
    get('provider-notes').value = item.confirmation.notes;
  }
  get('provider-reply').onsubmit = event => {
    event.preventDefault();
    item.approved = false;
    item.confirmation = {scope: get('scope').checked, rate: Number(get('provider-rate').value),
      time: get('provider-time').value.trim(), notes: get('provider-notes').value.trim()};
    get('provider-step').removeAttribute('aria-current');
    get('sync-step').setAttribute('aria-current', 'step');
    renderInbox();
    showSync(item);
    get('sync-title').focus();
  };
}

function showSync(item) {
  const panel = get('sync');
  panel.replaceChildren();
  if (!item.confirmation) return;
  const confirmation = item.confirmation;
  const fee = matchingFees[item.tier];
  const total = item.total === '' ? null : Number(item.total);
  const sum = confirmation.rate + fee;
  const priceReady = total !== null && sum === total;
  const sameTime = confirmation.time.toLowerCase() === item.clientTime.toLowerCase();
  const ready = priceReady && sameTime && confirmation.scope;
  const verdict = [
    !priceReady ? 'Проверьте согласованную цену и ставку исполнителя.' :
      'Суммы совпали.',
    sameTime ? 'График совпал.' : 'График различается. Уточните даты и время.',
    confirmation.scope ? 'Состав услуги подтверждён.' : 'Исполнитель ещё не подтвердил весь состав.',
  ].join(' ');
  panel.innerHTML = `<section class="panel">
    <h3 id="sync-title" tabindex="-1">Сверка сторон</h3>
    <dl><div><dt>Клиент согласовал</dt><dd id="client-amount"></dd></div>
    <div><dt>Расчёт по ставке исполнителя</dt><dd id="provider-amount"></dd></div>
    <div><dt>График клиента</dt><dd id="agreed-time"></dd></div>
    <div><dt>График исполнителя</dt><dd id="confirmed-time"></dd></div>
    <div><dt>Условия исполнителя</dt><dd id="confirmed-notes"></dd></div></dl>
    <p id="verdict" class="note"></p>
    <button class="primary" id="generate-sync">Сверить условия с ИИ</button><p id="sync-status" role="status"></p>
    <label>Разбор совпадений и расхождений<textarea id="sync-message"></textarea></label>
    <div class="actions"><button id="finish" class="primary">Согласовать итог</button></div>
    <div id="final-messages"></div>
  </section>`;
  get('client-amount').textContent = total === null ? 'Сумма открыта' : money(total);
  get('provider-amount').textContent = money(confirmation.rate) + ' + ' + money(fee) + ' = ' + money(sum);
  get('agreed-time').textContent = item.clientTime;
  get('confirmed-time').textContent = confirmation.time;
  get('confirmed-notes').textContent = confirmation.notes;
  get('verdict').textContent = verdict;
  get('finish').disabled = !ready;
  get('finish').onclick = () => {
    item.approved = true;
    renderInbox();
    showFinal(item, total);
  };
  if (item.approved && ready) showFinal(item, total);
  get('generate-sync').onclick = async event => {
    const text = await prepare(event.currentTarget, get('sync-status'), 'sync',
      {clientTerms:item.agreed, providerTerms:confirmation, priceCheck:verdict, clientTotal:total, providerTotal:sum},
      verdict + ' Сверьте дату исполнителя (' + confirmation.time + ') с договорённостью и проверьте его оговорки: ' + confirmation.notes);
    if (text && item.confirmation === confirmation && state.get(active.id) === item) get('sync-message').value = text;
  };
}

function showFinal(item, total) {
  const panel = get('final-messages');
  panel.innerHTML = `<p class="note">Итог согласован. Проверьте два черновика перед отправкой.</p>
    <button id="final-client-button">Подготовить клиенту с ИИ</button>
    <label>Клиенту<textarea id="final-client"></textarea></label>
    <button id="final-provider-button">Подготовить исполнителю с ИИ</button>
    <label>Исполнителю<textarea id="final-provider"></textarea></label>
    <p id="final-status" role="status"></p>`;
  for (const [recipient, task, price] of [
    ['client', 'final_client', total], ['provider', 'final_provider', item.confirmation.rate],
  ]) {
    const terms = item.agreed;
    const time = item.clientTime;
    get('final-' + recipient + '-button').onclick = async event => {
      const field = get('final-' + recipient);
      const text = await prepare(event.currentTarget, get('final-status'), task, {terms, time, price},
        'Здравствуйте! Согласовали условия.\n' + terms + '\nГрафик: ' + time + '\nСумма за заказ: ' + money(price) + '.');
      if (text && field.isConnected) {
        field.value = text;
        saveDeskMessage(item, recipient, text);
      }
    };
  }
}

get('source').onchange = () => {
  const source = get('source').value;
  if (source && active?.source !== source) {
    const next = orders.find(order => order.source === source);
    if (!next) { get('inbox').textContent = 'Заявок из этого источника пока нет.'; return; }
    active = next;
  }
  render();
};
orders.forEach(enqueueIntake);
render();

if (location.protocol !== 'file:') {
  get('beta-inbox').hidden = false;
  get('beta-login').onsubmit = async event => {
    event.preventDefault();
    const status = get('beta-import-status');
    try {
      const key = get('beta-admin-key')?.value || '';
      const source = get('beta-origin')?.value;
      let importedId;
      if (source) {
        const id = Number(get('beta-origin-id').value);
        const imported = await fetch('/request-desk/api/import', {
          method:'POST', headers:{'Content-Type':'application/json', Authorization:'Bearer ' + key},
          body:JSON.stringify({source, id:String(id)}),
        });
        const payload = await imported.json();
        if (!imported.ok) throw new Error(payload.error);
        importedId = payload.id;
      }
      const response = await fetch('/request-desk/api/requests', {
        headers:{Authorization:'Bearer ' + key},
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      betaAdminKey = key;
      let added = 0;
      for (const row of result) {
        const id = 'Б-' + row.id;
        if (state.has(id)) {
          const existing = state.get(id);
          if ((row.revision || 0) > (existing.revision || 0)) Object.assign(existing, row.workspace, {revision:row.revision});
          continue;
        }
        const order = {id, betaId:row.id, source:row.source, title:row.service, client:row.name, phone:'Не запрашивался',
          service:row.service, pet:row.pet, place:row.area, area:row.area, time:row.schedule,
          care:row.care, rate:null, skill:row.service};
        orders.push(order);
        state.set(id, {...initialState(order), ...row.workspace, revision:row.revision || 0});
        enqueueIntake(order);
        added += 1;
      }
      const selectedId = importedId || result[0]?.id;
      const newest = orders.find(order => order.betaId === selectedId);
      get('source').value = newest?.source || 'Бета';
      if (newest) { active = newest; render(); }
      else get('inbox').textContent = 'Заявок беты пока нет.';
      status.textContent = 'Новых заявок: ' + added + '.';
    } catch (error) {
      status.textContent = error.message || 'Не удалось загрузить заявки.';
    } finally {
      if (get('beta-admin-key')) get('beta-admin-key').value = '';
    }
  };
}

if (get('beta-inbox')?.dataset.managed) {
  fetch('/request-desk/api/invitation').then(response => response.ok ? response.json() : null)
    .then(data => { if (data) get('beta-invite').textContent = 'Код приглашения: ' + data.code; }).catch(() => {});
  get('beta-login').requestSubmit();
}

async function refreshSiteInbox() {
  const panel = get('site-items');
  try {
    const response = await fetch('/request-desk/api/site-inbox');
    if (!response.ok) throw new Error();
    const rows = await response.json();
    panel.replaceChildren();
    if (!rows.length) panel.textContent = 'Входящих заявок пока нет.';
    for (const row of rows) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'inbox-item';
      button.textContent = '№' + row.id + ' · ' + row.service + ' · ' + [row.place, row.schedule].filter(Boolean).join(' · ');
      button.onclick = () => {
        get('beta-inbox').open = true;
        get('beta-origin').value = 'site';
        get('beta-origin-id').value = row.id;
        get('beta-login').requestSubmit();
      };
      panel.append(button);
    }
  } catch {
    panel.textContent = 'Не удалось прочитать заявки сайта.';
  }
}
if (get('site-items')) {
  refreshSiteInbox();
  setInterval(() => { if (!document.hidden) refreshSiteInbox(); }, 30000);
}
