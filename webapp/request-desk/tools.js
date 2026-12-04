const sceneProfiles = [
  {name:'Ольга С.', area:'Алтуфьево', breeds:['сфинкс'], price:450, rating:'4,9 · 18 оценок', evidence:'В анкете указаны визиты к сфинксам и фотоотчёт.'},
  {name:'Нина Л.', area:'Бибирево', breeds:['британская короткошёрстная'], price:550, rating:'5,0 · 6 оценок', evidence:'В анкете указан опыт с британскими кошками.'},
  {name:'Елена В.', area:'Алтуфьево', breeds:[], price:400, rating:'Рейтинг не указан', evidence:'Указан уход за кошками. Породный опыт требуется уточнить.'},
];

function saveDeskMessage(item, side, text) {
  if (item.messages[side].at(-1)?.text !== text) item.messages[side].push({kind:'Черновик', text});
}

function renderDeskTools(order, item) {
  const panel = get('desk-tools');
  panel.innerHTML = `<div class="actions desk-nav" aria-label="Разделы заявки">
    <button data-tab="order">Заявка</button>
    <button data-tab="analysis">Анализ и рынок</button>
    <button data-tab="client">Чат с клиентом</button>
    <button data-tab="provider">Чат с исполнителем</button>
  </div><section id="desk-tool-body" class="panel" hidden></section>`;
  for (const button of panel.querySelectorAll('button[data-tab]')) {
    button.onclick = () => { item.tab = button.dataset.tab; showDeskTool(order, item); };
  }
  showDeskTool(order, item);
}

function showDeskTool(order, item) {
  const tab = item.tab || 'order';
  for (const button of get('desk-tools').querySelectorAll('button[data-tab]')) {
    button.setAttribute('aria-pressed', button.dataset.tab === tab);
  }
  const body = get('desk-tool-body');
  body.hidden = tab === 'order';
  get('workflow').hidden = tab !== 'order';
  if (tab === 'analysis') showScene(order, item, body);
  if (tab === 'client' || tab === 'provider') showDeskChat(item, tab, body);
}

function showDeskChat(item, side, body) {
  body.innerHTML = `<h3></h3><p class="muted" id="chat-status"></p>
    <label>Канал <select id="chat-channel"><option>Telegram</option><option>WhatsApp</option><option>Авито</option><option>СМС</option><option>Профи.ру</option><option>Чат сайта</option></select></label>
    <div id="chat-log"></div><label>Ответ из переписки<textarea id="chat-input"></textarea></label>
    <div class="actions"><button id="save-reply">Добавить ответ</button><button id="save-draft">Взять текущий черновик</button></div>
    <details><summary>Подготовить переход в мессенджер</summary>
      <label>Получатель<input id="messenger-recipient" placeholder="Подтверждённый контакт или чат"></label>
      <label>Текст для отправки<textarea id="messenger-message"></textarea></label>
      <div class="actions"><button id="prepare-messenger">Проверить переход</button><button id="copy-message">Скопировать текст</button></div>
      <div id="messenger-result" role="status"></div>
    </details>`;
  body.querySelector('h3').textContent = side === 'client' ? 'Переписка с клиентом' : 'Переписка с исполнителем';
  get('chat-status').textContent = 'Учебная история. Ответы добавляются вручную.';
  const channelKey = side + 'Channel';
  get('chat-channel').value = item[channelKey] || 'Telegram';
  get('chat-channel').onchange = event => { item[channelKey] = event.target.value; };
  for (const row of item.messages[side]) {
    const message = document.createElement('p');
    message.className = 'note';
    message.textContent = row.kind + ' · ' + row.text;
    get('chat-log').append(message);
  }
  const latest = [...item.messages[side]].reverse().find(row => row.kind === 'Черновик');
  get('messenger-message').value = latest?.text || '';
  get('prepare-messenger').onclick = () => {
    const result = get('messenger-result');
    result.replaceChildren();
    const text = get('messenger-message').value.trim();
    const channel = get('chat-channel').value;
    const url = messengerLink(channel, get('messenger-recipient').value, text);
    if (!url) {
      result.textContent = 'Проверьте адресата и текст. Telegram принимает имя пользователя, WhatsApp — телефон с кодом страны, Авито — ссылку на существующий чат.';
      return;
    }
    const link = document.createElement('a');
    link.href = url;
    link.rel = 'noopener noreferrer';
    link.target = '_blank';
    link.textContent = 'Открыть чат в ' + channel;
    result.append(link);
  };
  get('copy-message').onclick = async () => {
    try {
      await navigator.clipboard.writeText(get('messenger-message').value);
      get('messenger-result').textContent = 'Текст скопирован.';
    } catch {
      get('messenger-message').select();
      get('messenger-result').textContent = 'Текст выделен для копирования.';
    }
  };
  get('save-reply').onclick = () => {
    const text = get('chat-input').value.trim();
    if (!text) return;
    item.messages[side].push({kind:'Ответ · ' + get('chat-channel').value, text});
    showDeskChat(item, side, body);
  };
  get('save-draft').onclick = () => {
    const draft = side === 'client' ? item.proposal : item.requests[item.channel + ' / ' + item.provider];
    if (!draft) { get('chat-status').textContent = 'Сначала подготовьте черновик во вкладке «Заявка».'; return; }
    saveDeskMessage(item, side, draft);
    showDeskChat(item, side, body);
  };
}

