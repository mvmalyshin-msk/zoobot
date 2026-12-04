async function draftWithAI(task, facts, example) {
  if (location.protocol === 'file:') return example;
  const response = await fetch('/request-desk/api/draft-ai', {
    method: 'POST', headers: {'Content-Type': 'application/json',
      ...(betaAdminKey ? {Authorization:'Bearer ' + betaAdminKey} : {})},
    body: JSON.stringify({task, facts}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result.text;
}

async function prepare(button, status, task, facts, example) {
  button.disabled = true;
  status.textContent = location.protocol === 'file:' ? 'Загружаю пример…' : 'ИИ анализирует данные…';
  try {
    const text = await draftWithAI(task, facts, example);
    status.textContent = location.protocol === 'file:' ? 'Учебный пример · текст можно отредактировать.' : 'ИИ подготовил черновик. Проверьте перед использованием.';
    return text;
  } catch (error) {
    status.textContent = error.message || 'Не удалось подготовить текст. Попробуйте ещё раз.';
    return null;
  } finally {
    button.disabled = false;
  }
}

