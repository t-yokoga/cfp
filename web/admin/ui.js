export const main = document.querySelector('main');
export const nowYear = new Date().getUTCFullYear();

export function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
export function box(...children) {
  const node = el('div', null, 'line');
  node.append(...children);
  return node;
}
export function panel(title,...children) {
  const node = el('section');
  if (title) node.append(el('h3',title));
  node.append(...children);
  return node;
}
export function input(value='', type='text') {
  const node = el('input');
  node.type = type;
  if (type === 'checkbox') node.checked = !!value;
  else node.value = value ?? '';
  return node;
}
export function select(options, current) {
  const node = el('select');
  for (const option of options) node.add(new Option(option || '未設定', option));
  if (current != null) node.value = current;
  return node;
}
export function label(text, control) {
  const node = el('label');
  if (control.type === 'checkbox') {
    node.className = 'check';
    node.append(control, text);
  } else node.append(text, control);
  return node;
}
export function notice(message, error=false) {
  const node = document.querySelector('#message');
  node.hidden = !message;
  node.className = error ? 'error' : '';
  node.textContent = message;
}
export function button(text, fn, cls='') {
  const node = el('button',text,cls);
  node.type = 'button';
  node.onclick = async () => {
    node.disabled = true;
    notice('');
    try { await fn(); }
    catch (error) { notice(error.message,true); }
    finally { node.disabled = false; }
  };
  return node;
}
export function safe(value) {
  try { return /^https?:$/.test(new URL(value).protocol); }
  catch { return false; }
}
export function link(url, text=url) {
  if (!safe(url)) return el('span','');
  const node = el('a',text);
  node.href = url;
  node.target = '_blank';
  node.rel = 'noopener noreferrer';
  return node;
}
export function display(item) {
  if (item == null) return '空欄';
  if (typeof item === 'string') return item;
  if (item.start) return item.start + ' 〜 ' + item.end;
  if (item.date) return [item.date,item.time,item.tz_label].filter(Boolean).join(' ');
  return [item.value,item.tz_label].filter(Boolean).join(' ');
}
export function evidence(item) {
  const node = el('div',null,'evidence');
  node.append(el('b',display(item)));
  if (item?.source) node.append(el('small',' · ' + item.source));
  if (item?.evidence) node.append(el('blockquote',item.evidence));
  if (item?.source_url) node.append(link(item.source_url,'出典を開く ↗'));
  return node;
}
