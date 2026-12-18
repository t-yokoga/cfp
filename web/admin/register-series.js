export function isConfFinder(url) {
  return ['conffinder.com', 'web.conffinder.com'].includes(url.hostname) &&
    /^\/conference\/[^/]+\/?$/.test(url.pathname);
}

export function registration(acronymInput, urlInput, currentYear) {
  const acronym = acronymInput.trim();
  if (!acronym) throw Error('略称を入力してください');
  let url;
  try {
    if (urlInput.trim()) url = new URL(urlInput.trim());
  } catch {
    throw Error('http(s) のURLを入力してください');
  }
  if (url && (!['https:', 'http:'].includes(url.protocol) || url.username || url.password)) {
    throw Error('認証情報を含まない http(s) のURLを入力してください');
  }
  const slug = value => value.normalize('NFKC').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const seriesId = slug(acronym) || slug(url?.hostname || '');
  if (!seriesId) throw Error('略称に英数字を含めてください');
  const listing = url && isConfFinder(url);
  if (url && !listing && ['conffinder.com','web.conffinder.com'].includes(url.hostname)) {
    throw Error('ConfFinder の会議詳細ページのURLを入力してください');
  }
  const fullYear = (url ? url.hostname + url.pathname : '').match(/(?<!\d)20\d{2}(?!\d)/);
  const shortYear = [...(url?.pathname.toLowerCase().split('/') || []), ...(url?.hostname.split('.') || [])]
    .map(part => part.match(/^(.*?)[-_]?(\d{2})$/))
    .find(match => match && slug(match[1]) === seriesId)?.[2];
  const nearbyYear = shortYear && [currentYear, currentYear + 1, currentYear + 2, currentYear - 1]
    .find(year => String(year).slice(-2) === shortYear);
  const year = fullYear ? Number(fullYear[0]) : nearbyYear || currentYear;
  return {
    series_id:seriesId, acronym, full_name:acronym, categories:['OTHER'], tags:[], active:true, auto_metadata:true,
    rankings:{icore:null,ccf:null}, platform:url?.hostname === 'conf.researchr.org' ? 'researchr' : 'generic',
    url_pattern:null, page_candidates:['', 'cfp/', 'dates/'], urls_by_year:url && !listing ? {[year]:[url.href]} : {},
    track_catalogs:!url || !!listing, conffinder_by_year:listing ? {[year]:url.href} : {},
    track_hint:null, cycle_hints:null, note:null
  };
}
