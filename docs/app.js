'use strict';

// Fallback for an oil whose icon is missing: the icons are committed under
// docs/img/oils/, so an oil added to the data since the last icon fetch has none.
const OIL_COLORS = {
  'Clear Oil': '#e9eef3',
  'Sepia Oil': '#9a6f45',
  'Amber Oil': '#e8a325',
  'Verdant Oil': '#4fae52',
  'Teal Oil': '#1aa3a0',
  'Azure Oil': '#2f7ede',
  'Indigo Oil': '#3f3fae',
  'Violet Oil': '#8b3fc4',
  'Crimson Oil': '#c62a3d',
  'Black Oil': '#33363d',
  'Opalescent Oil': '#cfe4e8',
  'Silver Oil': '#c3c9d1',
  'Golden Oil': '#e3c458',
  'Prismatic Oil': 'linear-gradient(135deg,#e05c5c,#e8c65a,#5cc36a,#4a9de0,#a35cd6)'
};

const BADGES = {
  exclusive: 'Blight-exclusive',
  keystone: 'Keystone'
};

const STORAGE_KEY = 'poe-anoint-owned-oils';

const nodes = {
  oils: document.getElementById('oils'),
  results: document.getElementById('results'),
  count: document.getElementById('count'),
  search: document.getElementById('search'),
  updated: document.getElementById('updated'),
  selectAll: document.getElementById('select-all'),
  clearAll: document.getElementById('clear-all')
};

let data = { oils: [], anointments: [] };
let owned = loadOwned();

function loadOwned() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
    return new Set(Array.isArray(raw) ? raw : []);
  } catch (error) {
    return new Set();
  }
}

function saveOwned() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify([...owned]));
  } catch (error) {
    /* private mode — selection just will not survive a reload */
  }
}

function dot(oilName, small) {
  const span = document.createElement('span');
  span.className = small ? 'dot sm' : 'dot';
  span.style.background = OIL_COLORS[oilName] || '#7a8090';
  span.setAttribute('aria-hidden', 'true'); // the oil name is always next to it
  return span;
}

function oilSlug(oilName) {
  return oilName.trim().toLowerCase().replace(/\s+/g, '-'); // matches slug() in fetch-oil-icons.py
}

function oilIcon(oilName, small) {
  const image = document.createElement('img');
  image.className = small ? 'oil-icon sm' : 'oil-icon';
  image.src = 'img/oils/' + oilSlug(oilName) + '.png';
  image.width = image.height = small ? 18 : 24;
  image.alt = ''; // the oil name is always next to it
  image.decoding = 'async';
  if (small) image.loading = 'lazy'; // the picker is on screen from the start
  image.addEventListener('error', () => image.replaceWith(dot(oilName, small)), { once: true });
  return image;
}

function shortName(oilName) {
  return oilName.replace(/ Oil$/, '');
}

function renderOils() {
  nodes.oils.replaceChildren();
  for (const oil of data.oils) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'oil';
    button.dataset.oil = oil.name;
    button.setAttribute('aria-pressed', owned.has(oil.name) ? 'true' : 'false');
    button.append(oilIcon(oil.name), document.createTextNode(shortName(oil.name)));
    button.addEventListener('click', () => {
      if (owned.has(oil.name)) {
        owned.delete(oil.name);
      } else {
        owned.add(oil.name);
      }
      button.setAttribute('aria-pressed', owned.has(oil.name) ? 'true' : 'false');
      saveOwned();
      renderResults();
    });
    nodes.oils.append(button);
  }
}

function matchesQuery(item, query) {
  if (!query) return true;
  const haystack = (item.notable + ' ' + item.stats.join(' ')).toLowerCase();
  return query.split(/\s+/).every((word) => haystack.includes(word));
}

function card(item) {
  const element = document.createElement('article');
  element.className = 'card' + (item.category === 'notable' ? '' : ' special');

  const title = document.createElement('div');
  title.className = 'card-title';
  title.append(document.createTextNode(item.notable));
  if (BADGES[item.category]) {
    const badge = document.createElement('span');
    badge.className = 'badge';
    badge.textContent = BADGES[item.category];
    title.append(badge);
  }

  const oils = document.createElement('div');
  oils.className = 'card-oils';
  for (const oil of item.oils) {
    const wrap = document.createElement('span');
    wrap.append(oilIcon(oil, true), document.createTextNode(shortName(oil)));
    oils.append(wrap);
  }

  const stats = document.createElement('ul');
  stats.className = 'stats';
  for (const line of item.stats) {
    const li = document.createElement('li');
    li.textContent = line;
    stats.append(li);
  }

  element.append(title, oils, stats);
  return element;
}

function renderResults() {
  const query = nodes.search.value.trim().toLowerCase();
  const available = data.anointments.filter((item) => item.oils.every((oil) => owned.has(oil)));
  const shown = available.filter((item) => matchesQuery(item, query));

  nodes.count.textContent = data.anointments.length
    ? `— ${available.length} of ${data.anointments.length}` + (query ? `, ${shown.length} matching` : '')
    : '';

  nodes.results.replaceChildren();
  if (!shown.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    if (!owned.size) {
      empty.textContent = 'Tick the oils above to see the anointments you can craft.';
    } else if (!available.length) {
      empty.textContent = 'Nothing can be made from these oils — tick a few more.';
    } else {
      empty.textContent = 'Nothing matches that search.';
    }
    nodes.results.append(empty);
    return;
  }

  const fragment = document.createDocumentFragment();
  for (const item of shown) fragment.append(card(item));
  nodes.results.append(fragment);
}

function renderUpdated() {
  if (!data.updated_at) return;
  const date = new Date(data.updated_at);
  nodes.updated.textContent = Number.isNaN(date.getTime())
    ? ''
    // en-GB keeps the shape the page had under ru-RU: day, month, year, 24-hour clock.
    : 'Data updated: ' + date.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}

nodes.search.addEventListener('input', renderResults);
nodes.selectAll.addEventListener('click', () => {
  owned = new Set(data.oils.map((oil) => oil.name));
  saveOwned();
  renderOils();
  renderResults();
});
nodes.clearAll.addEventListener('click', () => {
  owned = new Set();
  saveOwned();
  renderOils();
  renderResults();
});

// A plain file on GitHub Pages. The docker-compose setup points nginx at the
// live API for this same path, so the page itself does not care which it got.
fetch('data/anointments.json')
  .then((response) => {
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  })
  .then((payload) => {
    data = payload;
    renderOils();
    renderResults();
    renderUpdated();
  })
  .catch((error) => {
    nodes.results.replaceChildren();
    const failure = document.createElement('p');
    failure.className = 'empty';
    failure.textContent = 'Could not load the data: ' + error.message;
    nodes.results.append(failure);
  });
