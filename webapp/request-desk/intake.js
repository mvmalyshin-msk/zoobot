const intakeQueue = new Map();

const matchingFees = {'Эконом': 99, 'Комфорт': 199, 'Профессиональный': 299};

function priceOptions(order) {
  return Object.entries(matchingFees).map(([tier, fee]) => {
    const total = order.rate === null ? null : order.rate + fee;
    return {tier, fee, total, basis: money(fee) + ' за подбор один раз за заказ. ' +
      (total === null ? 'Работа исполнителя — после подтверждения ставки.' : 'Учебный итог: ' + money(total) + '.')};
  });
}

function enqueueIntake(order) {
  if (intakeQueue.has(order.id)) return intakeQueue.get(order.id);
  const item = state.get(order.id);
  const options = priceOptions(order);
  const terms = item.terms;
  const job = {status: 'queued', options, terms, text: ''};
  intakeQueue.set(order.id, job);
  const example = order.screenshot
    ? 'Виктория, здравствуйте! Меня зовут Максим, я представляю «Зооконсьерж». Подберём зооняню, которая покормит вашу кошку и уберёт лоток за четыре визита: 11 декабря вечером, 12 декабря утром и вечером, 13 декабря утром. Стоимость визитов подтвердим после ответа исполнителя. Подбор по Эконому — 99 ₽ за заказ. Подскажите, достаточно ли 30 минут на визит и в какие часы удобнее приходить?\n\nСайт: https://zookonsierz-maksimvasilevich.msk1.amvera.tech/'
    : order.client + ', здравствуйте! Получили вашу заявку. Уточним следующие условия:\n'
    + terms + '\n\n' + options.map(option => option.tier + ': '
      + (option.total === null ? 'рассчитаем после уточнения условий' : money(option.total) + ' предварительно')).join('\n')
    + '\n\nПодскажите, всё ли верно?';
  job.promise = draftWithAI('intake', {
    terms, client: order.client, options, referenceOnly: !!order.screenshot,
    pricing_selection: order.screenshot ? {service:'sitter_30', units:order.visits, area:order.area, unit:'визит 30 минут'} : null,
    market: 'Нет подтверждённых рыночных данных',
  }, example).then(text => {
    job.status = 'ready';
    job.text = text;
    if (item.terms === terms && !item.proposal && !item.agreed) {
      item.proposal = text;
      item.proposedTerms = terms;
    }
  }).catch(error => {
    job.status = 'error';
    job.error = error.message;
  }).finally(() => {
    if (active?.id === order.id && !item.agreed && get('intake-status')) refreshIntake(order, item);
  });
  return job;
}

function refreshIntake(order, item) {
  const job = intakeQueue.get(order.id);
  get('intake-status').textContent = job.status === 'ready'
    ? (location.protocol === 'file:' ? 'Учебный черновик готов.' : 'Агент подготовил черновик.')
    : job.status === 'error' ? job.error : 'Агент разбирает входящую заявку…';
  get('retry-intake').hidden = job.status !== 'error';
  if (!get('proposal').value && item.proposal) {
    get('proposal').value = item.proposal;
    get('agree').disabled = item.terms !== item.proposedTerms;
  }
}
