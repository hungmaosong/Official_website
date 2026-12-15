// The same live pickup selector is used by registration, profile and checkout.
window.createStorePicker = function (id, useDefault = false) {
  const root = document.getElementById(id);
  const keys = ['city', 'area', 'road', 'id'];
  const labels = ['縣市', '鄉鎮市區', '路段', '取貨門市'];
  const status = document.createElement('small');
  status.className = 'code-status';
  status.setAttribute('role', 'status');
  const retry = document.createElement('button');
  retry.type = 'button';
  retry.className = 'btn btn-outline-info btn-sm mt-2';
  retry.textContent = '重新查詢';
  retry.hidden = true;
  const grid = document.createElement('div');
  grid.className = 'store-grid';
  root.replaceChildren(grid, status, retry);
  const fields = labels.map((label, i) => {
    const select = document.createElement('select');
    select.className = 'form-select';
    select.id = id + '-' + keys[i];
    select.setAttribute('aria-label', label);
    select.required = true;
    grid.append(select);
    return select;
  });

  let saved = null;
  if (useDefault) {
    try { saved = JSON.parse(localStorage.getItem('userStoreChoice')); } catch {}
  }
  let pending;
  let retryLevel = 0;
  function message(text, error = false) {
    status.textContent = text;
    status.dataset.error = String(error);
  }
  function clearFrom(index) {
    for (let i = index; i < fields.length; i++) {
      fields[i].disabled = true;
      fields[i].replaceChildren(new Option('選擇' + labels[i], ''));
    }
  }
  function showAddress() {
    message(fields[3].selectedOptions[0]?.dataset.address || '請選擇可取貨的門市。');
  }
  async function load(index, preset = null) {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    retry.hidden = true;
    retryLevel = index;
    clearFrom(index);
    if (index && !fields[index - 1].value) {
      message('請依序選擇縣市、鄉鎮市區、路段及門市。');
      return;
    }
    message('正在查詢' + labels[index] + '…');
    const query = new URLSearchParams();
    for (let i = 0; i < index; i++) query.set(keys[i], fields[i].value);
    try {
      const response = await fetch(window.KCG_CONFIG.API_BASE + '/api/stores/711?' + query, {
        cache: 'no-store', signal: controller.signal,
      });
      const result = await response.json();
      if (controller.signal.aborted) return;
      if (!response.ok || !Array.isArray(result.data)) throw new Error();
      if (!result.data.length) {
        message('目前查無可取貨的門市，請改選其他地區或路段。', true);
        retry.hidden = false;
        return;
      }
      const select = fields[index];
      for (const item of result.data) {
        const text = item.address ? item.label + ' · ' + item.address : item.label;
        const option = new Option(text, item.value);
        if (item.address) option.dataset.address = item.address;
        select.add(option);
      }
      select.disabled = false;
      if (preset) {
        select.value = preset[keys[index]];
        if (!select.value) {
          select.value = '';
          message('原本的取貨門市已無法選用，請重新選擇。', true);
          return;
        }
        if (index === 3) showAddress();
        else await load(index + 1, preset);
      } else if (!index && useDefault && localStorage.getItem('userStore')) {
        message('舊版門市需重選。原設定為 ' + localStorage.getItem('userStore'));
      } else {
        message(index === 3 ? '只列出目前可取貨的門市。' : '請選擇' + labels[index] + '。');
      }
    } catch {
      if (controller.signal.aborted) return;
      message('暫時無法取得 7-ELEVEN 門市資料，請稍後再試。', true);
      retry.hidden = false;
    }
  }
  fields.forEach((select, index) => select.addEventListener('change', () => {
    if (index === 3) showAddress();
    else load(index + 1);
  }));
  retry.addEventListener('click', () => load(retryLevel));
  load(0, saved);
  return {
    value() {
      const missing = fields.find((field) => field.disabled || !field.value);
      if (missing) {
        if (!missing.disabled) missing.reportValidity();
        else if (!retry.hidden) retry.focus();
        status.scrollIntoView({ block: 'nearest' });
        return null;
      }
      return Object.fromEntries(keys.map((key, i) => [key, fields[i].value]));
    },
    refresh() {
      load(3);
      fields[3].scrollIntoView({ block: 'center' });
    },
  };
};