function messengerLink(channel, recipient, text) {
  const target = recipient.trim();
  if (!text) return '';
  if (channel === 'СМС') {
    const phone = target.replace(/[\s()-]/g, '');
    return /^\+[1-9]\d{9,14}$/.test(phone) ? 'sms:' + phone + '?&body=' + encodeURIComponent(text) : '';
  }
  if (channel === 'Профи.ру') {
    try {
      const url = new URL(target);
      return url.origin === 'https://profi.ru' && !url.username && !url.password ? url.href : '';
    } catch { return ''; }
  }
  if (channel === 'WhatsApp') {
    const phone = target.replace(/[\s()+-]/g, '');
    return /^[1-9]\d{9,14}$/.test(phone) ? 'https://wa.me/' + phone + '?text=' + encodeURIComponent(text) : '';
  }
  if (channel === 'Telegram') {
    const username = target.replace(/^@/, '');
    return /^[a-z][a-z0-9_]{4,31}$/i.test(username)
      ? 'https://t.me/' + username + '?text=' + encodeURIComponent(text) : '';
  }
  if (channel === 'Авито') {
    try {
      const url = new URL(target);
      if (url.protocol === 'https:' && ['www.avito.ru', 'avito.ru'].includes(url.hostname)
          && !url.username && !url.password && !url.port && url.pathname.startsWith('/profile/messenger')) return url.href;
    } catch { return ''; }
  }
  return '';
}

function showScene(order, item, body) {
  body.innerHTML = `<h3>Разбор заявки и поиск по анкетам</h3>
    <label>Текст заявки<textarea id="scene-text"></textarea></label>
    <label>Нужный опыт с породой<input id="scene-breed" placeholder="Например, сфинкс"></label>
    <button id="scene-run" class="primary">Разобрать и подобрать</button>
    <p id="scene-status" role="status"></p><p id="scene-summary"></p>
    <div id="scene-offers"></div>`;
  get('scene-text').value = item.sceneText ?? item.terms;
  get('scene-breed').value = item.sceneBreed ?? '';
  get('scene-text').oninput = event => { item.sceneText = event.target.value; };
  get('scene-breed').oninput = event => { item.sceneBreed = event.target.value; };
  get('scene-run').onclick = async event => {
    const terms = get('scene-text').value.trim();
    if (!terms) { get('scene-text').focus(); return; }
    const breed = get('scene-breed').value.trim().toLowerCase();
    const candidates = location.protocol === 'file:' && order.screenshot ? sceneProfiles.filter(profile => !breed || profile.breeds.includes(breed)) : [];
    const output = get('scene-offers');
    output.replaceChildren();
    const label = document.createElement('p');
    if (candidates.length) {
      const prices = candidates.map(candidate => candidate.price);
      const range = prices.length === 1 ? money(prices[0]) :
        money(Math.min(...prices)) + ' — ' + money(Math.max(...prices));
      label.textContent = 'Учебная выборка: ' + range +
        ' за визит. Доступность и цену за весь заказ нужно подтвердить.';
    } else if (location.protocol !== 'file:') {
      label.textContent = 'Для разбора будет использована настроенная выгрузка рынка.';
    } else {
      label.textContent = 'В учебных анкетах подходящий опыт не найден. Нужно расширить источники или уточнить требования.';
    }
    output.append(label);
    for (const candidate of candidates) {
      const row = document.createElement('p');
      row.className = 'note';
      row.textContent = [candidate.name, candidate.area, money(candidate.price) + ' за визит',
        candidate.rating, candidate.evidence].join(' · ');
      output.append(row);
    }
    const field = get('scene-summary');
    const example = order.screenshot
      ? 'На скрине четыре визита: 11 декабря вечером, 12 декабря утром и вечером, 13 декабря утром. Нужны кормление и уборка лотка. Порода не указана. ' +
        (breed ? 'По вашему уточнению ищем опыт с породой «' + breed + '».' : 'Уточните породу, длительность и точные часы.')
      : 'Сверьте услугу, график, район и требования к исполнителю с исходной заявкой.';
    const result = await prepare(event.currentTarget, get('scene-status'), 'scene',
      {terms, breed, candidateEvidence:candidates,
        pricing_selection:order.screenshot ? {service:'sitter_30', area:order.area, unit:'визит 30 минут'} : null}, example);
    if (result && field.isConnected) field.textContent = result;
  };
}

