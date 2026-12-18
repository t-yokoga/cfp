export function registration(acronymInput, urlInput, currentYear) {
  const acronym = acronymInput.trim();
  if (!acronym) throw Error('略称を入力してください');
  let url;
  try {
    url = new URL(urlInput.trim());
  } catch {
    throw Error('http(s) のURLを入力してください');
  }
  if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) {
    throw Error('認証情報を含まない http(s) のURLを入力してください');
  }
  const slug = value => value.normalize('NFKC').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const seriesId = slug(acronym) || slug(url.hostname);
  const fullYear = (url.hostname + url.pathname).match(/(?<!\d)20\d{2}(?!\d)/);
  const shortYear = [...url.pathname.toLowerCase().split('/'), ...url.hostname.split('.')]
    .map(part => part.match(/^(.*?)[-_]?(\d{2})$/))
    .find(match => match && slug(match[1]) === seriesId)?.[2];
  const nearbyYear = shortYear && [currentYear, currentYear + 1, currentYear + 2, currentYear - 1]
    .find(year => String(year).slice(-2) === shortYear);
  const year = fullYear ? Number(fullYear[0]) : nearbyYear || currentYear;
  return {
    series_id:seriesId, acronym, full_name:acronym, categories:['OTHER'], tags:[], active:true, auto_metadata:true,
    rankings:{icore:null,ccf:null}, platform:url.hostname === 'conf.researchr.org' ? 'researchr' : 'generic',
    url_pattern:null, page_candidates:['', 'cfp/', 'dates/'], urls_by_year:{[year]:[url.href]},
    track_hint:null, cycle_hints:null, note:null
  };
}
