/**
 * Digitální šatník — Frontend aplikace (ES6 modul)
 * Komunikuje s FastAPI backendem podle datových schémat v app/schemas.py.
 */

const CATEGORY_LABELS = {
  top: 'Vrchní díl',
  bottom: 'Spodní díl',
  outerwear: 'Svrchní vrstva',
  dress: 'Šaty a overaly',
  shoes: 'Obuv',
  accessory: 'Doplňky',
};

const SEASON_LABELS = {
  summer: 'Léto',
  spring_autumn: 'Jaro / Podzim',
  winter: 'Zima',
  all_season: 'Celoroční',
};

const STYLE_LABELS = {
  casual: 'Každodenní',
  streetwear: 'Městský styl',
  smart_casual: 'Elegantní ležérní',
  sport: 'Sportovní / Domácí',
  evening: 'Večerní',
};

const OCCASION_LABELS = {
  everyday: 'Běžný den',
  work: 'Do práce / školy',
  streetwear: 'Do města (volný styl)',
  sport: 'Volný čas / pohodlí',
  evening: 'Večer / rande',
};

const WARMTH_LABELS = {
  1: 'Velmi lehké',
  2: 'Lehké',
  3: 'Střední',
  4: 'Hřejivé',
  5: 'Velmi teplé',
};

const FALLBACK_PRESETS = [
  { id: 'live', label: 'Aktuální počasí', description: 'Živá předpověď z Open-Meteo API', temp_c: null, condition_icon: 'partly_cloudy' },
  { id: 'winter_snow', label: 'Zimní mráz a sníh', description: '-3 °C, sníh', temp_c: -3, condition_icon: 'snow' },
  { id: 'rainy_autumn', label: 'Deštivý podzim', description: '9 °C, déšť', temp_c: 9, condition_icon: 'rain' },
  { id: 'chilly_morning', label: 'Chladné ráno, teplé odpoledne', description: 'Ráno 4 °C, odpoledne 17 °C', temp_c: 10, condition_icon: 'partly_cloudy' },
  { id: 'mild_spring', label: 'Příjemné jaro', description: '18 °C, polojasno', temp_c: 18, condition_icon: 'partly_cloudy' },
  { id: 'hot_summer', label: 'Letní vedro', description: '29 °C, jasno', temp_c: 29, condition_icon: 'sun' },
];

const PLACEHOLDER_IMG_DATA_URI =
  'data:image/svg+xml;charset=UTF-8,' +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 250" fill="none">' +
      '<rect width="200" height="250" fill="#F6F5F2"/>' +
      '<path d="M100 72a14 14 0 1 1 12 21c-4 2.5-12 5.5-12 12.5" stroke="#9E968B" stroke-width="4" stroke-linecap="round"/>' +
      '<path d="M100 106 42 146a9 9 0 0 0 5 16.5h106a9 9 0 0 0 5-16.5L100 106Z" stroke="#9E968B" stroke-width="4" stroke-linejoin="round"/>' +
    '</svg>'
  );

const state = {
  activeView: 'outfit',
  weather: {
    city: 'Praha',
    lat: null,
    lon: null,
    preset: null,
    dayOffset: 0,
    presets: [...FALLBACK_PRESETS],
    report: null,
    suggestions: [],
    highlightedIdx: -1,
    mobileExpanded: false,
  },
  outfit: {
    occasion: 'everyday',
    lockedIds: [],
    excludeIds: [],
    seed: 1,
    response: null,
    activeVariantIdx: 0,
    savedHashes: new Set(),
    saveFormOpen: false,
    isLoading: false,
  },
  wardrobe: {
    items: [],
    allItemsMap: new Map(),
    stats: null,
    filters: {
      q: '',
      category: '',
      season: '',
      style: '',
      color_family: '',
      hideLaundry: false,
      favoriteOnly: false,
    },
    mobileFiltersOpen: false,
    isLoading: false,
  },
  lookbook: {
    items: [],
    isLoading: false,
    pendingDeleteId: null,
  },
  modal: {
    garment: null,
    previewMode: 'cutout',
    previousFocus: null,
  },
  uploading: false,
};

let citySearchTimer = null;
let citySearchSeq = 0;
let wardrobeSearchTimer = null;
let outfitRequestSeq = 0;

/* ==========================================================================
   Utility & Formatting Helpers
   ========================================================================== */