const demoBands = [
  {tier:'Эконом', range:[400,500], count:2, criteria:'Базовый уход по чек-листу'},
  {tier:'Комфорт', range:[550,700], count:2, criteria:'Опыт ухода за кошками и регулярный отчёт'},
  {tier:'Профессиональный', range:[800,1050], count:2, criteria:'Подтверждённый профильный опыт под задачу'},
];

async function showMarketBands(container, order, item) {
  const localExample = location.protocol === 'file:' && order.screenshot && !item.sceneBreed?.trim();
  container.innerHTML = '<p class="muted" role="status"></p><dl id="tier-summary"></dl>';
  const status = container.firstElementChild;
  const list = container.lastElementChild;
  const context = order.screenshot ? 'Алтуфьево · 30 минут для сравнения · 4 визита' : order.place;
  const breed = item.sceneBreed?.trim();
  status.textContent = context + (breed ? ' · опыт с породой «' + breed + '»' : '') + ' · проверяем выборку';
  let rows = localExample ? demoBands : demoBands.map(row => ({...row, range:null, count:0}));
  let origin = localExample ? 'учебные цены для демонстрации' : 'сопоставимых ставок пока нет';
  if (location.protocol !== 'file:' && order.screenshot) {
    try {
      const response = await fetch('/request-desk/api/market-bands?' + new URLSearchParams({service:'sitter_30', area:order.area, unit:'визит 30 минут', breed:breed || ''}));
      if (!response.ok) throw new Error('market unavailable');
      rows = await response.json();
      origin = rows.some(row => row.count) ? 'из настроенной выгрузки' : 'сопоставимых ставок пока нет';
    } catch {
      origin = 'выгрузка рынка недоступна';
    }
  }
  status.textContent = context + (breed ? ' · опыт с породой «' + breed + '»' : '') + ' · ' + origin;
  for (const row of rows) {
    const group = document.createElement('div');
    const tier = document.createElement('dt');
    const price = document.createElement('dd');
    const detail = document.createElement('small');
    tier.textContent = row.tier;
    price.textContent = row.count >= 2 ? row.range.map(money).join(' – ') + ' за визит'
      : row.count === 1 ? money(row.range[0]) + ' за визит · одна ставка' : 'Недостаточно данных';
    if (row.count && order.visits) {
      detail.textContent = row.range.map(rate => money(rate * order.visits)).filter((value,i,all) => all.indexOf(value) === i).join(' – ')
        + ' за ' + order.visits + ' визита';
      if (row.count > 1) detail.textContent += ' · ставок в выборке: ' + row.count;
    }
    group.append(tier, price, detail);
    for (const offer of row.offers || []) {
      const source = document.createElement('a');
      source.className = 'market-source';
      source.href = offer.url;
      source.rel = 'noopener noreferrer';
      source.target = '_blank';
      source.textContent = 'Источник · ' + offer.checked_on;
      group.append(source);
    }
    list.append(group);
  }
}
