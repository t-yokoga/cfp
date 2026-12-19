import {stableJson} from '../shared/json.js';

function base64(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 8192) {
    binary += String.fromCharCode(...bytes.subarray(i,i+8192));
  }
  return btoa(binary);
}

export class GitHub {
  #token;
  constructor(owner, repo, token = '', domestic = false) {
    if (![owner,repo].every(s => /^[\w.-]+$/.test(s) && !/^\.+$/.test(s))) throw Error('所有者とリポジトリ名を確認してください');
    this.dataPath = domestic ? 'data/domestic/' : 'data/';
    this.path = '/repos/' + owner + '/' + repo;
    this.#token = token;
  }

  async request(path, body, raw = false) {
    const headers = {Accept:raw ? 'application/vnd.github.raw+json' : 'application/vnd.github+json'};
    if (this.#token) headers.Authorization = 'Bearer ' + this.#token;
    if (body) headers['Content-Type'] = 'application/json';
    const response = await fetch('https://api.github.com' + path, {
      headers, method:body ? 'PUT' : 'GET', body:body && JSON.stringify(body),
      cache:'no-store', redirect:'error', credentials:'omit'
    });
    if (!response.ok) {
      const error = Error('GitHub API エラー (' + response.status + ')。権限や更新状況を確認してください。');
      error.status = response.status;
      throw error;
    }
    return raw ? response.text() : response.json();
  }

  async verify() {
    const repo = await this.request(this.path);
    if (repo.permissions?.push !== true) throw Error('このリポジトリへの書き込み権限がありません');
    const user = await this.request('/user');
    if (!user.login) throw Error('ユーザーを確認できません');
    return user.login;
  }

  async read(path) {
    const url = this.path + '/contents/' + path + '?ref=main';
    const file = await this.request(url);
    const text = file.encoding === 'none' ? await this.request(url, null, true)
      : new TextDecoder().decode(Uint8Array.from(atob(file.content), c => c.charCodeAt(0)));
    return {text,sha:file.sha};
  }

  async save(file, summary, change) {
    if (!this.#token || !['watchlist.json','overrides.json'].includes(file)) throw Error('編集にはログインが必要です');
    const path = this.dataPath + file;
    for (let attempt = 0; attempt < 2; attempt++) {
      const {text,sha} = await this.read(path);
      const data = JSON.parse(text);
      change(data);
      try {
        await this.request(this.path + '/contents/' + path, {
          branch:'main', sha, content:base64(stableJson(data)),
          message:'edit(' + file + '): ' + summary + ' [admin]'
        });
        return data;
      } catch (error) {
        if (attempt || ![409,422].includes(error.status)) throw error;
      }
    }
  }
}

export function automatic(state,id,key) {
  const entries = state.auto_values[id]?.[key];
  return entries?.researchr?.value ?? entries?.generic?.value ?? entries?.llm?.value ?? entries?.catalog?.value ?? null;
}