function $(id) {
  return document.getElementById(id);
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function sanitizeHex(hex) {
  const raw = String(hex || '').trim();
  if (/^#[0-9a-fA-F]{6}$/.test(raw)) return raw;
  if (/^#[0-9a-fA-F]{3}$/.test(raw)) {
    return '#' + raw[1] + raw[1] + raw[2] + raw[2] + raw[3] + raw[3];
  }
  return '#888888';
}

function pluralizeCz(count, one, few, many) {
  const n = Math.abs(Number(count) || 0);
  if (n === 1) return `${n} ${one}`;
  if (n >= 2 && n <= 4) return `${n} ${few}`;
  return `${n} ${many}`;
}

function formatAddedCountCz(count) {
  const n = Math.abs(Number(count) || 0);
  if (n === 1) return 'Přidán 1 kus';
  if (n >= 2 && n <= 4) return `Přidány ${n} kusy`;
  return `Přidáno ${n} kusů`;
}

function formatDecimalCz(value, digits = 1) {
  const num = Number(value);
  if (Number.isNaN(num)) return '0';
  return num.toFixed(digits).replace('.', ',');
}

function formatTemp(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '-- °C';
  return `${Math.round(Number(value))} °C`;
}

function formatCzechDate(isoString) {
  if (!isoString) return '';
  try {
    const date = new Date(isoString);
    return new Intl.DateTimeFormat('cs-CZ', {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
  } catch {
    return String(isoString);
  }
}

function getGarmentImage(item, preferCutout = true) {
  if (!item) return PLACEHOLDER_IMG_DATA_URI;
  if (preferCutout) {
    return item.cutout_url || item.thumb_url || item.image_url || PLACEHOLDER_IMG_DATA_URI;
  }
  return item.thumb_url || item.cutout_url || item.image_url || PLACEHOLDER_IMG_DATA_URI;
}

function getWeatherIconSvg(slug, size = 34) {
  const s = Number(size) || 34;
  const icons = {
    sun: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="#B66A1E" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4.2" fill="#F6D49B"/><path d="M12 2.5v2.2M12 19.3v2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6"/></svg>`,
    partly_cloudy: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="9.2" cy="8.8" r="3.2" stroke="#B66A1E" fill="#F6D49B"/><path d="M9.2 3v1.2M4.4 8.8H3.2M5.6 5.2l.9.9M12.8 5.2l-.9.9" stroke="#B66A1E"/><path d="M8.5 18.5h9a3.5 3.5 0 0 0 .5-6.95A4.8 4.8 0 0 0 8.8 10a3.3 3.3 0 0 0-.3 8.5Z" stroke="#4F5A65" fill="#E8ECEF"/></svg>`,
    moon: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="#3B4D73" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M19.5 14.2A7.5 7.5 0 0 1 9.8 4.5a7.5 7.5 0 1 0 9.7 9.7Z" fill="#D9E2F5"/><circle cx="17.5" cy="6.2" r="0.9" fill="#3B4D73" stroke="none"/><circle cx="20" cy="9" r="0.7" fill="#3B4D73" stroke="none"/></svg>`,
    partly_cloudy_night: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14.2 10.6a4.4 4.4 0 0 1-5.6-5.6 4.5 4.5 0 1 0 5.6 5.6Z" stroke="#3B4D73" fill="#D9E2F5"/><path d="M8.5 18.8h9a3.4 3.4 0 0 0 .5-6.75A4.7 4.7 0 0 0 8.9 10.5a3.2 3.2 0 0 0-.4 8.3Z" stroke="#4F5A65" fill="#E6EAEF"/></svg>`,
    cloudy: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="#4F5A65" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M7.5 18h10a4 4 0 0 0 .6-7.95A5.5 5.5 0 0 0 7.4 8.7 3.8 3.8 0 0 0 7.5 18Z" fill="#E5E9EC"/></svg>`,
    rain: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M7 14.5h10.2a3.6 3.6 0 0 0 .5-7.15A5 5 0 0 0 7.8 6.2 3.5 3.5 0 0 0 7 14.5Z" stroke="#4F5A65" fill="#E4E9EE"/><path d="M8.5 17.5l-1 3M12.5 17.5l-1 3M16.5 17.5l-1 3" stroke="#2D6A9F"/></svg>`,
    snow: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M7 14h10.2a3.5 3.5 0 0 0 .5-6.95A4.9 4.9 0 0 0 7.9 5.9 3.4 3.4 0 0 0 7 14Z" stroke="#4F5A65" fill="#EAF0F4"/><circle cx="8.5" cy="18" r="1.1" fill="#467CA8" stroke="none"/><circle cx="12.5" cy="19.5" r="1.1" fill="#467CA8" stroke="none"/><circle cx="16.5" cy="17.8" r="1.1" fill="#467CA8" stroke="none"/></svg>`,
    storm: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M6.8 14h10.4a3.5 3.5 0 0 0 .5-6.95A5 5 0 0 0 7.8 6 3.4 3.4 0 0 0 6.8 14Z" stroke="#3F4852" fill="#DCE2E8"/><polyline points="12.8 13.5 10 17.8 12.6 17.8 11 21.5" stroke="#B66A1E"/></svg>`,
    fog: `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="#6B747E" stroke-width="1.8" stroke-linecap="round"><path d="M5 9h14M3.5 13h17M6 17h12"/></svg>`,
  };
  return icons[slug] || icons.partly_cloudy;
}

function formatPresetPillLabel(preset) {
  const id = preset.id;
  if (id === 'live') return 'Aktuální';
  if (id === 'winter_snow') return `Zima ${Math.round(preset.temp_c ?? -3)} °C`;
  if (id === 'rainy_autumn') return `Déšť ${Math.round(preset.temp_c ?? 9)} °C`;
  if (id === 'chilly_morning' || id === 'chilly_morning_warm_afternoon') return 'Ráno 4°→17°';
  if (id === 'mild_spring') return `Jaro ${Math.round(preset.temp_c ?? 18)} °C`;
  if (id === 'hot_summer') return `Léto ${Math.round(preset.temp_c ?? 29)} °C`;

  const tempPart = preset.temp_c !== null && preset.temp_c !== undefined ? ` ${Math.round(preset.temp_c)} °C` : '';
  return `${preset.label}${tempPart}`;
}

function getScoreTier(score) {
  if (score >= 86) return { cls: '', label: 'Výborná kombinace' };
  if (score >= 72) return { cls: 'is-mid', label: 'Dobrá kombinace' };
  return { cls: 'is-low', label: 'Kompromisní kombinace' };
}

function buildWarmthDots(level) {
  const n = Math.max(1, Math.min(5, Number(level) || 3));
  let dots = '';
  for (let i = 1; i <= 5; i += 1) {
    dots += `<span class="warmth-dot${i <= n ? ' is-filled' : ''}"></span>`;
  }
  return dots;
}

function computeThermalSummary(items) {
  if (!Array.isArray(items) || items.length === 0) return '';
  const levels = items.map((i) => Number(i.warmth_level) || 3);
  const maxW = Math.max(...levels);
  const avgW = levels.reduce((a, b) => a + b, 0) / levels.length;
  if (maxW >= 5 || avgW >= 4.1) return 'Hřejivá zimní sestava';
  if (avgW >= 3.2) return 'Vyvážené vrstvení do chladna';
  if (avgW >= 2.3) return 'Středně hřejivá kombinace';
  return 'Lehká prodyšná kombinace';
}

/* ==========================================================================
   Toast Notifications
   ========================================================================== */

function clearToasts() {
  const container = $('toast-container');
  if (container) container.innerHTML = '';
}

function showToast(message, type = 'info', duration = 4000) {
  const container = $('toast-container');
  if (!container) return;

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.setAttribute('role', type === 'error' ? 'alert' : 'status');

  const textSpan = document.createElement('span');
  textSpan.textContent = message;

  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'toast-close';
  closeBtn.setAttribute('aria-label', 'Zavřít upozornění');
  closeBtn.textContent = '×';

  const removeToast = () => {
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  };

  closeBtn.addEventListener('click', removeToast);
  toast.appendChild(textSpan);
  toast.appendChild(closeBtn);
  container.appendChild(toast);

  if (duration > 0) {
    window.setTimeout(removeToast, duration);
  }
}

/* ==========================================================================
   API Client
   ========================================================================== */

async function apiRequest(url, options = {}) {
  const fetchOptions = { ...options };
  const isFormData = typeof FormData !== 'undefined' && fetchOptions.body instanceof FormData;

  if (!isFormData && fetchOptions.body && typeof fetchOptions.body === 'object') {
    fetchOptions.headers = {
      'Content-Type': 'application/json',
      ...(fetchOptions.headers || {}),
    };
    fetchOptions.body = JSON.stringify(fetchOptions.body);
  }

  let response;
  try {
    response = await fetch(url, fetchOptions);
  } catch {
    throw new Error('Nepodařilo se spojit se serverem. Zkontrolujte prosím, že aplikace běží.');
  }

  let data = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  } else {
    const text = await response.text().catch(() => '');
    data = text ? { detail: text } : null;
  }

  if (!response.ok) {
    let detail = '';
    if (data && typeof data.detail === 'string') {
      detail = data.detail;
    } else if (data && Array.isArray(data.detail)) {
      detail = data.detail.map((d) => d.msg || String(d)).join(', ');
    }
    const err = new Error(detail || `Chyba serveru (${response.status}).`);
    err.status = response.status;
    throw err;
  }

  return data;
}

/* ==========================================================================
   Navigation & Health Status
   ========================================================================== */

function switchView(viewName) {
  const validViews = ['outfit', 'wardrobe', 'upload', 'lookbook'];
  if (!validViews.includes(viewName)) return;

  state.activeView = viewName;

  document.querySelectorAll('.nav-tab, .mobile-nav-tab').forEach((tab) => {
    const isActive = tab.dataset.view === viewName;
    tab.classList.toggle('is-active', isActive);
    if (isActive) {
      tab.setAttribute('aria-current', 'page');
    } else {
      tab.removeAttribute('aria-current');
    }
  });

  validViews.forEach((name) => {
    const section = $(`view-${name}`);
    if (!section) return;
    const isActive = name === viewName;
    section.classList.toggle('hidden', !isActive);
    section.classList.toggle('is-active', isActive);
  });

  if (viewName === 'wardrobe') {
    fetchWardrobe();
  } else if (viewName === 'lookbook') {
    fetchLookbook();
  } else if (viewName === 'outfit' && !state.outfit.response) {
    fetchOutfitRecommendations();
  }

  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function updateWardrobeCountBadges(count) {
  const n = Math.max(0, Number(count) || 0);
  const desktopBadge = $('nav-wardrobe-count');
  const mobileBadge = $('mobile-nav-wardrobe-count');
  const mobileHeaderText = $('mobile-wardrobe-text');
  const demoCountBadge = $('demo-current-count');
  const demoCard = $('demo-import-card');
  const demoDesc = $('demo-card-desc');

  if (desktopBadge) desktopBadge.textContent = String(n);
  if (mobileBadge) mobileBadge.textContent = String(n);
  if (mobileHeaderText) mobileHeaderText.textContent = pluralizeCz(n, 'kus', 'kusy', 'kusů');
  if (demoCountBadge) demoCountBadge.textContent = `V šatníku: ${pluralizeCz(n, 'kus', 'kusy', 'kusů')}`;

  if (demoCard) {
    demoCard.classList.toggle('is-subtle', n > 0);
  }
  if (demoDesc) {
    demoDesc.textContent =
      n > 0
        ? 'Šatník už obsahuje oblečení. Vzorovou sadu můžete kdykoliv doplnit — již nahrané fotky se automaticky přeskočí.'
        : 'Chcete aplikaci vyzkoušet bez hledání vlastních fotek? Načtěte připravenou sadu 20 skutečných kusů oblečení.';
  }
}

function updateLookbookCountBadges(count) {
  const n = Math.max(0, Number(count) || 0);
  const desktopBadge = $('nav-lookbook-count');
  const mobileBadge = $('mobile-nav-lookbook-count');
  if (desktopBadge) desktopBadge.textContent = String(n);
  if (mobileBadge) mobileBadge.textContent = String(n);
}

async function fetchHealth() {
  const pill = $('header-health-pill');
  const text = $('header-health-text');
  const mobilePill = $('mobile-health-pill');
  if (!pill || !text) return;

  try {
    const data = await apiRequest('/api/health');
    const count = Number(data?.wardrobe_count ?? 0);
    if (!state.wardrobe.stats) {
      updateWardrobeCountBadges(count);
    }

    if (data?.cv_ready) {
      pill.classList.add('is-ready');
      pill.classList.remove('is-warn');
      mobilePill?.classList.add('is-ready');
      mobilePill?.classList.remove('is-warn');
      text.textContent = `AI připravena · ${pluralizeCz(count, 'kus', 'kusy', 'kusů')}`;
    } else {
      pill.classList.add('is-warn');
      pill.classList.remove('is-ready');
      mobilePill?.classList.add('is-warn');
      mobilePill?.classList.remove('is-ready');
      text.textContent = `Šatník · ${pluralizeCz(count, 'kus', 'kusy', 'kusů')}`;
    }
  } catch {
    pill.classList.add('is-warn');
    text.textContent = 'Stav nedostupný';
  }
}

/* ==========================================================================
   View 1: Weather, Day Switch & Presets
   ========================================================================== */

function setMobileWeatherExpanded(expanded) {
  state.weather.mobileExpanded = Boolean(expanded);
  const card = $('weather-card');
  const btn = $('btn-toggle-weather-mobile');
  const label = $('weather-expand-label');

  if (card) {
    card.classList.toggle('is-mobile-expanded', state.weather.mobileExpanded);
    card.classList.toggle('is-mobile-collapsed', !state.weather.mobileExpanded);
  }
  if (btn) btn.setAttribute('aria-expanded', state.weather.mobileExpanded ? 'true' : 'false');
  if (label) label.textContent = state.weather.mobileExpanded ? 'Skrýt' : 'Upravit';
}

function clearWeatherError() {
  const box = $('weather-error');
  const text = $('weather-error-text');
  if (text) text.textContent = '';
  if (box) box.classList.add('hidden');
}

function showWeatherError(message) {
  const box = $('weather-error');
  const text = $('weather-error-text');
  if (text) text.textContent = message;
  if (box) box.classList.remove('hidden');
  setMobileWeatherExpanded(true);
}

async function fetchWeatherPresets() {
  try {
    const presets = await apiRequest('/api/weather/presets');
    if (Array.isArray(presets) && presets.length > 0) {
      const hasLive = presets.some((p) => p.id === 'live');
      state.weather.presets = hasLive ? presets : [FALLBACK_PRESETS[0], ...presets];
    }
  } catch {
    state.weather.presets = [...FALLBACK_PRESETS];
  }
  renderWeatherPresets();
}

function renderWeatherPresets() {
  const container = $('weather-presets-list');
  if (!container) return;

  const activeId = state.weather.preset || 'live';
  container.innerHTML = state.weather.presets
    .map((preset) => {
      const isLive = preset.id === 'live';
      const isActive = activeId === preset.id;
      const cls = `preset-btn${isLive ? ' is-live-btn' : ''}${isActive ? ' is-active' : ''}`;
      const shortLabel = formatPresetPillLabel(preset);
      const iconSvg = getWeatherIconSvg(preset.condition_icon || 'partly_cloudy', 15);
      return `
        <button
          type="button"
          class="${cls}"
          data-preset-id="${escapeHtml(preset.id)}"
          title="${escapeHtml(preset.description || preset.label)}"
          aria-pressed="${isActive ? 'true' : 'false'}"
        >
          <span class="preset-icon" aria-hidden="true">${iconSvg}</span>
          <span>${escapeHtml(shortLabel)}</span>
        </button>
      `;
    })
    .join('');
}

function syncQuickCityAndDayControls() {
  const isSimulated = Boolean(state.weather.preset && state.weather.preset !== 'live');
  const currentCity = (state.weather.city || '').trim().toLowerCase();

  document.querySelectorAll('.quick-city-btn').forEach((btn) => {
    const match = (btn.dataset.city || '').toLowerCase() === currentCity && !isSimulated;
    btn.classList.toggle('is-active', match);
  });

  const daySwitch = $('weather-day-switch');
  if (daySwitch) {
    daySwitch.classList.toggle('is-simulated-mode', isSimulated);
  }

  document.querySelectorAll('.day-switch-btn').forEach((btn) => {
    const offset = Number(btn.dataset.dayOffset || 0);
    const active = !isSimulated && offset === state.weather.dayOffset;
    btn.classList.toggle('is-active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
  });

  const outfitHeading = $('heading-outfit');
  if (outfitHeading) {
    outfitHeading.textContent = !isSimulated && state.weather.dayOffset === 1 ? 'Co zítra na sebe?' : 'Co dnes na sebe?';
  }
}

function renderWeatherReport(report) {
  if (!report) return;
  state.weather.report = report;

  const dayLabel = report.day_label || (state.weather.dayOffset === 1 ? 'Zítra' : 'Dnes');
  const isTomorrow = !report.is_simulated && (Number(report.day_offset) === 1 || state.weather.dayOffset === 1);
  const outfitHeading = $('heading-outfit');
  if (outfitHeading) {
    outfitHeading.textContent = isTomorrow ? 'Co zítra na sebe?' : 'Co dnes na sebe?';
  }
  const iconSlot = $('weather-icon-slot');
  if (iconSlot) iconSlot.innerHTML = getWeatherIconSvg(report.condition_icon, 34);

  const tempEl = $('weather-temp');
  if (tempEl) tempEl.textContent = formatTemp(report.temperature_c);

  const badgeEl = $('weather-source-badge');
  if (badgeEl) {
    if (report.is_simulated) {
      badgeEl.textContent = 'Simulace';
      badgeEl.title = 'Simulovaný scénář počasí pro vyzkoušení kombinací';
      badgeEl.className = 'source-badge source-badge-simulated';
    } else {
      badgeEl.textContent = 'Živé počasí';
      badgeEl.title = 'Zdroj: Open-Meteo API';
      badgeEl.className = 'source-badge source-badge-live';
    }
  }

  const locEl = $('weather-location');
  if (locEl) {
    const locParts = [report.city];
    if (!report.is_simulated && dayLabel) locParts.push(dayLabel);
    locEl.textContent = locParts.join(' · ');
  }

  const condEl = $('weather-condition');
  if (condEl) condEl.textContent = report.condition_label || 'Aktuální počasí';

  const apparentEl = $('weather-apparent');
  if (apparentEl) apparentEl.textContent = formatTemp(report.apparent_temp_c);

  const minmaxEl = $('weather-minmax');
  if (minmaxEl) {
    minmaxEl.textContent = `${Math.round(report.temp_min_c)}° / ${Math.round(report.temp_max_c)} °C`;
  }

  const precipEl = $('weather-precip');
  if (precipEl) {
    const mm = Number(report.precipitation_mm) || 0;
    const mmPart = mm > 0 ? ` (${formatDecimalCz(mm, 1)} mm)` : '';
    precipEl.textContent = `${Math.round(report.precipitation_prob ?? 0)} %${mmPart}`;
  }

  const windEl = $('weather-wind');
  if (windEl) windEl.textContent = `${Math.round(report.wind_speed_kmh ?? 0)} km/h`;

  const adviceEl = $('weather-layering-advice');
  if (adviceEl) {
    adviceEl.textContent = report.layering_advice || 'Vrstvěte podle osobního tepelného komfortu.';
  }

  // Aktualizace mobilní kompaktní lišty počasí
  const mIcon = $('weather-mobile-icon');
  const mTitle = $('weather-mobile-title');
  const mTemp = $('weather-mobile-temp');
  const mDot = $('weather-mobile-source-dot');
  const mSub = $('weather-mobile-sub');

  if (mIcon) mIcon.innerHTML = getWeatherIconSvg(report.condition_icon, 24);
  if (mTitle) {
    mTitle.textContent = report.is_simulated
      ? `${report.city} · Simulace`
      : `${report.city} · ${dayLabel}`;
  }
  if (mTemp) mTemp.textContent = formatTemp(report.temperature_c);
  if (mDot) {
    mDot.className = `mobile-source-dot ${report.is_simulated ? 'is-simulated' : 'is-live'}`;
    mDot.title = report.is_simulated ? 'Simulace počasí' : 'Živé počasí (Open-Meteo)';
  }
  if (mSub) {
    mSub.textContent = `${report.condition_label} · Pocitově ${formatTemp(report.apparent_temp_c)} · Srážky ${Math.round(report.precipitation_prob ?? 0)} %`;
  }

  // Hodinový přehled (6 přehledných slotů)
  const hourlyContainer = $('weather-hourly');
  if (hourlyContainer) {
    const points = Array.isArray(report.hourly) ? report.hourly.slice(0, 6) : [];
    if (points.length === 0) {
      hourlyContainer.innerHTML = '<span class="muted-note">Hodinový přehled není k dispozici.</span>';
    } else {
      hourlyContainer.innerHTML = points
        .map((pt) => {
          const precip = Math.round(pt.precipitation_prob ?? 0);
          return `
            <div class="hourly-item">
              <span class="hourly-time">${escapeHtml(pt.time)}</span>
              <span aria-hidden="true">${getWeatherIconSvg(pt.condition_icon, 21)}</span>
              <span class="hourly-temp">${Math.round(pt.temp_c)}°</span>
              <span class="hourly-precip${precip >= 35 ? ' is-wet' : ''}">${precip} %</span>
            </div>
          `;
        })
        .join('');
    }
  }

  renderWeatherPresets();
  syncQuickCityAndDayControls();
}

function hideCitySuggestions() {
  window.clearTimeout(citySearchTimer);
  const list = $('weather-city-suggestions');
  const input = $('weather-city-input');
  if (list) list.classList.add('hidden');
  if (input) input.setAttribute('aria-expanded', 'false');
  state.weather.highlightedIdx = -1;
}

function renderCitySuggestions(options, query) {
  const list = $('weather-city-suggestions');
  const input = $('weather-city-input');
  if (!list || !input) return;

  state.weather.suggestions = options;
  state.weather.highlightedIdx = -1;

  if (!options || options.length === 0) {
    list.innerHTML = `<li class="autocomplete-empty">Město „${escapeHtml(query)}“ nebylo nalezeno.</li>`;
    list.classList.remove('hidden');
    input.setAttribute('aria-expanded', 'true');
    return;
  }

  list.innerHTML = options
    .map((opt, idx) => {
      const subParts = [opt.admin1, opt.country].filter(Boolean);
      return `
        <li role="option" aria-selected="false">
          <button type="button" class="autocomplete-item" data-suggestion-idx="${idx}">
            <span class="autocomplete-main">${escapeHtml(opt.name)}</span>
            <span class="autocomplete-sub">${escapeHtml(subParts.join(', ') || opt.display_name)}</span>
          </button>
        </li>
      `;
    })
    .join('');

  list.classList.remove('hidden');
  input.setAttribute('aria-expanded', 'true');
}

function updateHighlightedSuggestion() {
  const list = $('weather-city-suggestions');
  if (!list) return;
  const buttons = list.querySelectorAll('.autocomplete-item');
  buttons.forEach((btn, idx) => {
    const active = idx === state.weather.highlightedIdx;
    btn.classList.toggle('is-highlighted', active);
    const li = btn.closest('li');
    if (li) li.setAttribute('aria-selected', active ? 'true' : 'false');
  });
}

async function searchCitySuggestions(query) {
  const trimmed = query.trim();
  if (trimmed.length < 2) {
    hideCitySuggestions();
    return;
  }

  const reqSeq = ++citySearchSeq;
  try {
    const results = await apiRequest(`/api/weather/cities?q=${encodeURIComponent(trimmed)}`);
    if (reqSeq !== citySearchSeq) return;
    renderCitySuggestions(Array.isArray(results) ? results : [], trimmed);
  } catch {
    if (reqSeq !== citySearchSeq) return;
    hideCitySuggestions();
  }
}

async function selectCityOption(option) {
  citySearchSeq += 1;
  hideCitySuggestions();
  clearWeatherError();
  state.weather.city = option.name;
  state.weather.lat = option.latitude;
  state.weather.lon = option.longitude;
  state.weather.preset = null;

  const input = $('weather-city-input');
  if (input) input.value = option.name;

  await fetchOutfitRecommendations();
}

async function handleManualCitySearch(rawCity) {
  // Ihned zastavíme rozběhnutý našeptávač i případnou pozdní odpověď
  citySearchSeq += 1;
  hideCitySuggestions();

  const city = String(rawCity || '').trim();
  if (!city) {
    showWeatherError('Zadejte prosím název města (například Praha, Brno nebo Plzeň).');
    return;
  }

  clearWeatherError();
  const searchBtn = $('weather-search-btn');
  if (searchBtn) searchBtn.disabled = true;

  try {
    const params = new URLSearchParams({
      city,
      day_offset: String(state.weather.dayOffset),
    });
    const report = await apiRequest(`/api/weather/current?${params.toString()}`);
    state.weather.city = report.city || city;
    state.weather.lat = report.latitude;
    state.weather.lon = report.longitude;
    state.weather.preset = null;

    const input = $('weather-city-input');
    if (input) input.value = state.weather.city;

    renderWeatherReport(report);
    await fetchOutfitRecommendations();
  } catch (err) {
    const msg =
      err?.message && !err.message.startsWith('Chyba serveru')
        ? err.message
        : `Město „${city}“ jsme nenašli. Zkontrolujte prosím pravopis nebo vyberte město z nabídky.`;
    // Zobrazujeme pouze JEDEN přehledný inline banner (bez duplicitního toastu)
    showWeatherError(msg);
  } finally {
    if (searchBtn) searchBtn.disabled = false;
  }
}

async function fetchWeatherFallbackOnly() {
  try {
    const params = new URLSearchParams({
      city: state.weather.city || 'Praha',
      day_offset: String(state.weather.dayOffset),
    });
    if (state.weather.lat !== null && state.weather.lon !== null) {
      params.set('lat', String(state.weather.lat));
      params.set('lon', String(state.weather.lon));
    }
    if (state.weather.preset) {
      params.set('preset', state.weather.preset);
    }
    const report = await apiRequest(`/api/weather/current?${params.toString()}`);
    renderWeatherReport(report);
  } catch {
    // Tichý fallback
  }
}

/* ==========================================================================
   View 1: Outfit Recommendations Studio
   ========================================================================== */

async function fetchOutfitRecommendations() {
  const reqSeq = ++outfitRequestSeq;
  state.outfit.isLoading = true;
  state.outfit.saveFormOpen = false;
  $('save-outfit-form')?.classList.add('hidden');

  const loadingEl = $('outfit-loading');
  const contentEl = $('outfit-content');
  const emptyEl = $('outfit-empty');
  const variantsWrap = $('outfit-variants-wrap');
  const shuffleBtn = $('btn-shuffle-outfit');

  if (shuffleBtn) shuffleBtn.disabled = true;
  if (!state.outfit.response) {
    loadingEl?.classList.remove('hidden');
    contentEl?.classList.add('hidden');
    emptyEl?.classList.add('hidden');
    variantsWrap?.classList.add('hidden');
  }

  const isSimulated = Boolean(state.weather.preset && state.weather.preset !== 'live');
  const payload = {
    city: state.weather.city || 'Praha',
    lat: state.weather.lat,
    lon: state.weather.lon,
    preset: isSimulated ? state.weather.preset : null,
    day_offset: isSimulated ? 0 : state.weather.dayOffset,
    occasion: state.outfit.occasion,
    locked_garment_ids: [...state.outfit.lockedIds],
    exclude_garment_ids: [...state.outfit.excludeIds],
    count: 3,
    seed: state.outfit.seed,
  };

  try {
    const data = await apiRequest('/api/outfits/recommend', {
      method: 'POST',
      body: payload,
    });

    if (reqSeq !== outfitRequestSeq) return;

    clearWeatherError();
    state.outfit.response = data;
    state.outfit.activeVariantIdx = 0;

    if (data.weather) {
      renderWeatherReport(data.weather);
    }

    if (Array.isArray(data.outfits)) {
      data.outfits.forEach((outfit) => {
        (outfit.items || []).forEach((item) => {
          state.wardrobe.allItemsMap.set(item.id, item);
        });
      });
    }

    renderLockedAndExcludedBars();
    renderOutfitStudio();
  } catch (err) {
    if (reqSeq !== outfitRequestSeq) return;
    const msg = err?.message || 'Nepodařilo se načíst návrhy outfitů.';
    showToast(msg, 'error');
    if (!state.weather.report) {
      await fetchWeatherFallbackOnly();
    }
    if (!state.outfit.response) {
      loadingEl?.classList.add('hidden');
      emptyEl?.classList.remove('hidden');
    }
  } finally {
    if (reqSeq === outfitRequestSeq) {
      state.outfit.isLoading = false;
      loadingEl?.classList.add('hidden');
      if (shuffleBtn) shuffleBtn.disabled = false;
    }
  }
}

function renderLockedAndExcludedBars() {
  const lockedBar = $('locked-items-bar');
  const lockedChips = $('locked-items-chips');
  if (lockedBar && lockedChips) {
    if (state.outfit.lockedIds.length === 0) {
      lockedBar.classList.add('hidden');
      lockedChips.innerHTML = '';
    } else {
      lockedBar.classList.remove('hidden');
      lockedChips.innerHTML = state.outfit.lockedIds
        .map((id) => {
          const item = state.wardrobe.allItemsMap.get(id);
          const name = item ? item.name : `Kus #${id}`;
          const img = getGarmentImage(item, false);
          return `
            <span class="locked-chip">
              <img class="locked-chip-thumb" src="${escapeHtml(img)}" alt="" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG_DATA_URI}'">
              <span>${escapeHtml(name)}</span>
              <button type="button" class="locked-chip-remove" data-unlock-id="${id}" aria-label="Odemknout ${escapeHtml(name)}">×</button>
            </span>
          `;
        })
        .join('');
    }
  }

  // Lišta vynechaných kusů s konkrétními názvy
  const excludedBar = $('excluded-items-bar');
  const excludedChips = $('excluded-items-chips');
  if (excludedBar && excludedChips) {
    if (state.outfit.excludeIds.length === 0) {
      excludedBar.classList.add('hidden');
      excludedChips.innerHTML = '';
    } else {
      excludedBar.classList.remove('hidden');
      excludedChips.innerHTML = state.outfit.excludeIds
        .map((id) => {
          const item = state.wardrobe.allItemsMap.get(id);
          const name = item ? item.name : `Kus #${id}`;
          const img = getGarmentImage(item, false);
          return `
            <span class="locked-chip excluded-chip">
              <img class="locked-chip-thumb" src="${escapeHtml(img)}" alt="" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG_DATA_URI}'">
              <span>${escapeHtml(name)}</span>
              <button type="button" class="locked-chip-remove" data-unexclude-id="${id}" aria-label="Vrátit ${escapeHtml(name)} do nabídky">×</button>
            </span>
          `;
        })
        .join('');
    }
  }
}

function buildUnifiedWarningsHtml(wardrobeWarnings, missingCategories) {
  const uniqueMessages = [];
  const rawWarnings = Array.isArray(wardrobeWarnings) ? wardrobeWarnings : [];
  const missing = Array.isArray(missingCategories) ? missingCategories : [];

  rawWarnings.forEach((msg) => {
    const clean = String(msg || '').trim();
    if (clean && !uniqueMessages.some((m) => m.toLowerCase() === clean.toLowerCase())) {
      uniqueMessages.push(clean);
    }
  });

  // Přidáme chybějící kategorie pouze tehdy, pokud už nejsou zmíněny v obecných varováních
  const uncoveredMissing = missing.filter((catKey) => {
    const label = (CATEGORY_LABELS[catKey] || catKey).toLowerCase();
    const stem = catKey === 'shoes' ? 'obuv' : label.slice(0, Math.min(5, label.length));
    return !uniqueMessages.some((m) => m.toLowerCase().includes(stem));
  });

  if (uncoveredMissing.length > 0) {
    const labels = uncoveredMissing.map((m) => CATEGORY_LABELS[m] || m);
    uniqueMessages.push(`V šatníku zatím chybí: ${labels.join(', ')}.`);
  }

  if (uniqueMessages.length === 0) return '';

  const mentionsShoes =
    missing.includes('shoes') ||
    uniqueMessages.some((m) => m.toLowerCase().includes('obuv'));
  const ctaLabel = mentionsShoes ? 'Přidat obuv →' : 'Nahrát oblečení →';

  return `
    <div class="inline-alert inline-alert-warning warning-banner-row">
      <span>${escapeHtml(uniqueMessages.join(' '))}</span>
      <button type="button" class="warning-cta-btn" data-nav-go="upload">${ctaLabel}</button>
    </div>
  `;
}

function renderOutfitStudio() {
  const response = state.outfit.response;
  const contentEl = $('outfit-content');
  const emptyEl = $('outfit-empty');
  const variantsWrap = $('outfit-variants-wrap');
  const warningsWrap = $('outfit-warnings');

  const outfits = Array.isArray(response?.outfits) ? response.outfits : [];

  if (outfits.length === 0) {
    if (warningsWrap) {
      const warnHtml = buildUnifiedWarningsHtml(response?.wardrobe_warnings, []);
      warningsWrap.innerHTML = warnHtml;
      warningsWrap.classList.toggle('hidden', !warnHtml);
    }

    contentEl?.classList.add('hidden');
    variantsWrap?.classList.add('hidden');
    emptyEl?.classList.remove('hidden');

    const titleEl = $('outfit-empty-title');
    const textEl = $('outfit-empty-text');
    if (state.outfit.excludeIds.length > 0 || state.outfit.lockedIds.length > 0) {
      if (titleEl) titleEl.textContent = 'Pro toto nastavení se nenašla vhodná kombinace';
      if (textEl) textEl.textContent = 'Zkuste odemknout vybraný kus, obnovit vynechané kusy nebo změnit příležitost.';
    } else {
      if (titleEl) titleEl.textContent = 'Zatím nemáme z čeho outfit poskládat';
      if (textEl) textEl.textContent = 'Nahrajte své první kousky oblečení nebo vyzkoušejte předpřipravený vzorový šatník s 20 fotkami.';
    }
    return;
  }

  emptyEl?.classList.add('hidden');
  contentEl?.classList.remove('hidden');

  if (state.outfit.activeVariantIdx >= outfits.length) {
    state.outfit.activeVariantIdx = 0;
  }

  const activeOutfit = outfits[state.outfit.activeVariantIdx];

  // Jednotné deduplikované upozornění (vč. prokliku „Přidat obuv →“)
  if (warningsWrap) {
    const warnHtml = buildUnifiedWarningsHtml(response?.wardrobe_warnings, activeOutfit.missing_categories);
    warningsWrap.innerHTML = warnHtml;
    warningsWrap.classList.toggle('hidden', !warnHtml);
  }

  // Hlavička studia
  const eyebrowEl = $('outfit-variant-eyebrow');
  if (eyebrowEl) {
    eyebrowEl.textContent =
      outfits.length > 1
        ? `Varianta ${state.outfit.activeVariantIdx + 1} z ${outfits.length}`
        : 'Doporučená kombinace';
  }

  const titleEl = $('outfit-title');
  if (titleEl) titleEl.textContent = activeOutfit.title || 'Dnešní outfit';

  const occBadge = $('outfit-occasion-badge');
  if (occBadge) {
    occBadge.textContent =
      OCCASION_LABELS[activeOutfit.occasion] || OCCASION_LABELS[state.outfit.occasion] || 'Běžný den';
  }

  // Mřížka kusů v outfitu
  const grid = $('outfit-items-grid');
  const outfitItems = Array.isArray(activeOutfit.items) ? activeOutfit.items : [];
  if (grid) {
    grid.innerHTML = outfitItems
      .map((item) => {
        const isLocked = state.outfit.lockedIds.includes(item.id);
        const catLabel = CATEGORY_LABELS[item.category] || item.category;
        const imgUrl = getGarmentImage(item, true);
        const hex = sanitizeHex(item.color_hex);

        return `
          <article class="outfit-piece-card${isLocked ? ' is-locked' : ''}">
            <button type="button" class="piece-media-btn" data-open-garment="${item.id}" aria-label="Zobrazit detail: ${escapeHtml(item.name)}">
              <span class="piece-layer-tag piece-layer-tag-overlay">${escapeHtml(catLabel)}</span>
              <img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(item.name)}" loading="lazy" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG_DATA_URI}'">
            </button>
            <div class="piece-body">
              <span class="piece-layer-eyebrow">${escapeHtml(catLabel)}</span>
              <button type="button" class="piece-name-btn" data-open-garment="${item.id}">${escapeHtml(item.name)}</button>
              <div class="piece-meta">
                <span class="piece-color-pill">
                  <span class="color-dot" style="background-color: ${hex}" aria-hidden="true"></span>
                  <span>${escapeHtml(item.color_name || 'Neutrální')}</span>
                </span>
                ${item.subcategory ? `<span class="piece-type-pill">${escapeHtml(item.subcategory)}</span>` : ''}
              </div>
              <div class="piece-actions">
                <button
                  type="button"
                  class="lock-piece-btn${isLocked ? ' is-locked' : ''}"
                  data-toggle-lock="${item.id}"
                  aria-pressed="${isLocked ? 'true' : 'false'}"
                  title="${isLocked ? 'Odemknout tento kus' : 'Uzamknout — tento kus zůstane i v dalších návrzích'}"
                >
                  <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M12 17v5"/>
                    <path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>
                  </svg>
                  <span>${isLocked ? 'Uzamčeno' : 'Uzamknout'}</span>
                </button>
                <button
                  type="button"
                  class="swap-piece-btn"
                  data-skip-garment="${item.id}"
                  title="Zkusit jiný kus místo tohoto"
                  aria-label="Zkusit jiný kus místo ${escapeHtml(item.name)}"
                >
                  <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M21 12a9 9 0 1 1-2.64-6.36"/>
                    <polyline points="21 3 21 9 15 9"/>
                  </svg>
                  <span>Vyměnit</span>
                </button>
              </div>
            </div>
          </article>
        `;
      })
      .join('');
  }

  // Redakční lišta barevné palety outfitu + tepelný komfort
  const paletteBar = $('outfit-palette-bar');
  const swatchesEl = $('outfit-palette-swatches');
  const thermalEl = $('outfit-thermal-summary');
  if (paletteBar && swatchesEl && thermalEl) {
    if (outfitItems.length > 0) {
      const groupedColors = new Map();
      outfitItems.forEach((item) => {
        const displayName = (item.color_name || 'Neutrální').trim() || 'Neutrální';
        const key = displayName.toLowerCase();
        const existing = groupedColors.get(key);
        if (existing) {
          existing.count += 1;
        } else {
          groupedColors.set(key, {
            name: displayName,
            hex: sanitizeHex(item.color_hex),
            count: 1,
          });
        }
      });

      const swatches = Array.from(groupedColors.values());
      swatchesEl.innerHTML = swatches
        .map(
          (sw) => `
            <span class="palette-swatch">
              <span class="palette-swatch-dot" style="background-color: ${sw.hex}" aria-hidden="true"></span>
              <span>${escapeHtml(sw.name)}${sw.count > 1 ? ` (${sw.count}×)` : ''}</span>
            </span>
          `
        )
        .join('');
      thermalEl.textContent = computeThermalSummary(outfitItems);
      paletteBar.classList.remove('hidden');
    } else {
      paletteBar.classList.add('hidden');
    }
  }

  // Skóre a vysvětlení
  const totalScore = Math.round(activeOutfit.score ?? 0);
  const weatherScore = Math.round(activeOutfit.weather_fit_score ?? 0);
  const colorScore = Math.round(activeOutfit.color_harmony_score ?? 0);
  const styleScore = Math.round(activeOutfit.style_score ?? 0);
  const tier = getScoreTier(totalScore);

  const totalScoreEl = $('outfit-total-score');
  const totalCircleEl = $('outfit-total-score-badge');
  const scoreLabelEl = $('outfit-score-label');
  if (totalScoreEl) totalScoreEl.textContent = String(totalScore);
  if (totalCircleEl) totalCircleEl.className = `score-circle ${tier.cls}`.trim();
  if (scoreLabelEl) scoreLabelEl.textContent = tier.label;

  setScoreBar('score-weather-val', 'score-weather-bar', weatherScore);
  setScoreBar('score-color-val', 'score-color-bar', colorScore);
  setScoreBar('score-style-val', 'score-style-bar', styleScore);

  const reasoningEl = $('outfit-reasoning');
  if (reasoningEl) {
    reasoningEl.textContent = activeOutfit.reasoning || 'Vybráno s ohledem na aktuální počasí a sladění barev.';
  }

  // Praktické tipy
  const tipsWrap = $('outfit-tips-wrap');
  const tipsList = $('outfit-tips-list');
  const tips = Array.isArray(activeOutfit.tips) ? activeOutfit.tips : [];
  if (tipsWrap && tipsList) {
    if (tips.length > 0) {
      tipsWrap.classList.remove('hidden');
      tipsList.innerHTML = tips.map((t) => `<li>${escapeHtml(t)}</li>`).join('');
    } else {
      tipsWrap.classList.add('hidden');
      tipsList.innerHTML = '';
    }
  }

  // Tlačítko Uložit outfit + stav inline formuláře
  const saveBtn = $('btn-save-outfit');
  const saveBtnText = $('btn-save-outfit-text');
  const saveForm = $('save-outfit-form');
  const alreadySaved = state.outfit.savedHashes.has(activeOutfit.id_hash);
  if (saveBtn && saveBtnText) {
    saveBtn.disabled = false;
    saveBtn.classList.toggle('hidden', state.outfit.saveFormOpen);
    saveBtnText.textContent = alreadySaved ? 'Outfit uložen ✓ (uložit znovu)' : 'Uložit outfit';
  }
  if (saveForm) {
    saveForm.classList.toggle('hidden', !state.outfit.saveFormOpen);
  }

  // Alternativní varianty
  const variantsList = $('outfit-variants-list');
  if (variantsWrap && variantsList) {
    if (outfits.length > 1) {
      variantsWrap.classList.remove('hidden');
      variantsList.innerHTML = outfits
        .map((variant, idx) => {
          const isActive = idx === state.outfit.activeVariantIdx;
          const vScore = Math.round(variant.score ?? 0);
          const vTier = getScoreTier(vScore);
          const thumbs = (variant.items || [])
            .map(
              (item) =>
                `<img class="variant-thumb" src="${escapeHtml(getGarmentImage(item, false))}" alt="${escapeHtml(item.name)}" loading="lazy" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG_DATA_URI}'">`
            )
            .join('');
          return `
            <button
              type="button"
              class="variant-card${isActive ? ' is-active' : ''}"
              role="tab"
              aria-selected="${isActive ? 'true' : 'false'}"
              data-variant-idx="${idx}"
            >
              <div class="variant-top">
                <span class="variant-label">Varianta ${idx + 1}</span>
                <span class="variant-score ${vTier.cls}">${vScore} %</span>
              </div>
              <p class="variant-title">${escapeHtml(variant.title || `Varianta ${idx + 1}`)}</p>
              <div class="variant-thumbs">${thumbs}</div>
            </button>
          `;
        })
        .join('');
    } else {
      variantsWrap.classList.add('hidden');
      variantsList.innerHTML = '';
    }
  }
}

function setScoreBar(valId, barId, score) {
  const valEl = $(valId);
  const barEl = $(barId);
  const clamped = Math.max(0, Math.min(100, Number(score) || 0));
  const tier = getScoreTier(clamped);

  if (valEl) valEl.textContent = `${clamped} %`;
  if (barEl) {
    barEl.style.width = `${clamped}%`;
    barEl.className = `progress-fill ${tier.cls}`.trim();
  }
}

function openInlineSaveOutfitForm() {
  const outfits = state.outfit.response?.outfits || [];
  const activeOutfit = outfits[state.outfit.activeVariantIdx];
  if (!activeOutfit) return;

  state.outfit.saveFormOpen = true;
  const titleInput = $('save-outfit-title-input');
  const notesInput = $('save-outfit-notes-input');
  if (titleInput) titleInput.value = activeOutfit.title || 'Můj uložený outfit';
  if (notesInput) notesInput.value = '';

  $('save-outfit-form')?.classList.remove('hidden');
  $('btn-save-outfit')?.classList.add('hidden');

  window.setTimeout(() => {
    titleInput?.focus();
    titleInput?.select();
  }, 20);
}

function closeInlineSaveOutfitForm() {
  state.outfit.saveFormOpen = false;
  $('save-outfit-form')?.classList.add('hidden');
  $('btn-save-outfit')?.classList.remove('hidden');
}

async function handleConfirmSaveOutfit(event) {
  event.preventDefault();
  const outfits = state.outfit.response?.outfits || [];
  const activeOutfit = outfits[state.outfit.activeVariantIdx];
  if (!activeOutfit) return;

  const customTitle = ($('save-outfit-title-input')?.value || '').trim() || activeOutfit.title || 'Uložený outfit';
  const customNotes = ($('save-outfit-notes-input')?.value || '').trim();

  const confirmBtn = $('btn-confirm-save-outfit');
  if (confirmBtn) confirmBtn.disabled = true;

  const weather = state.outfit.response?.weather || state.weather.report;
  const weatherSummary = weather
    ? `${weather.city}: ${Math.round(weather.temperature_c)} °C, ${weather.condition_label}`
    : '';

  const payload = {
    title: customTitle,
    occasion: activeOutfit.occasion || state.outfit.occasion,
    garment_ids: (activeOutfit.items || []).map((item) => item.id),
    weather_summary: weatherSummary,
    temperature_c: weather ? weather.temperature_c : null,
    reasoning: activeOutfit.reasoning || '',
    notes: customNotes,
  };

  try {
    await apiRequest('/api/outfits/saved', {
      method: 'POST',
      body: payload,
    });
    state.outfit.savedHashes.add(activeOutfit.id_hash);
    closeInlineSaveOutfitForm();
    renderOutfitStudio();
    showToast(`Outfit „${customTitle}“ byl uložen.`, 'success');
    await fetchLookbook(true);
  } catch (err) {
    showToast(err?.message || 'Nepodařilo se uložit outfit.', 'error');
  } finally {
    if (confirmBtn) confirmBtn.disabled = false;
  }
}

function lockGarmentAndBuildOutfit(garmentId) {
  const item = state.wardrobe.allItemsMap.get(garmentId);
  if (item && item.in_laundry) {
    showToast('Tento kus je v prádle. Nejprve ho vraťte z prádla zpět do šatníku.', 'warning');
    return;
  }

  state.outfit.lockedIds = [garmentId];
  state.outfit.excludeIds = [];
  state.outfit.seed = 1;

  renderLockedAndExcludedBars();
  switchView('outfit');
  fetchOutfitRecommendations();

  if (item) {
    showToast(`Sestavuji outfit s kusem „${item.name}“.`, 'info', 3000);
  }
}

function openSavedOutfitInStudio(savedId) {
  const saved = state.lookbook.items.find((o) => o.id === savedId);
  if (!saved) return;

  const availableIds = (saved.items || [])
    .filter((item) => !item.in_laundry)
    .map((item) => item.id);

  if (availableIds.length === 0) {
    showToast('Všechny kusy z tohoto uloženého outfitu jsou momentálně v prádle nebo byly smazány.', 'warning');
    return;
  }

  state.outfit.lockedIds = availableIds;
  state.outfit.excludeIds = [];
  state.outfit.seed = 1;

  if (saved.occasion && OCCASION_LABELS[saved.occasion]) {
    state.outfit.occasion = saved.occasion;
    document.querySelectorAll('#occasion-pills .pill-btn').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.occasion === saved.occasion);
    });
  }

  renderLockedAndExcludedBars();
  switchView('outfit');
  fetchOutfitRecommendations();
  showToast(`Otevírám „${saved.title}“ v návrhu outfitu.`, 'info', 3000);
}

/* ==========================================================================
   View 2: Wardrobe
   ========================================================================== */

function updateMobileFiltersBadge() {
  const f = state.wardrobe.filters;
  let activeCount = 0;
  if (f.season) activeCount += 1;
  if (f.style) activeCount += 1;
  if (f.color_family) activeCount += 1;
  if (f.hideLaundry) activeCount += 1;
  if (f.favoriteOnly) activeCount += 1;

  const badge = $('mobile-active-filters-badge');
  if (badge) {
    badge.textContent = String(activeCount);
    badge.classList.toggle('hidden', activeCount === 0);
  }
}

async function fetchWardrobe(silent = false) {
  state.wardrobe.isLoading = true;
  const loadingEl = $('wardrobe-loading');
  const gridEl = $('wardrobe-grid');
  const emptyEl = $('wardrobe-empty');

  if (!silent && state.wardrobe.items.length === 0) {
    loadingEl?.classList.remove('hidden');
    emptyEl?.classList.add('hidden');
  }

  const f = state.wardrobe.filters;
  const params = new URLSearchParams();
  if (f.category) params.set('category', f.category);
  if (f.season) params.set('season', f.season);
  if (f.style) params.set('style', f.style);
  if (f.color_family) params.set('color_family', f.color_family);
  if (f.q.trim()) params.set('q', f.q.trim());
  params.set('include_laundry', f.hideLaundry ? 'false' : 'true');
  params.set('favorite_only', f.favoriteOnly ? 'true' : 'false');

  updateMobileFiltersBadge();

  try {
    const data = await apiRequest(`/api/wardrobe?${params.toString()}`);
    state.wardrobe.items = Array.isArray(data?.items) ? data.items : [];
    state.wardrobe.stats = data?.stats || null;

    state.wardrobe.items.forEach((item) => {
      state.wardrobe.allItemsMap.set(item.id, item);
    });

    renderWardrobeStats();
    renderWardrobeGrid();
    renderLockedAndExcludedBars();
  } catch (err) {
    if (!silent) {
      showToast(err?.message || 'Nepodařilo se načíst šatník.', 'error');
    }
    if (gridEl && state.wardrobe.items.length === 0) {
      emptyEl?.classList.remove('hidden');
    }
  } finally {
    state.wardrobe.isLoading = false;
    loadingEl?.classList.add('hidden');
  }
}

function renderWardrobeStats() {
  const stats = state.wardrobe.stats;
  if (!stats) return;

  const totalEl = $('stat-total');
  const availEl = $('stat-available');
  const laundryEl = $('stat-laundry');
  const favEl = $('stat-favorites');

  if (totalEl) totalEl.textContent = String(stats.total ?? 0);
  if (availEl) availEl.textContent = String(stats.available ?? 0);
  if (laundryEl) laundryEl.textContent = String(stats.in_laundry ?? 0);
  if (favEl) favEl.textContent = String(stats.favorites ?? 0);

  updateWardrobeCountBadges(stats.total ?? 0);

  // Počty ke kategoriím + utlumení kategorií s 0 kusy
  const byCat = stats.by_category || {};
  document.querySelectorAll('#wardrobe-category-pills .pill-btn').forEach((btn) => {
    const cat = btn.dataset.category || '';
    const baseLabel = cat ? (CATEGORY_LABELS[cat] || cat) : 'Vše';
    const count = cat ? (byCat[cat] ?? 0) : (stats.total ?? 0);
    btn.classList.toggle('is-empty-cat', Boolean(cat) && count === 0);
    btn.innerHTML = `${escapeHtml(baseLabel)} <span class="pill-count">${count}</span>`;
  });
}

function buildGarmentCardHtml(item, mode = 'wardrobe') {
  const catLabel = CATEGORY_LABELS[item.category] || item.category;
  const seasonLabel = SEASON_LABELS[item.season] || item.season;
  const warmthText = WARMTH_LABELS[item.warmth_level] || 'Střední';
  const imgUrl = getGarmentImage(item, false);
  const hex = sanitizeHex(item.color_hex);
  const confPct = Math.round((Number(item.ai_confidence) || 0) * 100);

  const favLabel = item.is_favorite ? 'Odebrat z oblíbených' : 'Přidat do oblíbených';
  const laundryTip = item.in_laundry
    ? 'Vrátit z prádla zpět do šatníku'
    : 'Označit jako v prádle — nebude se nabízet do outfitů';

  const mediaTopBar =
    mode === 'wardrobe'
      ? `
        <div class="garment-media-topbar">
          <button
            type="button"
            class="laundry-pill-btn${item.in_laundry ? ' is-laundry' : ''}"
            data-toggle-laundry="${item.id}"
            title="${escapeHtml(laundryTip)}"
            aria-label="${escapeHtml(laundryTip)}"
            aria-pressed="${item.in_laundry ? 'true' : 'false'}"
          >
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M5 10h14l-1.5 9a2 2 0 0 1-2 1.7H8.5a2 2 0 0 1-2-1.7L5 10Z"/>
              <path d="M8 10 10.5 5M16 10 13.5 5M3.5 10h17"/>
            </svg>
            <span>${item.in_laundry ? 'V prádle' : 'Prádlo'}</span>
          </button>

          <div class="garment-quick-actions">
            <button
              type="button"
              class="icon-btn${item.is_favorite ? ' is-favorite' : ''}"
              data-toggle-favorite="${item.id}"
              title="${escapeHtml(favLabel)}"
              aria-label="${escapeHtml(favLabel)}"
              aria-pressed="${item.is_favorite ? 'true' : 'false'}"
            >
              <svg viewBox="0 0 24 24" width="16" height="16" fill="${item.is_favorite ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>
              </svg>
            </button>
          </div>
        </div>
      `
      : '';

  let footerActions = '';
  if (mode === 'upload') {
    footerActions = `
      <div class="garment-footer">
        <button type="button" class="btn btn-secondary btn-sm btn-build" data-open-garment="${item.id}">Upravit AI štítky (${confPct} %)</button>
      </div>
    `;
  } else {
    const buildBtnHtml = item.in_laundry
      ? `<button type="button" class="btn btn-secondary btn-sm btn-build btn-in-laundry-state" disabled title="Kus je v prádle — nejprve ho vraťte zpět do šatníku">V prádle</button>`
      : `<button type="button" class="btn btn-primary btn-sm btn-build" data-build-outfit="${item.id}">Sestavit outfit</button>`;

    footerActions = `
      <div class="garment-footer">
        ${buildBtnHtml}
        <button
          type="button"
          class="btn btn-secondary btn-edit-icon"
          data-open-garment="${item.id}"
          title="Upravit detail kusu"
          aria-label="Upravit detail: ${escapeHtml(item.name)}"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M12 20h9"/>
            <path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z"/>
          </svg>
        </button>
      </div>
    `;
  }

  return `
    <article class="garment-card${item.in_laundry ? ' is-in-laundry' : ''}" data-garment-id="${item.id}">
      <div class="garment-media" data-open-garment="${item.id}" role="button" tabindex="0" aria-label="Otevřít detail kusu ${escapeHtml(item.name)}">
        ${mediaTopBar}
        <img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(item.name)}" loading="lazy" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG_DATA_URI}'">
      </div>

      <div class="garment-body" data-open-garment="${item.id}">
        <span class="garment-subcat" title="${escapeHtml(catLabel)} · ${escapeHtml(item.subcategory || '')}">${escapeHtml(item.subcategory || catLabel)}</span>
        <h3 class="garment-name" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</h3>
        <div class="garment-meta-row">
          <span class="garment-color-chip">
            <span class="color-dot" style="background-color: ${hex}" aria-hidden="true"></span>
            <span>${escapeHtml(item.color_name || 'Neutrální')}</span>
          </span>
          <span class="tag-pill">${escapeHtml(seasonLabel)}</span>
        </div>
        <div class="warmth-indicator" title="Hřejivost ${item.warmth_level} z 5 (${escapeHtml(warmthText)})">
          <span class="warmth-dots" aria-hidden="true">${buildWarmthDots(item.warmth_level)}</span>
          <span>${escapeHtml(warmthText)} (${item.warmth_level}/5)</span>
        </div>
      </div>

      ${footerActions}
    </article>
  `;
}

function renderWardrobeGrid() {
  const grid = $('wardrobe-grid');
  const emptyEl = $('wardrobe-empty');
  const countEl = $('wardrobe-showing-count');
  if (!grid || !emptyEl) return;

  const items = state.wardrobe.items;
  if (countEl) {
    countEl.textContent = `Zobrazeno ${pluralizeCz(items.length, 'kus', 'kusy', 'kusů')}`;
  }

  if (items.length === 0) {
    grid.innerHTML = '';
    emptyEl.classList.remove('hidden');

    const totalInDb = state.wardrobe.stats?.total ?? 0;
    const titleEl = $('wardrobe-empty-title');
    const textEl = $('wardrobe-empty-text');
    const actionsEl = $('wardrobe-empty-actions');

    if (totalInDb === 0) {
      if (titleEl) titleEl.textContent = 'Váš šatník je zatím prázdný';
      if (textEl) textEl.textContent = 'Nahrajte své první fotky oblečení nebo jedním kliknutím načtěte vzorový šatník.';
      if (actionsEl) {
        actionsEl.innerHTML = `
          <button type="button" class="btn btn-primary" data-nav-go="upload">Nahrát oblečení</button>
          <button type="button" class="btn btn-secondary" data-trigger-demo="1">Načíst vzorový šatník (20 fotek)</button>
        `;
      }
    } else {
      if (titleEl) titleEl.textContent = 'Žádný kus neodpovídá zvoleným filtrům';
      if (textEl) textEl.textContent = 'Zkuste zrušit část filtrů nebo změnit hledaný výraz.';
      if (actionsEl) {
        actionsEl.innerHTML = '<button type="button" class="btn btn-secondary" id="btn-wardrobe-empty-reset">Zrušit filtry</button>';
      }
    }
    return;
  }

  emptyEl.classList.add('hidden');
  grid.innerHTML = items.map((item) => buildGarmentCardHtml(item, 'wardrobe')).join('');
}

function resetWardrobeFilters() {
  state.wardrobe.filters = {
    q: '',
    category: '',
    season: '',
    style: '',
    color_family: '',
    hideLaundry: false,
    favoriteOnly: false,
  };

  const searchInput = $('wardrobe-search');
  if (searchInput) searchInput.value = '';
  const seasonSelect = $('filter-season');
  if (seasonSelect) seasonSelect.value = '';
  const styleSelect = $('filter-style');
  if (styleSelect) styleSelect.value = '';
  const colorSelect = $('filter-color-family');
  if (colorSelect) colorSelect.value = '';
  const hideLaundry = $('filter-hide-laundry');
  if (hideLaundry) hideLaundry.checked = false;
  const favOnly = $('filter-favorite-only');
  if (favOnly) favOnly.checked = false;

  document.querySelectorAll('#wardrobe-category-pills .pill-btn').forEach((btn) => {
    btn.classList.toggle('is-active', (btn.dataset.category || '') === '');
  });

  fetchWardrobe();
}

async function toggleGarmentQuickFlag(garmentId, field) {
  const existing = state.wardrobe.allItemsMap.get(garmentId);
  if (!existing) return;

  const nextValue = !existing[field];
  try {
    const updated = await apiRequest(`/api/wardrobe/${garmentId}`, {
      method: 'PATCH',
      body: { [field]: nextValue },
    });
    state.wardrobe.allItemsMap.set(updated.id, updated);

    if (field === 'in_laundry' && nextValue) {
      state.outfit.lockedIds = state.outfit.lockedIds.filter((id) => id !== garmentId);
      renderLockedAndExcludedBars();
      showToast(`„${updated.name}“ je v prádle — nebude se nabízet do outfitů.`, 'info');
    } else if (field === 'in_laundry' && !nextValue) {
      showToast(`„${updated.name}“ je zpět v šatníku.`, 'success');
    } else if (field === 'is_favorite') {
      showToast(
        nextValue ? `„${updated.name}“ přidáno do oblíbených.` : `„${updated.name}“ odebráno z oblíbených.`,
        'info',
        2600
      );
    }

    await fetchWardrobe(true);
    if (field === 'in_laundry') {
      fetchOutfitRecommendations();
    }
  } catch (err) {
    showToast(err?.message || 'Nepodařilo se uložit změnu.', 'error');
  }
}

/* ==========================================================================
   Modal: Detail & Manual AI Correction
   ========================================================================== */

async function openGarmentModal(garmentId) {
  const modal = $('garment-modal');
  if (!modal) return;

  clearToasts();
  state.modal.previousFocus = document.activeElement;
  state.modal.previewMode = 'cutout';

  const garment = state.wardrobe.allItemsMap.get(garmentId) || null;
  if (garment) {
    populateGarmentModal(garment);
  }

  modal.classList.remove('hidden');
  document.body.classList.add('modal-open');
  $('modal-delete-confirm')?.classList.add('hidden');

  try {
    const fresh = await apiRequest(`/api/wardrobe/${garmentId}`);
    state.wardrobe.allItemsMap.set(fresh.id, fresh);
    populateGarmentModal(fresh);
  } catch (err) {
    if (!garment) {
      closeGarmentModal();
      showToast(err?.message || 'Nepodařilo se načíst detail kusu.', 'error');
    }
  }

  window.setTimeout(() => {
    $('btn-close-modal')?.focus();
  }, 20);
}

function closeGarmentModal() {
  const modal = $('garment-modal');
  if (!modal) return;
  modal.classList.add('hidden');
  document.body.classList.remove('modal-open');
  $('modal-delete-confirm')?.classList.add('hidden');
  state.modal.garment = null;

  if (state.modal.previousFocus && typeof state.modal.previousFocus.focus === 'function') {
    state.modal.previousFocus.focus();
  }
}

function updateModalPreviewImage() {
  const garment = state.modal.garment;
  const img = $('modal-garment-img');
  const cutoutTab = $('btn-preview-cutout');
  const origTab = $('btn-preview-original');
  if (!garment || !img) return;

  const isCutout = state.modal.previewMode === 'cutout';
  if (cutoutTab) {
    cutoutTab.classList.toggle('is-active', isCutout);
    cutoutTab.setAttribute('aria-selected', isCutout ? 'true' : 'false');
  }
  if (origTab) {
    origTab.classList.toggle('is-active', !isCutout);
    origTab.setAttribute('aria-selected', !isCutout ? 'true' : 'false');
  }

  img.src = isCutout
    ? getGarmentImage(garment, true)
    : garment.image_url || getGarmentImage(garment, false);
  img.alt = garment.name || 'Náhled oblečení';
  img.onerror = () => {
    img.onerror = null;
    img.src = PLACEHOLDER_IMG_DATA_URI;
  };
}

function updateWarmthDescription(level) {
  const n = Math.max(1, Math.min(5, Number(level) || 3));
  const descEl = $('edit-warmth-desc');
  if (descEl) {
    descEl.textContent = `${n}/5 · ${WARMTH_LABELS[n] || 'Střední'}`;
  }
}

function populateGarmentModal(garment) {
  state.modal.garment = garment;

  const titleEl = $('modal-garment-title');
  if (titleEl) titleEl.textContent = garment.name || 'Detail kusu';

  updateModalPreviewImage();

  // Transparentní AI sekce (bez zbytečného technického žargonu)
  const confPct = Math.max(0, Math.min(100, Math.round((Number(garment.ai_confidence) || 0) * 100)));
  const confEl = $('modal-ai-confidence');
  const confBar = $('modal-ai-confidence-bar');
  const verdictEl = $('modal-ai-verdict');
  const predsEl = $('modal-ai-predictions');
  const modelHint = $('modal-ai-model-info');

  if (confEl) confEl.textContent = `${confPct} %`;
  if (confBar) {
    confBar.style.width = `${confPct}%`;
    confBar.className = `progress-fill ${confPct >= 70 ? '' : confPct >= 45 ? 'is-mid' : 'is-low'}`.trim();
  }
  if (verdictEl) {
    if (confPct >= 75) {
      verdictEl.textContent = 'AI si byla zařazením velmi jistá.';
    } else if (confPct >= 45) {
      verdictEl.textContent = 'Střední jistota — doporučujeme zkontrolovat typ a hřejivost.';
    } else {
      verdictEl.textContent = 'Nižší jistota — fotka mohla být méně zřetelná, prosím ověřte štítky.';
    }
  }
  if (modelHint) {
    modelHint.title = `Rozpoznáno lokálně modelem ${garment.ai_model || 'Fashion-CLIP'}`;
  }

  if (predsEl) {
    const preds = Array.isArray(garment.ai_top_predictions) ? garment.ai_top_predictions.slice(0, 3) : [];
    if (preds.length === 0) {
      predsEl.innerHTML = '<p class="muted-note">Detailní pořadí tipů není u tohoto kusu k dispozici.</p>';
    } else {
      predsEl.innerHTML = preds
        .map((pred) => {
          const pct = Math.max(0, Math.min(100, Math.round((Number(pred.score) || 0) * 100)));
          const catLabel = CATEGORY_LABELS[pred.category] || pred.category;
          return `
            <div class="ai-pred-item">
              <div class="ai-pred-head">
                <span class="ai-pred-label">${escapeHtml(pred.label)} <span class="ai-pred-cat">(${escapeHtml(catLabel)})</span></span>
                <strong>${pct} %</strong>
              </div>
              <div class="ai-pred-bar">
                <div class="ai-pred-fill" style="width: ${pct}%"></div>
              </div>
            </div>
          `;
        })
        .join('');
    }
  }

  // Formulářová pole
  const setVal = (id, val) => {
    const el = $(id);
    if (el) el.value = val ?? '';
  };

  setVal('edit-garment-id', garment.id);
  setVal('edit-name', garment.name);
  setVal('edit-category', garment.category || 'top');
  setVal('edit-subcategory', garment.subcategory || '');
  setVal('edit-season', garment.season || 'all_season');
  setVal('edit-style', garment.style || 'casual');
  setVal('edit-warmth', garment.warmth_level ?? 3);
  updateWarmthDescription(garment.warmth_level ?? 3);

  setVal('edit-color-hex', sanitizeHex(garment.color_hex));
  setVal('edit-color-name', garment.color_name || '');
  setVal('edit-color-family', garment.color_family || 'neutral');
  setVal('edit-notes', garment.notes || '');

  const tags = new Set(Array.isArray(garment.weather_tags) ? garment.weather_tags : []);
  const setChecked = (id, checked) => {
    const el = $(id);
    if (el) el.checked = Boolean(checked);
  };

  setChecked('edit-tag-rain', tags.has('rain_ok'));
  setChecked('edit-tag-wind', tags.has('wind_ok'));
  setChecked('edit-tag-breathable', tags.has('breathable'));
  setChecked('edit-tag-layerable', tags.has('layerable'));
  setChecked('edit-in-laundry', garment.in_laundry);
  setChecked('edit-is-favorite', garment.is_favorite);
}

async function handleSaveGarmentForm(event) {
  event.preventDefault();
  const id = Number($('edit-garment-id')?.value);
  if (!id) return;

  const name = ($('edit-name')?.value || '').trim();
  const subcategory = ($('edit-subcategory')?.value || '').trim();
  if (!name || !subcategory) {
    showToast('Vyplňte prosím název i přesný typ oblečení.', 'warning');
    return;
  }

  const weatherTags = [];
  if ($('edit-tag-rain')?.checked) weatherTags.push('rain_ok');
  if ($('edit-tag-wind')?.checked) weatherTags.push('wind_ok');
  if ($('edit-tag-breathable')?.checked) weatherTags.push('breathable');
  if ($('edit-tag-layerable')?.checked) weatherTags.push('layerable');

  const payload = {
    name,
    category: $('edit-category')?.value || 'top',
    subcategory,
    season: $('edit-season')?.value || 'all_season',
    style: $('edit-style')?.value || 'casual',
    warmth_level: Number($('edit-warmth')?.value || 3),
    color_hex: sanitizeHex($('edit-color-hex')?.value),
    color_name: ($('edit-color-name')?.value || '').trim() || 'Neutrální',
    color_family: $('edit-color-family')?.value || 'neutral',
    weather_tags: weatherTags,
    in_laundry: Boolean($('edit-in-laundry')?.checked),
    is_favorite: Boolean($('edit-is-favorite')?.checked),
    notes: ($('edit-notes')?.value || '').trim(),
  };

  const saveBtn = $('btn-save-garment');
  if (saveBtn) saveBtn.disabled = true;

  try {
    const updated = await apiRequest(`/api/wardrobe/${id}`, {
      method: 'PATCH',
      body: payload,
    });
    state.wardrobe.allItemsMap.set(updated.id, updated);
    if (updated.in_laundry) {
      state.outfit.lockedIds = state.outfit.lockedIds.filter((lid) => lid !== updated.id);
    }

    closeGarmentModal();
    showToast(`Změny u kusu „${updated.name}“ byly uloženy.`, 'success');
    await Promise.all([fetchWardrobe(true), fetchOutfitRecommendations(), fetchLookbook(true)]);
  } catch (err) {
    showToast(err?.message || 'Nepodařilo se uložit změny.', 'error');
  } finally {
    if (saveBtn) saveBtn.disabled = false;
  }
}

async function handleReanalyzeGarment() {
  const id = Number($('edit-garment-id')?.value);
  if (!id) return;

  const btn = $('btn-reanalyze-garment');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Analyzuji pomocí AI…';
  }

  try {
    const updated = await apiRequest(`/api/wardrobe/${id}/reanalyze`, {
      method: 'POST',
    });
    state.wardrobe.allItemsMap.set(updated.id, updated);
    populateGarmentModal(updated);
    showToast('AI znovu vyhodnotila fotku a aktualizovala štítky.', 'success');
    await Promise.all([fetchWardrobe(true), fetchOutfitRecommendations(), fetchLookbook(true)]);
  } catch (err) {
    showToast(err?.message || 'Opětovná AI analýza se nezdařila.', 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = 'Znovu analyzovat pomocí AI';
    }
  }
}

async function handleConfirmDeleteGarment() {
  const id = Number($('edit-garment-id')?.value);
  if (!id) return;

  const confirmBtn = $('btn-confirm-delete-garment');
  if (confirmBtn) confirmBtn.disabled = true;

  try {
    await apiRequest(`/api/wardrobe/${id}`, { method: 'DELETE' });
    state.wardrobe.allItemsMap.delete(id);
    state.outfit.lockedIds = state.outfit.lockedIds.filter((lid) => lid !== id);
    state.outfit.excludeIds = state.outfit.excludeIds.filter((eid) => eid !== id);

    closeGarmentModal();
    showToast('Kus byl odstraněn ze šatníku.', 'success');
    await Promise.all([fetchWardrobe(true), fetchOutfitRecommendations(), fetchLookbook(true), fetchHealth()]);
  } catch (err) {
    showToast(err?.message || 'Nepodařilo se smazat kus ze šatníku.', 'error');
  } finally {
    if (confirmBtn) confirmBtn.disabled = false;
  }
}

/* ==========================================================================
   View 3: Upload Photos, ZIP & Demo Import
   ========================================================================== */

function clearUploadFeedback() {
  $('upload-summary-banner')?.classList.add('hidden');
  $('upload-errors-box')?.classList.add('hidden');
  const errContent = $('upload-errors-content');
  if (errContent) errContent.innerHTML = '';
}

function showUploadInlineError(filename, message) {
  const section = $('upload-results');
  const errorsBox = $('upload-errors-box');
  const errorsContent = $('upload-errors-content');
  if (!section || !errorsBox || !errorsContent) return;

  section.classList.remove('hidden');
  errorsContent.innerHTML = `<strong>Soubor se nepodařilo zpracovat:</strong><ul class="upload-errors-list"><li><strong>${escapeHtml(filename)}</strong>: ${escapeHtml(message)}</li></ul>`;
  errorsBox.classList.remove('hidden');
  section.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function setUploadBusy(busy, title = '', subtitle = '') {
  state.uploading = busy;
  const progress = $('upload-progress');
  const titleEl = $('upload-progress-title');
  const subEl = $('upload-progress-sub');
  const demoBtn = $('btn-import-demo');
  const emptyDemoBtn = $('btn-empty-import-demo');

  if (progress) progress.classList.toggle('hidden', !busy);
  if (title && titleEl) titleEl.textContent = title;
  if (subtitle && subEl) subEl.textContent = subtitle;
  if (demoBtn) demoBtn.disabled = busy;
  if (emptyDemoBtn) emptyDemoBtn.disabled = busy;
}

function renderUploadResults(result) {
  const section = $('upload-results');
  const summaryBox = $('upload-summary-banner');
  const errorsBox = $('upload-errors-box');
  const errorsContent = $('upload-errors-content');
  const itemsSection = $('upload-items-section');
  const grid = $('upload-results-grid');

  if (!section) return;
  section.classList.remove('hidden');

  const items = Array.isArray(result?.items) ? result.items : [];
  const errors = Array.isArray(result?.errors) ? result.errors : [];
  const skipped = Number(result?.skipped ?? 0);
  const ms = Number(result?.processing_ms ?? 0);
  const secText = ms > 0 ? ` (zpracováno za ${formatDecimalCz(ms / 1000, 1)} s)` : '';

  if (summaryBox) {
    if (items.length > 0) {
      const skipPart = skipped > 0 ? ` Přeskočeno duplicit: ${skipped}.` : '';
      summaryBox.textContent = `${formatAddedCountCz(items.length)}${secText}.${skipPart}`;
      summaryBox.className = 'inline-alert inline-alert-success';
      summaryBox.classList.remove('hidden');
    } else if (skipped > 0 && errors.length === 0) {
      summaryBox.textContent = `Všechny nahrané kusy už v šatníku máte (přeskočeno: ${skipped}).`;
      summaryBox.className = 'inline-alert inline-alert-info';
      summaryBox.classList.remove('hidden');
    } else {
      summaryBox.classList.add('hidden');
    }
  }

  if (errorsBox && errorsContent) {
    if (errors.length > 0) {
      const listHtml = errors
        .map((e) => `<li><strong>${escapeHtml(e.filename)}</strong>: ${escapeHtml(e.error)}</li>`)
        .join('');
      errorsContent.innerHTML = `<strong>Některé soubory se nepodařilo zpracovat (${errors.length}):</strong><ul class="upload-errors-list">${listHtml}</ul>`;
      errorsBox.classList.remove('hidden');
    } else {
      errorsBox.classList.add('hidden');
      errorsContent.innerHTML = '';
    }
  }

  if (itemsSection && grid) {
    if (items.length > 0) {
      items.forEach((item) => state.wardrobe.allItemsMap.set(item.id, item));
      itemsSection.classList.remove('hidden');
      grid.innerHTML = items.map((item) => buildGarmentCardHtml(item, 'upload')).join('');
    } else {
      itemsSection.classList.add('hidden');
      grid.innerHTML = '';
    }
  }

  if (items.length > 0 || errors.length > 0) {
    section.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
}

async function uploadPhotoFiles(fileList) {
  if (state.uploading) return;
  const files = Array.from(fileList || []);
  if (files.length === 0) return;

  clearUploadFeedback();

  const formData = new FormData();
  files.forEach((file) => formData.append('files', file));

  setUploadBusy(
    true,
    `Analyzuji ${pluralizeCz(files.length, 'fotku', 'fotky', 'fotek')} pomocí AI…`,
    'Ořezávám oblečení, rozpoznávám barvu, kategorii a hřejivost.'
  );

  try {
    const result = await apiRequest('/api/wardrobe/upload', {
      method: 'POST',
      body: formData,
    });
    renderUploadResults(result);
    if ((result.items || []).length > 0) {
      showToast(`${formatAddedCountCz(result.items.length)} do šatníku.`, 'success');
    }
    await Promise.all([fetchWardrobe(true), fetchOutfitRecommendations(), fetchHealth()]);
  } catch (err) {
    showUploadInlineError('Nahrání fotek', err?.message || 'Nahrávání fotek selhalo.');
  } finally {
    setUploadBusy(false);
    const input = $('photo-file-input');
    if (input) input.value = '';
  }
}

async function uploadZipArchive(file) {
  if (state.uploading || !file) return;

  clearUploadFeedback();

  if (!file.name.toLowerCase().endsWith('.zip')) {
    showUploadInlineError(file.name, 'Vyberte prosím archiv s příponou .zip.');
    const input = $('zip-file-input');
    if (input) input.value = '';
    return;
  }

  const formData = new FormData();
  formData.append('file', file);

  setUploadBusy(
    true,
    `Rozbaluji a analyzuji archiv „${file.name}“…`,
    'U většího množství fotek může analýza pomocí AI trvat několik sekund.'
  );

  try {
    const result = await apiRequest('/api/wardrobe/upload-zip', {
      method: 'POST',
      body: formData,
    });
    renderUploadResults(result);
    if ((result.items || []).length > 0) {
      showToast(`Ze ZIP archivu: ${formatAddedCountCz(result.items.length).toLowerCase()}.`, 'success');
    } else if ((result.skipped || 0) > 0 && (result.errors || []).length === 0) {
      showToast('Fotky z archivu už v šatníku existují.', 'info');
    }
    await Promise.all([fetchWardrobe(true), fetchOutfitRecommendations(), fetchHealth()]);
  } catch (err) {
    showUploadInlineError(file.name, err?.message || 'Import ZIP archivu se nezdařil.');
  } finally {
    setUploadBusy(false);
    const input = $('zip-file-input');
    if (input) input.value = '';
  }
}

async function handleImportDemoWardrobe() {
  if (state.uploading) return;

  clearUploadFeedback();
  setUploadBusy(
    true,
    'Načítám vzorový šatník (20 fotek)…',
    'AI právě rozpoznává všechny kusy a připravuje čisté výřezy.'
  );

  try {
    const result = await apiRequest('/api/wardrobe/import-demo', {
      method: 'POST',
    });

    if (state.activeView === 'upload') {
      renderUploadResults(result);
    }

    const added = (result.items || []).length;
    const skipped = Number(result.skipped || 0);
    if (added > 0) {
      showToast(`Vzorový šatník načten — ${formatAddedCountCz(added).toLowerCase()}.`, 'success');
    } else if (skipped > 0) {
      showToast('Všech 20 vzorových kusů už ve svém šatníku máte.', 'info');
    }

    await Promise.all([fetchWardrobe(true), fetchOutfitRecommendations(), fetchHealth()]);
  } catch (err) {
    if (state.activeView === 'upload') {
      showUploadInlineError('Vzorový šatník', err?.message || 'Nepodařilo se načíst vzorový šatník.');
    } else {
      showToast(err?.message || 'Nepodařilo se načíst vzorový šatník.', 'error');
    }
  } finally {
    setUploadBusy(false);
  }
}

/* ==========================================================================
   View 4: Uložené outfity (ex-Lookbook)
   ========================================================================== */

async function fetchLookbook(silent = false) {
  state.lookbook.isLoading = true;
  const loadingEl = $('lookbook-loading');
  const emptyEl = $('lookbook-empty');

  if (!silent && state.lookbook.items.length === 0) {
    loadingEl?.classList.remove('hidden');
    emptyEl?.classList.add('hidden');
  }

  try {
    const data = await apiRequest('/api/outfits/saved');
    state.lookbook.items = Array.isArray(data) ? data : [];

    state.lookbook.items.forEach((outfit) => {
      (outfit.items || []).forEach((item) => {
        state.wardrobe.allItemsMap.set(item.id, item);
      });
    });

    updateLookbookCountBadges(state.lookbook.items.length);
    renderLookbook();
  } catch (err) {
    if (!silent) {
      showToast(err?.message || 'Nepodařilo se načíst uložené outfity.', 'error');
    }
  } finally {
    state.lookbook.isLoading = false;
    loadingEl?.classList.add('hidden');
  }
}

function renderLookbook() {
  const grid = $('lookbook-grid');
  const emptyEl = $('lookbook-empty');
  if (!grid || !emptyEl) return;

  if (state.lookbook.items.length === 0) {
    grid.innerHTML = '';
    emptyEl.classList.remove('hidden');
    return;
  }

  emptyEl.classList.add('hidden');
  grid.innerHTML = state.lookbook.items
    .map((outfit) => {
      const occLabel = OCCASION_LABELS[outfit.occasion] || outfit.occasion || 'Běžný den';
      const dateStr = formatCzechDate(outfit.created_at);
      const isConfirming = state.lookbook.pendingDeleteId === outfit.id;

      const piecesHtml = (outfit.items || [])
        .map(
          (item) => `
            <button type="button" class="lookbook-piece" data-open-garment="${item.id}" title="${escapeHtml(item.name)}">
              <img src="${escapeHtml(getGarmentImage(item, false))}" alt="${escapeHtml(item.name)}" loading="lazy" onerror="this.onerror=null;this.src='${PLACEHOLDER_IMG_DATA_URI}'">
              <span class="lookbook-piece-name">${escapeHtml(item.name)}</span>
            </button>
          `
        )
        .join('');

      const footerActions = isConfirming
        ? `
          <div class="inline-confirm-row">
            <span>Opravdu smazat?</span>
            <button type="button" class="btn btn-danger btn-sm" data-confirm-delete-lookbook="${outfit.id}">Ano, smazat</button>
            <button type="button" class="btn btn-secondary btn-sm" data-cancel-delete-lookbook="${outfit.id}">Zrušit</button>
          </div>
        `
        : `
          <div class="lookbook-footer-actions">
            <button type="button" class="btn btn-primary btn-sm" data-open-saved-outfit="${outfit.id}">Otevřít v návrhu outfitu</button>
            <button type="button" class="btn btn-danger-ghost btn-sm" data-ask-delete-lookbook="${outfit.id}">Smazat</button>
          </div>
        `;

      return `
        <article class="card lookbook-card">
          <div class="lookbook-head">
            <div>
              <span class="lookbook-date">${escapeHtml(dateStr)}</span>
              <h2 class="lookbook-title">${escapeHtml(outfit.title)}</h2>
            </div>
            <span class="tag-pill">${escapeHtml(occLabel)}</span>
          </div>

          ${
            outfit.weather_summary
              ? `<div class="lookbook-weather-line"><span>Počasí: ${escapeHtml(outfit.weather_summary)}</span></div>`
              : ''
          }

          <div class="lookbook-items-strip">${piecesHtml}</div>

          ${outfit.notes ? `<p class="lookbook-notes">${escapeHtml(outfit.notes)}</p>` : ''}

          ${outfit.reasoning ? `<p class="lookbook-reasoning">${escapeHtml(outfit.reasoning)}</p>` : ''}

          <div class="lookbook-footer">
            <span class="muted-note">${pluralizeCz((outfit.items || []).length, 'kus', 'kusy', 'kusů')}</span>
            ${footerActions}
          </div>
        </article>
      `;
    })
    .join('');
}

async function handleDeleteSavedOutfit(savedId) {
  try {
    await apiRequest(`/api/outfits/saved/${savedId}`, { method: 'DELETE' });
    state.lookbook.pendingDeleteId = null;
    state.lookbook.items = state.lookbook.items.filter((o) => o.id !== savedId);
    updateLookbookCountBadges(state.lookbook.items.length);
    renderLookbook();
    showToast('Uložený outfit byl smazán.', 'success');
  } catch (err) {
    showToast(err?.message || 'Nepodařilo se smazat uložený outfit.', 'error');
  }
}

/* ==========================================================================
   Event Binding
   ========================================================================== */

function bindEvents() {
  // Navigace (desktop + tablet + mobilní spodní lišta)
  $('brand-home-btn')?.addEventListener('click', () => switchView('outfit'));

  document.querySelectorAll('.nav-tab, .mobile-nav-tab').forEach((tab) => {
    tab.addEventListener('click', () => switchView(tab.dataset.view));
  });

  // Mobilní rozbalení/sbalení karty počasí
  $('btn-toggle-weather-mobile')?.addEventListener('click', () => {
    setMobileWeatherExpanded(!state.weather.mobileExpanded);
  });

  // Zavření chybové hlášky počasí
  $('btn-close-weather-error')?.addEventListener('click', clearWeatherError);

  // Vyhledávání města + našeptávač
  const cityInput = $('weather-city-input');
  const cityForm = $('weather-search-form');
  const cityList = $('weather-city-suggestions');

  cityInput?.addEventListener('input', (e) => {
    clearWeatherError();
    const val = e.target.value;
    window.clearTimeout(citySearchTimer);
    citySearchTimer = window.setTimeout(() => searchCitySuggestions(val), 240);
  });

  cityInput?.addEventListener('keydown', (e) => {
    const isListOpen = cityList && !cityList.classList.contains('hidden') && state.weather.suggestions.length > 0;
    if (!isListOpen) return;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      state.weather.highlightedIdx = (state.weather.highlightedIdx + 1) % state.weather.suggestions.length;
      updateHighlightedSuggestion();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      state.weather.highlightedIdx =
        (state.weather.highlightedIdx - 1 + state.weather.suggestions.length) % state.weather.suggestions.length;
      updateHighlightedSuggestion();
    } else if (e.key === 'Enter' && state.weather.highlightedIdx >= 0) {
      e.preventDefault();
      const chosen = state.weather.suggestions[state.weather.highlightedIdx];
      if (chosen) selectCityOption(chosen);
    } else if (e.key === 'Escape') {
      hideCitySuggestions();
    }
  });

  cityForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    handleManualCitySearch(cityInput?.value || '');
  });

  cityList?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-suggestion-idx]');
    if (!btn) return;
    const idx = Number(btn.dataset.suggestionIdx);
    const chosen = state.weather.suggestions[idx];
    if (chosen) selectCityOption(chosen);
  });

  document.addEventListener('click', (e) => {
    if (!e.target.closest('#weather-search-form')) {
      hideCitySuggestions();
    }
  });

  // Rychlá volba měst
  document.querySelectorAll('.quick-city-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const city = btn.dataset.city;
      if (!city) return;
      citySearchSeq += 1;
      clearWeatherError();
      hideCitySuggestions();
      state.weather.city = city;
      state.weather.lat = null;
      state.weather.lon = null;
      state.weather.preset = null;
      if (cityInput) cityInput.value = city;
      syncQuickCityAndDayControls();
      renderWeatherPresets();
      fetchOutfitRecommendations();
    });
  });

  // Přepínač Dnes / Zítra
  $('weather-day-switch')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-day-offset]');
    if (!btn) return;
    clearWeatherError();
    state.weather.dayOffset = Number(btn.dataset.dayOffset) === 1 ? 1 : 0;
    state.weather.preset = null;
    syncQuickCityAndDayControls();
    renderWeatherPresets();
    fetchOutfitRecommendations();
  });

  // Scénáře počasí (delegace)
  $('weather-presets-list')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-preset-id]');
    if (!btn) return;
    const presetId = btn.dataset.presetId;
    clearWeatherError();
    state.weather.preset = presetId === 'live' ? null : presetId;
    renderWeatherPresets();
    syncQuickCityAndDayControls();
    fetchOutfitRecommendations();
  });

  // Příležitosti
  $('occasion-pills')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-occasion]');
    if (!btn) return;
    state.outfit.occasion = btn.dataset.occasion;
    state.outfit.seed = 1;
    document.querySelectorAll('#occasion-pills .pill-btn').forEach((b) => {
      b.classList.toggle('is-active', b === btn);
    });
    fetchOutfitRecommendations();
  });

  // Jiná kombinace
  $('btn-shuffle-outfit')?.addEventListener('click', () => {
    state.outfit.seed += 1;
    fetchOutfitRecommendations();
  });

  // Uzamčené & vynechané kusy
  $('locked-items-chips')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-unlock-id]');
    if (!btn) return;
    const id = Number(btn.dataset.unlockId);
    state.outfit.lockedIds = state.outfit.lockedIds.filter((lid) => lid !== id);
    renderLockedAndExcludedBars();
    fetchOutfitRecommendations();
  });

  $('btn-clear-locks')?.addEventListener('click', () => {
    state.outfit.lockedIds = [];
    renderLockedAndExcludedBars();
    fetchOutfitRecommendations();
  });

  $('excluded-items-chips')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-unexclude-id]');
    if (!btn) return;
    const id = Number(btn.dataset.unexcludeId);
    state.outfit.excludeIds = state.outfit.excludeIds.filter((eid) => eid !== id);
    renderLockedAndExcludedBars();
    fetchOutfitRecommendations();
  });

  $('btn-clear-excludes')?.addEventListener('click', () => {
    state.outfit.excludeIds = [];
    renderLockedAndExcludedBars();
    fetchOutfitRecommendations();
  });

  // Proklik z varování šatníku (např. „Přidat obuv →“)
  $('outfit-warnings')?.addEventListener('click', (e) => {
    const navBtn = e.target.closest('[data-nav-go]');
    if (navBtn) {
      switchView(navBtn.dataset.navGo);
    }
  });

  // Kliky v outfit studiu (uzamknout, vyměnit, otevřít detail)
  $('outfit-items-grid')?.addEventListener('click', (e) => {
    const lockBtn = e.target.closest('[data-toggle-lock]');
    if (lockBtn) {
      const id = Number(lockBtn.dataset.toggleLock);
      if (state.outfit.lockedIds.includes(id)) {
        state.outfit.lockedIds = state.outfit.lockedIds.filter((lid) => lid !== id);
      } else {
        state.outfit.lockedIds = [...state.outfit.lockedIds, id];
        state.outfit.excludeIds = state.outfit.excludeIds.filter((eid) => eid !== id);
      }
      renderLockedAndExcludedBars();
      fetchOutfitRecommendations();
      return;
    }

    const skipBtn = e.target.closest('[data-skip-garment]');
    if (skipBtn) {
      const id = Number(skipBtn.dataset.skipGarment);
      state.outfit.lockedIds = state.outfit.lockedIds.filter((lid) => lid !== id);
      if (!state.outfit.excludeIds.includes(id)) {
        state.outfit.excludeIds = [...state.outfit.excludeIds, id];
      }
      renderLockedAndExcludedBars();
      fetchOutfitRecommendations();
      return;
    }

    const openEl = e.target.closest('[data-open-garment]');
    if (openEl) {
      openGarmentModal(Number(openEl.dataset.openGarment));
    }
  });

  // Přepínání variant outfitu
  $('outfit-variants-list')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-variant-idx]');
    if (!btn) return;
    state.outfit.activeVariantIdx = Number(btn.dataset.variantIdx) || 0;
    state.outfit.saveFormOpen = false;
    renderOutfitStudio();
  });

  // Inline uložení outfitu s vlastním názvem a poznámkou
  $('btn-save-outfit')?.addEventListener('click', openInlineSaveOutfitForm);
  $('btn-cancel-save-outfit')?.addEventListener('click', closeInlineSaveOutfitForm);
  $('save-outfit-form')?.addEventListener('submit', handleConfirmSaveOutfit);

  // Prázdný stav outfitu
  $('btn-empty-go-upload')?.addEventListener('click', () => switchView('upload'));
  $('btn-empty-import-demo')?.addEventListener('click', handleImportDemoWardrobe);

  // Záložka Šatník: filtry a sbalení filtrů na mobilu
  $('btn-wardrobe-go-upload')?.addEventListener('click', () => switchView('upload'));

  $('btn-toggle-mobile-filters')?.addEventListener('click', () => {
    state.wardrobe.mobileFiltersOpen = !state.wardrobe.mobileFiltersOpen;
    const panel = $('wardrobe-filter-panel');
    const btn = $('btn-toggle-mobile-filters');
    if (panel) panel.classList.toggle('is-filters-open', state.wardrobe.mobileFiltersOpen);
    if (btn) btn.setAttribute('aria-expanded', state.wardrobe.mobileFiltersOpen ? 'true' : 'false');
  });

  $('wardrobe-search')?.addEventListener('input', (e) => {
    state.wardrobe.filters.q = e.target.value;
    window.clearTimeout(wardrobeSearchTimer);
    wardrobeSearchTimer = window.setTimeout(() => fetchWardrobe(), 220);
  });

  $('filter-season')?.addEventListener('change', (e) => {
    state.wardrobe.filters.season = e.target.value;
    fetchWardrobe();
  });

  $('filter-style')?.addEventListener('change', (e) => {
    state.wardrobe.filters.style = e.target.value;
    fetchWardrobe();
  });

  $('filter-color-family')?.addEventListener('change', (e) => {
    state.wardrobe.filters.color_family = e.target.value;
    fetchWardrobe();
  });

  $('wardrobe-category-pills')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-category]');
    if (!btn) return;
    state.wardrobe.filters.category = btn.dataset.category || '';
    document.querySelectorAll('#wardrobe-category-pills .pill-btn').forEach((b) => {
      b.classList.toggle('is-active', b === btn);
    });
    fetchWardrobe();
  });

  $('filter-hide-laundry')?.addEventListener('change', (e) => {
    state.wardrobe.filters.hideLaundry = e.target.checked;
    fetchWardrobe();
  });

  $('filter-favorite-only')?.addEventListener('change', (e) => {
    state.wardrobe.filters.favoriteOnly = e.target.checked;
    fetchWardrobe();
  });

  $('btn-reset-filters')?.addEventListener('click', resetWardrobeFilters);

  $('wardrobe-empty')?.addEventListener('click', (e) => {
    if (e.target.closest('#btn-wardrobe-empty-reset')) {
      resetWardrobeFilters();
    } else if (e.target.closest('[data-nav-go="upload"]')) {
      switchView('upload');
    } else if (e.target.closest('[data-trigger-demo]')) {
      handleImportDemoWardrobe();
    }
  });

  // Delegace akcí na kartách šatníku
  $('wardrobe-grid')?.addEventListener('click', (e) => {
    const favBtn = e.target.closest('[data-toggle-favorite]');
    if (favBtn) {
      e.stopPropagation();
      toggleGarmentQuickFlag(Number(favBtn.dataset.toggleFavorite), 'is_favorite');
      return;
    }

    const laundryBtn = e.target.closest('[data-toggle-laundry]');
    if (laundryBtn) {
      e.stopPropagation();
      toggleGarmentQuickFlag(Number(laundryBtn.dataset.toggleLaundry), 'in_laundry');
      return;
    }

    const buildBtn = e.target.closest('[data-build-outfit]');
    if (buildBtn) {
      e.stopPropagation();
      lockGarmentAndBuildOutfit(Number(buildBtn.dataset.buildOutfit));
      return;
    }

    const openEl = e.target.closest('[data-open-garment]');
    if (openEl) {
      openGarmentModal(Number(openEl.dataset.openGarment));
    }
  });

  $('wardrobe-grid')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      const media = e.target.closest('.garment-media[data-open-garment]');
      if (media) {
        e.preventDefault();
        openGarmentModal(Number(media.dataset.openGarment));
      }
    }
  });

  // Záložka Nahrát oblečení
  setupDropzone('photo-dropzone', 'photo-file-input', (files) => uploadPhotoFiles(files));
  setupDropzone('zip-dropzone', 'zip-file-input', (files) => {
    if (files && files[0]) uploadZipArchive(files[0]);
  });

  $('btn-import-demo')?.addEventListener('click', handleImportDemoWardrobe);
  $('btn-upload-go-wardrobe')?.addEventListener('click', () => switchView('wardrobe'));
  $('btn-close-upload-errors')?.addEventListener('click', () => {
    $('upload-errors-box')?.classList.add('hidden');
  });

  $('upload-results-grid')?.addEventListener('click', (e) => {
    const openEl = e.target.closest('[data-open-garment]');
    if (openEl) {
      openGarmentModal(Number(openEl.dataset.openGarment));
    }
  });

  // Záložka Uložené outfity
  $('btn-lookbook-go-outfit')?.addEventListener('click', () => switchView('outfit'));

  $('lookbook-grid')?.addEventListener('click', (e) => {
    const openStudio = e.target.closest('[data-open-saved-outfit]');
    if (openStudio) {
      openSavedOutfitInStudio(Number(openStudio.dataset.openSavedOutfit));
      return;
    }

    const askDel = e.target.closest('[data-ask-delete-lookbook]');
    if (askDel) {
      state.lookbook.pendingDeleteId = Number(askDel.dataset.askDeleteLookbook);
      renderLookbook();
      return;
    }

    const cancelDel = e.target.closest('[data-cancel-delete-lookbook]');
    if (cancelDel) {
      state.lookbook.pendingDeleteId = null;
      renderLookbook();
      return;
    }

    const confirmDel = e.target.closest('[data-confirm-delete-lookbook]');
    if (confirmDel) {
      handleDeleteSavedOutfit(Number(confirmDel.dataset.confirmDeleteLookbook));
      return;
    }

    const openPiece = e.target.closest('[data-open-garment]');
    if (openPiece) {
      openGarmentModal(Number(openPiece.dataset.openGarment));
    }
  });

  // Modal detailu a úpravy kusu
  $('btn-close-modal')?.addEventListener('click', closeGarmentModal);
  $('btn-cancel-modal')?.addEventListener('click', closeGarmentModal);

  $('garment-modal')?.addEventListener('click', (e) => {
    if (e.target === $('garment-modal')) {
      closeGarmentModal();
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const modal = $('garment-modal');
      if (modal && !modal.classList.contains('hidden')) {
        closeGarmentModal();
      }
    }
  });

  $('btn-preview-cutout')?.addEventListener('click', () => {
    state.modal.previewMode = 'cutout';
    updateModalPreviewImage();
  });

  $('btn-preview-original')?.addEventListener('click', () => {
    state.modal.previewMode = 'original';
    updateModalPreviewImage();
  });

  $('edit-warmth')?.addEventListener('input', (e) => {
    updateWarmthDescription(e.target.value);
  });

  $('garment-edit-form')?.addEventListener('submit', handleSaveGarmentForm);
  $('btn-reanalyze-garment')?.addEventListener('click', handleReanalyzeGarment);

  $('btn-modal-build-outfit')?.addEventListener('click', () => {
    const id = Number($('edit-garment-id')?.value);
    if (!id) return;
    if ($('edit-in-laundry')?.checked) {
      showToast('Kus je označen jako v prádle — nejprve odškrtněte „V prádle“ a uložte změny.', 'warning');
      return;
    }
    closeGarmentModal();
    lockGarmentAndBuildOutfit(id);
  });

  $('btn-delete-garment')?.addEventListener('click', () => {
    $('modal-delete-confirm')?.classList.remove('hidden');
  });

  $('btn-cancel-delete-garment')?.addEventListener('click', () => {
    $('modal-delete-confirm')?.classList.add('hidden');
  });

  $('btn-confirm-delete-garment')?.addEventListener('click', handleConfirmDeleteGarment);
}

function setupDropzone(zoneId, inputId, onFilesSelected) {
  const zone = $(zoneId);
  const input = $(inputId);
  if (!zone || !input) return;

  zone.addEventListener('click', (e) => {
    if (e.target === input) return;
    input.click();
  });

  zone.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      input.click();
    }
  });

  input.addEventListener('change', () => {
    if (input.files && input.files.length > 0) {
      onFilesSelected(input.files);
    }
  });

  ['dragenter', 'dragover'].forEach((evt) => {
    zone.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      zone.classList.add('is-dragover');
    });
  });

  ['dragleave', 'drop'].forEach((evt) => {
    zone.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      zone.classList.remove('is-dragover');
    });
  });

  zone.addEventListener('drop', (e) => {
    const dropped = e.dataTransfer?.files;
    if (dropped && dropped.length > 0) {
      onFilesSelected(dropped);
    }
  });
}

/* ==========================================================================
   Bootstrap
   ========================================================================== */

async function init() {
  bindEvents();
  renderWeatherPresets();
  syncQuickCityAndDayControls();

  await Promise.allSettled([
    fetchHealth(),
    fetchWeatherPresets(),
    fetchWardrobe(true),
    fetchLookbook(true),
    fetchOutfitRecommendations(),
  ]);
}

document.addEventListener('DOMContentLoaded', init);
