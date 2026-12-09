/* ShaadiLens frontend */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const state = {
  projects: [],
  meta: { wedding_types: [] },
  currentProjectId: null,
  projectDetail: null,          // {project, ceremonies, ceremony_counts}
  photos: [],                   // photos tab list (after filters + search ranking)
  allPhotos: [],                // filters applied, before search ordering
  selection: new Set(),
  searchScores: null,           // Map id -> score when query active
  activeTab: 'photos',
  activeQuery: '',
  lightboxList: [],
  lightboxIndex: -1,
  albums: [],
  currentAlbumId: null,
  albumPhotos: [],
  draggedPhotoId: null,
  displayLimit: 240,
  cullMode: false,
  persons: [],
  currentPersonId: null,
};

/* undo stack: [{label, photos:[{id, fields}]}] */
const undoStack = [];
function pushUndo(entry) {
  undoStack.push(entry);
  if (undoStack.length > 40) undoStack.shift();
}
async function undoLastAction() {
  const entry = undoStack.pop();
  if (!entry) { toast('Nothing to undo'); return; }
  // restore in chunks of 12 to be gentle to SQLite
  for (let i = 0; i < entry.photos.length; i += 12) {
    await Promise.all(entry.photos.slice(i, i + 12).map(({ id, fields }) =>
      api(`/api/photos/${id}`, { method: 'PATCH', body: JSON.stringify(fields) })));
  }
  await loadProjects();
  await loadPhotos();
  toast(`Undid: ${entry.label}`);
}

const api = async (url, options = {}) => {
  const opts = { headers: {}, ...options };
  if (opts.body && !(opts.body instanceof FormData)) opts.headers['Content-Type'] = 'application/json';
  const res = await fetch(url, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  const ct = res.headers.get('content-type') || '';
  return ct.includes('application/json') ? res.json() : res.text();
};

/* ================= toasts ================= */
function toast(msg, ms = 3400, action = null) {
  const el = document.createElement('div');
  el.className = 'toast';
  const span = document.createElement('span');
  span.textContent = msg;
  el.appendChild(span);
  if (action) {
    const btn = document.createElement('button');
    btn.className = 'toast-action';
    btn.textContent = action.label;
    btn.onclick = () => { el.remove(); action.fn(); };
    el.appendChild(btn);
    ms = Math.max(ms, 5000);
  }
  $('#toasts').appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; setTimeout(() => el.remove(), 300); }, ms);
}

/* ================= boot ================= */
document.addEventListener('DOMContentLoaded', async () => {
  wireStaticEvents();
  try {
    state.meta = await api('/api/meta');
    fillWeddingTypes();
  } catch (e) { console.error(e); }
  await loadProjects();
});

function fillWeddingTypes() {
  const sel = $('#npType');
  sel.innerHTML = state.meta.wedding_types.map(t => `<option value="${esc(t.id)}">${esc(t.label)}</option>`).join('');
}

function wireStaticEvents() {
  $('#newProjectBtn').onclick = () => $('#newProjectModal').classList.remove('hidden');
  $('#emptyNewBtn').onclick = () => $('#newProjectModal').classList.remove('hidden');
  $('#demoBtn').onclick = loadDemo;
  $('#updateBtn').onclick = checkForUpdates;
  $('#npCancel').onclick = () => $('#newProjectModal').classList.add('hidden');
  $('#npCreate').onclick = createProject;
  $('#editProjectBtn').onclick = openEditProject;
  $('#epCancel').onclick = () => $('#editProjectModal').classList.add('hidden');
  $('#epSave').onclick = saveEditProject;

  $('#themeBtn').onclick = cycleTheme;
  syncThemeButton();
  $('#shortcutsBtn').onclick = () => $('#shortcutsModal').classList.remove('hidden');
  $('#scClose').onclick = () => $('#shortcutsModal').classList.add('hidden');

  $('#uploadBtn').onclick = () => $('#fileInput').click();
  $('#emptyUploadBtn').onclick = openFolderModal;
  $('#importFolderBtn').onclick = openFolderModal;
  $('#folderCancel').onclick = () => $('#folderModal').classList.add('hidden');
  $('#folderStart').onclick = startFolderImport;
  $('#folderPath').addEventListener('keydown', e => { if (e.key === 'Enter') startFolderImport(); });
  $('#camerasBtn').onclick = openCamerasModal;
  $('#camerasClose').onclick = () => $('#camerasModal').classList.add('hidden');
  $('#cameraRows').addEventListener('change', onCameraOffsetChange);
  $('#backupBtn').onclick = backupProject;
  $('#backupBtn2').onclick = backupProject;
  $('#restoreBtn').onclick = () => $('#restoreInput').click();
  $('#restoreInput').addEventListener('change', onRestoreChosen);
  // close a <details> menu after a pick, and when clicking anywhere else
  document.addEventListener('click', e => {
    $$('details.menu[open]').forEach(d => { if (!d.contains(e.target) || e.target.closest('.menu-list button')) d.open = false; });
  });
  $('#fileInput').addEventListener('change', onFilesChosen);

  $$('.tab').forEach(t => t.addEventListener('click', () => setActiveTab(t.dataset.tab)));

  $('#searchInput').addEventListener('input', debounce(onSearchInput, 260));
  $('#searchInput').addEventListener('keydown', e => { if (e.key === 'Enter') onSearchInput(); });
  $('#filterCeremony').addEventListener('change', loadPhotos);
  $('#filterScene').addEventListener('change', loadPhotos);
  $('#filterShow').addEventListener('change', loadPhotos);
  $('#sortBy').addEventListener('change', loadPhotos);

  $$('#queryChips .qc').forEach(b => b.addEventListener('click', () => {
    $('#searchInput').value = b.dataset.q;
    onSearchInput();
  }));

  $('#autoSortBtn').onclick = openAutoSort;
  $('#findDupsBtn').onclick = findDuplicates;
  $('#reviewBurstsBtn').onclick = openBurstModal;
  $('#cullSessionBtn').onclick = startCullSession;
  $('#importPicksBtn').onclick = () => $('#picksInput').click();
  $('#lightroomBtn').onclick = () => state.currentProjectId && (window.location = `/api/projects/${state.currentProjectId}/export.xmp.zip`);
  $('#picksInput').addEventListener('change', onPicksChosen);
  $('#burstCancel').onclick = () => $('#burstModal').classList.add('hidden');
  $('#burstRejectAll').onclick = rejectAllNonBest;
  $('#burstList').addEventListener('click', onBurstListClick);
  $('#loadMoreBtn').onclick = () => { state.displayLimit += 240; renderGrid(); };
  $('#bestPickBtn').onclick = () => setActiveTab('best');
  $('#photoGrid').addEventListener('click', onGridClick);

  $('#bulkClear').onclick = () => { state.selection.clear(); refreshGridSelection(); updateBulkBar(); };
  $('#bulkFav').onclick = () => bulkAction('favorite');
  $('#bulkUnreject').onclick = () => bulkAction('unreject');
  $('#bulkReject').onclick = () => bulkAction('reject');
  $('#bulkCeremony').onchange = e => {
    if (e.target.value !== '') bulkAction('ceremony', e.target.value === '-2' ? null : e.target.value);
  };
  $('#bulkAlbum').onchange = e => { if (e.target.value) addSelectionToAlbum(e.target.value); };
  $('#bulkSelectBest').onclick = selectTopQuarter;

  $('#runBestPicks').onclick = runBestPicks;
  $('#perCeremony').addEventListener('change', runBestPicks);
  $('#addBestToAlbum').onclick = addBestPicksToAlbum;

  $('#createAlbumBtn').onclick = createAlbum;
  $('#newAlbumName').addEventListener('keydown', e => { if (e.key === 'Enter') createAlbum(); });
  $('#albumsList').addEventListener('click', onAlbumListClick);
  $('#albumGrid').addEventListener('click', onAlbumGridClick);
  $('#albumNameInput').addEventListener('change', renameAlbum);
  $('#deleteAlbumBtn').onclick = deleteAlbum;
  $('#exportPdfBtn').onclick = exportAlbumPdf;
  $('#exportShareBtn').onclick = () => currentAlbumId() && (window.location = `/api/albums/${currentAlbumId()}/share.html`);
  $('#exportZipBtn').onclick = () => currentAlbumId() && (window.location = `/api/albums/${currentAlbumId()}/export.zip`);

  $('#automatchBtn').onclick = automatchShotlist;
  $('#shotlistWrap').addEventListener('click', onShotlistClick);

  $('#saveAiBtn').onclick = saveSettings;
  $('#saveBrandBtn').onclick = saveSettings;
  $('#testAiBtn').onclick = testConnection;
  $('#clearKeyBtn').onclick = clearKey;
  $('#runCloudBtn').onclick = runCloudAnalysis;
  $('#deleteProjectBtn').onclick = deleteProject;

  // best picks + stats top photos (wired once)
  $('#bestGroups').addEventListener('click', bestGroupClick);
  $('#topPhotos').addEventListener('click', e => {
    const img = e.target.closest('[data-topid]'); if (!img) return;
    setActiveTab('photos'); $('#sortBy').value = 'quality'; loadPhotos();
  });

  // auto-sort modal
  $('#asCancel').addEventListener('click', () => $('#autoSortModal').classList.add('hidden'));
  $('#asApply').addEventListener('click', applyAutoSort);

  // lightbox
  $('#lbClose').onclick = closeLightbox;
  $('#lbPrev').onclick = () => stepLightbox(-1);
  $('#lbNext').onclick = () => stepLightbox(1);
  $('#lbFav').onclick = () => lbToggle('favorite');
  $('#lbReject').onclick = () => lbToggle('rejected');
  $('#lbAlbum').onclick = lbAddToAlbum;
  $('#lbDelete').onclick = lbDeletePhoto;

  // people tab
  $('#scanFacesBtn').onclick = () => startFaceScan(false);
  $('#rescanFacesBtn').onclick = () => { if (confirm('Scan every photo again from scratch? All person names will be cleared, and this cannot be undone.')) startFaceScan(true); };
  $('#peopleGrid').addEventListener('click', onPeopleGridClick);
  $('#peopleGrid').addEventListener('change', onPeopleLabelChange);
  $('#clearPersonFilter').onclick = clearPersonFilter;

  // ceremonies modal
  $('#ceremoniesBtn').onclick = openCeremoniesModal;
  $('#ceremoniesClose').onclick = () => $('#ceremoniesModal').classList.add('hidden');
  $('#ceremonyAddBtn').onclick = addCeremony;
  $('#ceremonyAddInput').addEventListener('keydown', e => { if (e.key === 'Enter') addCeremony(); });
  $('#ceremonyRows').addEventListener('click', onCeremonyRowClick);
  $('#ceremonyRows').addEventListener('change', onCeremonyNameChange);

  // shot list extras
  $('#shotAddBtn').onclick = addShotlistItem;
  $('#shotAddInput').addEventListener('keydown', e => { if (e.key === 'Enter') addShotlistItem(); });

  // library delete
  $('#bulkDelete').onclick = bulkDeletePhotos;
  $('#lbCeremony').addEventListener('change', lbCeremonyChange);
  $('#lbStars').addEventListener('click', onStarClick);
  $('#lbTagInput').addEventListener('keydown', onTagAdd);
  $('#lbTags').addEventListener('click', onTagRemove);
  $('#lightbox').addEventListener('click', e => { if (e.target.id === 'lightbox') closeLightbox(); });

  // drag & drop upload onto the photos grid area
  const dropZone = $('#tab-photos');
  ['dragover', 'dragenter'].forEach(evt => dropZone.addEventListener(evt, e => { e.preventDefault(); dropZone.classList.add('dragging'); }));
  ['dragleave', 'drop'].forEach(evt => dropZone.addEventListener(evt, e => { e.preventDefault(); dropZone.classList.remove('dragging'); }));
  dropZone.addEventListener('drop', e => { if (e.dataTransfer?.files?.length) uploadFiles([...e.dataTransfer.files]); });

  document.addEventListener('keydown', onKeydown);
}

const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const fmtDate = iso => { if (!iso) return ''; try { return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' }); } catch { return iso; } };
const fmtTime = iso => {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    if (isNaN(d)) return iso.replace('T', ' ');
    return d.toLocaleString(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  } catch { return iso; }
};

/* ================= projects ================= */
async function loadProjects() {
  state.projects = await api('/api/projects');
  renderProjectList();
  if (state.currentProjectId && state.projects.find(p => p.id === state.currentProjectId)) {
    await refreshProjectHero();
  }
}

function renderProjectList() {
  const list = $('#projectList');
  if (!state.projects.length) {
    list.innerHTML = `<div class="muted" style="padding:14px 6px;font-size:12px;">No weddings yet.<br>Create your first one →</div>`;
    return;
  }
  list.innerHTML = state.projects.map(p => {
    const pct = p.photo_count ? Math.round((p.reviewed_count / p.photo_count) * 100) : 0;
    return `
      <div class="project-item ${p.id === state.currentProjectId ? 'active' : ''}" data-id="${p.id}">
        <div class="pi-name">${esc(p.name)}</div>
        <div class="pi-couple">${esc(p.couple_names || '—')}</div>
        <div class="pi-meta"><span>${fmtDate(p.wedding_date) || 'Date TBD'}</span><span>${p.photo_count} photos · ${pct}% culled</span></div>
        <div class="pi-bar"><div style="width:${pct}%"></div></div>
      </div>`;
  }).join('');
  $$('.project-item', list).forEach(el => el.addEventListener('click', () => selectProject(+el.dataset.id)));
}

async function createProject() {
  const name = $('#npName').value.trim();
  if (!name) { toast('Give the wedding a name first'); return; }
  try {
    const { id } = await api('/api/projects', {
      method: 'POST',
      body: JSON.stringify({
        name,
        couple_names: $('#npCouple').value.trim(),
        wedding_date: $('#npDate').value || null,
        venue: $('#npVenue').value.trim(),
        wedding_type: $('#npType').value,
        photographer: $('#npPhotographer').value.trim(),
      }),
    });
    $('#newProjectModal').classList.add('hidden');
    ['npName', 'npCouple', 'npDate', 'npVenue', 'npPhotographer'].forEach(id2 => { $('#' + id2).value = ''; });
    await loadProjects();
    await selectProject(id);
    toast('Wedding created. Add its photos next.');
  } catch (e) { toast('Could not create: ' + e.message); }
}

async function selectProject(id) {
  state.currentProjectId = id;
  state.selection.clear();
  state.activeQuery = '';
  state.currentPersonId = null;
  $('#searchInput').value = '';
  $('#searchNote').textContent = '';
  $('#personFilterChip').classList.add('hidden');
  $('#emptyState').classList.add('hidden');
  $('#projectView').classList.remove('hidden');
  await refreshProjectHero();
  fillCeremonyFilters();
  setActiveTab('photos');
  await loadPhotos();
  renderProjectList();
  resumeJobs(id);
}

async function refreshProjectHero() {
  if (!state.currentProjectId) return;
  state.projectDetail = await api(`/api/projects/${state.currentProjectId}`);
  const { project, ceremonies } = state.projectDetail;
  $('#phCouple').textContent = project.couple_names || project.name;
  $('#phNameChip').textContent = project.name;
  $('#phDate').textContent = fmtDate(project.wedding_date) || 'Date to be decided';
  $('#phVenue').textContent = project.venue || 'Venue TBD';
  const typeLabel = (state.meta.wedding_types.find(t => t.id === project.wedding_type) || {}).label || project.wedding_type;
  $('#phType').textContent = typeLabel;
  const proj = state.projects.find(p => p.id === project.id) || {};
  const total = proj.photo_count ?? 0;
  const reviewed = proj.reviewed_count ?? 0;
  $('#statPhotos').textContent = total;
  $('#statReviewed').textContent = total ? Math.round((reviewed / total) * 100) + '%' : '0%';
  try {
    const s = await api(`/api/projects/${project.id}/stats`);
    $('#statFavs').textContent = s.favorites;
  } catch (_) { $('#statFavs').textContent = '—'; }
  $('#cullBar').style.width = (total ? (reviewed / total) * 100 : 0) + '%';
}

function fillCeremonyFilters() {
  const { ceremonies } = state.projectDetail;
  const opts = ['<option value="">All ceremonies</option>']
    .concat(ceremonies.map(c => `<option value="${c.id}">${esc(c.name)}</option>`))
    .concat(['<option value="-1">Unassigned</option>']);
  $('#filterCeremony').innerHTML = opts.join('');
  const mkOpts = sel => {
    sel.innerHTML = ['<option value="">Assign ceremony…</option>']
      .concat(ceremonies.map(c => `<option value="${c.id}">${esc(c.name)}</option>`))
      .concat(['<option value="-2">No ceremony</option>']).join('');
  };
  mkOpts($('#bulkCeremony'));
  $('#lbCeremony').innerHTML = ['<option value="">Unassigned</option>']
    .concat(ceremonies.map(c => `<option value="${c.id}">${esc(c.name)}</option>`)).join('');
}

function openEditProject() {
  const p = state.projectDetail?.project; if (!p) return;
  $('#epName').value = p.name || '';
  $('#epCouple').value = p.couple_names || '';
  $('#epDate').value = p.wedding_date || '';
  $('#epVenue').value = p.venue || '';
  $('#epPhotographer').value = p.photographer || '';
  $('#editProjectModal').classList.remove('hidden');
}

async function saveEditProject() {
  const body = {
    name: $('#epName').value.trim(),
    couple_names: $('#epCouple').value.trim(),
    wedding_date: $('#epDate').value || null,
    venue: $('#epVenue').value.trim(),
    photographer: $('#epPhotographer').value.trim(),
  };
  await api(`/api/projects/${state.currentProjectId}`, { method: 'PATCH', body: JSON.stringify(body) });
  $('#editProjectModal').classList.add('hidden');
  await loadProjects();
  await refreshProjectHero();
  toast('Saved');
}

/* ================= photos grid ================= */
async function loadPhotos() {
  if (!state.currentProjectId) return;
  const params = new URLSearchParams();
  const cer = $('#filterCeremony').value; if (cer !== '') params.set('ceremony_id', cer);
  const scene = $('#filterScene').value; if (scene) params.set('scene', scene);
  const show = $('#filterShow').value; if (show !== 'all') params.set('show', show);
  if (state.currentPersonId != null) params.set('person_id', String(state.currentPersonId));
  params.set('sort', $('#sortBy').value);
  state.displayLimit = 240;
  const photos = await api(`/api/projects/${state.currentProjectId}/photos?${params}`);
  state.allPhotos = photos;
  await applySearchRanking();
  renderGrid();
}

async function applySearchRanking() {
  const q = state.activeQuery.trim();
  if (q.length < 2) {
    state.searchScores = null;
    state.photos = [...state.allPhotos];
    $('#searchNote').textContent = '';
    return;
  }
  const { results } = await api(`/api/projects/${state.currentProjectId}/search`, {
    method: 'POST', body: JSON.stringify({ query: q }),
  });
  const scores = new Map(results.map(r => [r.id, r.score]));
  state.searchScores = scores;
  state.photos = state.allPhotos
    .filter(p => scores.has(p.id))
    .sort((a, b) => scores.get(b.id) - scores.get(a.id));
  $('#searchNote').textContent = `Ranked by relevance · ${state.photos.length} matches`;
}

function onSearchInput() {
  state.activeQuery = $('#searchInput').value;
  loadPhotos();
}

const qualityClass = q => q >= 66 ? 'q-hi' : q >= 38 ? 'q-mid' : 'q-low';
const sceneBadge = s => s === 'outdoor' ? 'outdoor' : s === 'indoor' ? 'indoor' : 'unsure';

function renderCard(p, i) {
  const idx = Number.isInteger(i) ? i : state.photos.findIndex(x => x.id === p.id);
  const frame = idx >= 0 ? String(idx + 1).padStart(4, '0') : '';
  return `
    <div class="photo-card ${state.selection.has(p.id) ? 'selected' : ''} ${p.rejected ? 'rejected' : ''} ${p.favorite ? 'faved' : ''}" data-id="${p.id}" tabindex="0" role="checkbox" aria-checked="${state.selection.has(p.id)}" aria-label="${esc(p.filename)}">
      <img loading="lazy" src="/api/photos/${p.id}/thumb" alt="${esc(p.filename)}">
      <div class="card-top">
        <div class="card-badges">
          <span class="badge badge-q ${qualityClass(p.quality)}">${Math.round(p.quality)}</span>
          <span class="badge badge-scene">${sceneBadge(p.scene)}</span>
          ${p.faces ? `<span class="badge">${p.faces} ${p.faces === 1 ? 'face' : 'faces'}</span>` : ''}
          ${p.smiling_faces ? `<span class="badge">smile</span>` : ''}
          ${p.closed_eyes ? `<span class="badge badge-eyes">eyes closed</span>` : ''}
          ${p.burst_best ? `<span class="badge badge-burst">burst pick</span>` : ''}
        </div>
        <button class="select-dot" data-select="1" aria-label="Select">
          <svg viewBox="0 0 24 24" width="14" height="14"><path d="M9.5 16.2 5.8 12.5l-1.8 1.8 5.5 5.5 12-12-1.8-1.8z" fill="currentColor" stroke="#14100e" stroke-width="1.2"/></svg>
        </button>
      </div>
      <svg class="fav-flag" viewBox="0 0 24 24"><path d="M12 21s-7.5-4.9-10-9.3C.6 8.4 3.4 5 7.2 5c2 0 3.6 1 4.8 2.6C13.2 6 14.8 5 16.8 5c3.8 0 6.6 3.4 5.2 6.7-2.5 4.4-10 9.3-10 9.3z" fill="#d4af37" stroke="#2d1c05" stroke-width="1"/></svg>
      <div class="card-bottom">
        <span class="card-name">${frame ? `<span class="frame-no">${frame}</span>` : ''}${esc(p.filename)}</span>
        <div class="card-actions">
          <button class="icon-btn ${p.favorite ? 'on' : ''}" data-fav="1" title="Favourite (F)"><svg viewBox="0 0 24 24"><path d="M12 21s-7.5-4.9-10-9.3C.6 8.4 3.4 5 7.2 5c2 0 3.6 1 4.8 2.6C13.2 6 14.8 5 16.8 5c3.8 0 6.6 3.4 5.2 6.7-2.5 4.4-10 9.3-10 9.3z" fill="currentColor"/></svg></button>
          <button class="icon-btn ${p.rejected ? 'reject-on' : ''}" data-reject="1" title="Reject (X)"><svg viewBox="0 0 24 24"><path d="M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.6z" fill="currentColor"/></svg></button>
        </div>
      </div>
    </div>`;
}

function renderGrid() {
  const grid = $('#photoGrid');
  const visible = state.photos.slice(0, state.displayLimit);
  const hidden = state.photos.length - visible.length;
  $('#gridInfo').textContent = state.photos.length > state.displayLimit
    ? `Showing ${visible.length} of ${state.photos.length} photos`
    : `${state.photos.length} photo${state.photos.length === 1 ? '' : 's'}`;
  $('#gridEmpty').classList.toggle('hidden', state.photos.length !== 0);
  $('#loadMoreBtn').classList.toggle('hidden', hidden <= 0);
  $('#loadMoreBtn').textContent = `Show ${Math.min(hidden, 240)} more (${hidden} remaining)`;
  grid.innerHTML = visible.map(renderCard).join('');
}

function refreshCardInPlace(photo) {
  const card = document.querySelector(`#photoGrid .photo-card[data-id="${photo.id}"]`);
  if (!card) return;
  const tmp = document.createElement('div');
  tmp.innerHTML = renderCard(photo);
  card.replaceWith(tmp.firstElementChild);
}

function updatePhotoEverywhere(photo) {
  for (const arr of [state.photos, state.allPhotos]) {
    const i = arr.findIndex(x => x.id === photo.id);
    if (i >= 0) arr[i] = { ...arr[i], ...photo };
  }
  const merged = state.photos.find(x => x.id === photo.id)
    || state.allPhotos.find(x => x.id === photo.id)
    || photo;
  refreshCardInPlace(merged);
}

let lightRefreshPending = false;
function refreshCountsLight() {
  // hero + sidebar only — never the grid; coalesced so rapid culling doesn't spam the DB
  if (lightRefreshPending) return;
  lightRefreshPending = true;
  setTimeout(async () => {
    lightRefreshPending = false;
    try { await loadProjects(); } catch (e) { /* keep culling regardless */ }
    try { await refreshProjectHero(); } catch (e) { /* keep culling regardless */ }
    renderProjectList();
  }, 300);
}

function refreshGridSelection() {
  $$('#photoGrid .photo-card').forEach(card => {
    const id = +card.dataset.id;
    card.classList.toggle('selected', state.selection.has(id));
    card.setAttribute('aria-checked', String(state.selection.has(id)));
  });
}

function onGridClick(e) {
  const card = e.target.closest('.photo-card'); if (!card) return;
  const id = +card.dataset.id;
  if (e.target.closest('[data-select]')) { toggleSelect(id, e.shiftKey); return; }
  if (e.target.closest('[data-fav]')) { patchPhoto(id, { favorite: !findPhoto(id).favorite }); return; }
  if (e.target.closest('[data-reject]')) { patchPhoto(id, { rejected: !findPhoto(id).rejected }); return; }
  const idx = state.photos.findIndex(p => p.id === id);
  openLightbox(state.photos, idx);
}

const findPhoto = id => state.photos.find(p => p.id === id) || state.allPhotos.find(p => p.id === id) || {};

function toggleSelect(id, shiftKey) {
  if (shiftKey && state.lastSelectedId != null) {
    const ids = state.photos.map(p => p.id);
    const a = ids.indexOf(state.lastSelectedId), b = ids.indexOf(id);
    if (a !== -1 && b !== -1) {
      const [from, to] = a < b ? [a, b] : [b, a];
      for (let i = from; i <= to; i++) state.selection.add(ids[i]);
    }
  } else {
    state.selection.has(id) ? state.selection.delete(id) : state.selection.add(id);
  }
  state.lastSelectedId = id;
  refreshGridSelection();
  updateBulkBar();
}

function updateBulkBar() {
  const bar = $('#bulkBar');
  bar.classList.toggle('hidden', state.selection.size === 0);
  $('#bulkCount').textContent = state.selection.size;
  fillAlbumSelect($('#bulkAlbum'));
}

function selectTopQuarter() {
  const candidates = state.photos.filter(p => !p.rejected);
  const n = Math.max(1, Math.ceil(candidates.length / 4));
  [...candidates].sort((a, b) => b.quality - a.quality).slice(0, n).forEach(p => state.selection.add(p.id));
  refreshGridSelection(); updateBulkBar();
  toast(`Selected top ${n} by quality`);
}

async function bulkAction(action, value = null) {
  const ids = [...state.selection]; if (!ids.length) return;
  const TRACKED = { favorite: ['favorite'], unfavorite: ['favorite'], reject: ['rejected'], unreject: ['rejected'], rate: ['rating'], ceremony: ['ceremony_id'] };
  const tracked = TRACKED[action] || [];
  const unique = new Map();
  for (const p of [...state.allPhotos, ...state.photos]) {
    if (state.selection.has(p.id) && !unique.has(p.id)) unique.set(p.id, p);
  }
  const undoPhotos = [...unique.values()].map(p => {
    const f = {};
    for (const k of tracked) f[k] = (k in p) ? p[k] : PATCH_DEFAULTS[k];
    return { id: p.id, fields: f };
  });
  await api('/api/photos/bulk', { method: 'POST', body: JSON.stringify({ ids, action, value }) });
  if (tracked.length && undoPhotos.length) {
    pushUndo({ label: `${action} on ${ids.length} photo${ids.length === 1 ? '' : 's'}`, photos: undoPhotos });
  }
  await loadProjects(); await loadPhotos();
  state.selection.clear(); updateBulkBar();
  toast(`Updated ${ids.length} photo${ids.length === 1 ? '' : 's'}`, 3400,
    (tracked.length && undoPhotos.length) ? { label: 'Undo', fn: undoLastAction } : null);
}

const PATCH_DEFAULTS = { rating: 0, favorite: false, rejected: false, ceremony_id: null, caption: '', tags: [] };

function describePatch(fields, filename) {
  const keys = Object.keys(fields);
  if ('rejected' in fields) return `${fields.rejected ? 'rejected' : 'restored'} ${filename || 'photo'}`;
  if ('favorite' in fields) return `${fields.favorite ? 'favourited' : 'un-favourited'} ${filename || 'photo'}`;
  if ('rating' in fields) return `rated ${fields.rating}★ ${filename || ''}`.trim();
  if ('ceremony_id' in fields) return `moved ${filename || 'photo'} to another ceremony`;
  return `edited ${filename || 'photo'}`;
}

async function patchPhoto(id, fields, opts = {}) {
  const p = findPhoto(id);
  const before = {};
  for (const k of Object.keys(fields)) {
    if (k in PATCH_DEFAULTS) before[k] = (p && k in p) ? p[k] : PATCH_DEFAULTS[k];
  }
  const saved = await api(`/api/photos/${id}`, { method: 'PATCH', body: JSON.stringify(fields) });
  if (opts.undo !== false && Object.keys(before).length) {
    const label = describePatch(fields, p && p.filename);
    pushUndo({ label, photos: [{ id, fields: before }] });
  }
  // update just this card; hero/sidebar refresh is coalesced; grid is never rebuilt mid-cull
  updatePhotoEverywhere(saved);
  refreshCountsLight();
  if (!$('#lightbox').classList.contains('hidden')) syncLightboxPanel();
  return saved;
}

/* ================= lightbox ================= */
function openLightbox(list, index) {
  state.lightboxList = list;
  state.lightboxIndex = index;
  $('#lightbox').classList.remove('hidden');
  $('#cullBanner').classList.toggle('hidden', !state.cullMode);
  syncLightboxImage();
  syncLightboxPanel();
}

function closeLightbox() {
  $('#lightbox').classList.add('hidden');
  if (state.cullMode) { state.cullMode = false; $('#cullBanner').classList.add('hidden'); }
  refreshCountsLight();
}

function currentPhoto() { return state.lightboxList[state.lightboxIndex] || null; }

function stepLightbox(dir) {
  if (!state.lightboxList.length) return;
  state.lightboxIndex = (state.lightboxIndex + dir + state.lightboxList.length) % state.lightboxList.length;
  syncLightboxImage(); syncLightboxPanel();
}

function syncLightboxImage() {
  const p = currentPhoto(); if (!p) return;
  const img = $('#lbImage');
  img.onload = () => drawHistogram(img);
  img.src = `/api/photos/${p.id}/file`;
  img.alt = p.filename;
}

/* RGB histogram rendered on a 308x92 canvas (offscreen 160px-wide source draw) */
function drawHistogram(sourceImg) {
  const cv = $('#lbHistogram'); if (!cv || !sourceImg.naturalWidth) return;
  const ctx = cv.getContext('2d');
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);
  const ow = 160, oh = Math.max(1, Math.round((160 * sourceImg.naturalHeight) / sourceImg.naturalWidth));
  const off = document.createElement('canvas');
  off.width = ow; off.height = oh;
  const octx = off.getContext('2d');
  octx.drawImage(sourceImg, 0, 0, ow, oh);
  let data;
  try { data = octx.getImageData(0, 0, ow, oh).data; } catch { return; }
  const BINS = 32;
  const ch = [new Float32Array(BINS), new Float32Array(BINS), new Float32Array(BINS)];
  for (let i = 0; i < data.length; i += 4) {
    ch[0][Math.min(BINS - 1, data[i] >> 3)]++;
    ch[1][Math.min(BINS - 1, data[i + 1] >> 3)]++;
    ch[2][Math.min(BINS - 1, data[i + 2] >> 3)]++;
  }
  const max = Math.max(1, ...ch.flatMap(a => Array.from(a)));
  const colors = ['rgba(248,113,113,.62)', 'rgba(74,222,128,.55)', 'rgba(96,165,250,.62)'];
  const stroke = ['#f87171', '#4ade80', '#60a5fa'];
  ch.forEach((bins, idx) => {
    ctx.beginPath();
    ctx.moveTo(0, H);
    for (let b = 0; b < BINS; b++) {
      const v = Math.log1p(bins[b]) / Math.log1p(max);
      const x = ((b + 0.5) / BINS) * W;
      const y = H - v * (H - 10);
      ctx.lineTo(x, y);
    }
    ctx.lineTo(W, H);
    ctx.closePath();
    ctx.fillStyle = colors[idx];
    ctx.fill();
    ctx.strokeStyle = stroke[idx];
    ctx.globalAlpha = 0.85;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.globalAlpha = 1;
  });
}

function syncLightboxPanel() {
  const p = currentPhoto(); if (!p) return;
  $('#lbFilename').textContent = p.filename;
  $('#lbCaption').textContent = p.caption || 'No caption. Cloud AI in Settings can write one.';
  $('#lbQFill').style.width = `${Math.round(p.quality)}%`;
  $('#lbQNum').textContent = Math.round(p.quality);
  $('#lbCeremony').value = p.ceremony_id ?? '';
  $('#lbFav').classList.toggle('on-fav', !!p.favorite);
  $('#lbReject').classList.toggle('on-reject', !!p.rejected);
  $('#lbExif').innerHTML = [
    p.camera_info ? p.camera_info : null,
    p.taken_at ? `Shot: ${fmtTime(p.taken_at)}` : null,
    p.width ? `${p.width} × ${p.height}px` : null,
    `Sharpness ${Math.round(p.sharpness)} · Contrast ${Math.round(p.contrast ?? 0)} · Brightness ${Math.round(p.brightness ?? 128)}`,
    `${p.faces || 0} face${p.faces === 1 ? '' : 's'} · ${p.smiling_faces || 0} smiling · ${p.exposure} exposure`,
  ].filter(Boolean).map(l => `<div>${esc(l)}</div>`).join('');
  $('#lbBadges').innerHTML = [
    `<span class="badge ${p.scene === 'outdoor' ? 'badge-scene' : ''}">${esc(p.scene)}${p.scene_confidence ? ` · ${Math.round(p.scene_confidence * 100)}%` : ''}</span>`,
    p.closed_eyes ? `<span class="badge badge-eyes">eyes closed, check faces</span>` : '',
    p.burst_group ? `<span class="badge badge-burst">burst ${p.burst_group}${p.burst_best ? ', best frame' : ''}</span>` : '',
    ...(p.palette || []).slice(0, 5).map(c => `<span class="badge" style="background:${esc(c)};border:none;color:transparent">●</span>`),
  ].join('');
  $('#lbTags').innerHTML = (p.tags || []).map(t =>
    `<span class="tag-chip">${esc(t)}<button data-tag="${esc(t)}" aria-label="Remove tag ${esc(t)}">×</button></span>`).join('');
  $$('#lbStars .star').forEach((s, i) => s.classList.toggle('on', i < (p.rating || 0)));
}

function buildStars() {
  $('#lbStars').innerHTML = [1, 2, 3, 4, 5].map(i =>
    `<button class="star" data-star="${i}" aria-label="Rate ${i} stars">★</button>`).join('');
}
buildStars();

async function onStarClick(e) {
  const btn = e.target.closest('[data-star]'); if (!btn) return;
  const p = currentPhoto(); if (!p) return;
  const value = +btn.dataset.star;
  const next = p.rating === value ? 0 : value;
  await patchPhoto(p.id, { rating: next });
  p.rating = next;
  if (state.cullMode) stepLightbox(1); else syncLightboxPanel();
}

async function lbToggle(field) {
  const p = currentPhoto(); if (!p) return;
  await patchPhoto(p.id, { [field]: !p[field] });
  p[field] = !p[field];
  if (state.cullMode) stepLightbox(1); else syncLightboxPanel();
}

async function lbCeremonyChange(e) {
  const p = currentPhoto(); if (!p) return;
  const value = e.target.value === '' ? null : +e.target.value;
  await patchPhoto(p.id, { ceremony_id: value });
  p.ceremony_id = value;
}

async function lbAddToAlbum() {
  const p = currentPhoto(); if (!p) return;
  await ensureAlbumsLoaded();
  const target = state.albums[0];
  if (!target) { toast('Create an album first (Albums tab)'); return; }
  await addPhotosToAlbum(target.id, [p.id], target.name);
}

async function onTagAdd(e) {
  if (e.key !== 'Enter') return;
  const input = e.target; const tag = input.value.trim().toLowerCase();
  const p = currentPhoto(); if (!p || !tag) return;
  const tags = [...new Set([...(p.tags || []), tag])];
  await patchPhoto(p.id, { tags });
  p.tags = tags; input.value = '';
  syncLightboxPanel();
}

async function onTagRemove(e) {
  const btn = e.target.closest('[data-tag]'); if (!btn) return;
  const p = currentPhoto(); if (!p) return;
  const tags = (p.tags || []).filter(t => t !== btn.dataset.tag);
  await patchPhoto(p.id, { tags });
  p.tags = tags;
  syncLightboxPanel();
}

/* ================= upload ================= */
function onFilesChosen(e) {
  const files = [...e.target.files];
  e.target.value = '';
  if (files.length) uploadFiles(files);
}

function uploadBatchXhr(projectId, batch, onProgress) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    batch.forEach(f => fd.append('files', f));
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `/api/projects/${projectId}/upload`);
    xhr.upload.onprogress = e => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      try { resolve(JSON.parse(xhr.responseText)); }
      catch { reject(new Error('Upload response could not be read')); }
    };
    xhr.onerror = () => reject(new Error('network error'));
    xhr.send(fd);
  });
}

const UPLOAD_BATCH_SIZE = 20;

async function uploadFiles(files) {
  if (!state.currentProjectId) { toast('Select a wedding first'); return; }
  const total = files.length;
  const uploadBtn = $('#uploadBtn');
  uploadBtn.disabled = true;
  toast(`Uploading ${total} photo${total === 1 ? '' : 's'}. Each batch is scored as it lands.`, 8000);
  let done = 0, failed = 0, skipped = 0, batches = 0;
  try {
    for (let i = 0; i < total; i += UPLOAD_BATCH_SIZE) {
      const batch = files.slice(i, i + UPLOAD_BATCH_SIZE);
      const batchBase = i;
      const res = await uploadBatchXhr(state.currentProjectId, batch, frac => {
        const overall = Math.round(((batchBase + frac * batch.length) / total) * 100);
        $('#cullBar').style.width = overall + '%';
        $('#gridInfo').textContent = `Uploading ${Math.min(total, i + batch.length)} of ${total}`;
      });
      done += res.uploaded || 0;
      for (const r of (res.results || [])) {
        if (r.ok) continue;
        if (r.skipped) skipped++; else failed++;
      }
      batches++;
      $('#cullBar').style.width = Math.round((Math.min(i + batch.length, total) / total) * 100) + '%';
    }
    toast(`✓ Analysed ${done} photo${done === 1 ? '' : 's'}${failed ? ` · ${failed} failed` : ''}${skipped ? ` · ${skipped} identical skipped` : ''}${batches > 1 ? ` in ${batches} batches` : ''}`);
    await loadProjects(); await refreshProjectHero(); await loadPhotos();
  } catch (e) {
    toast('Upload failed: ' + e.message, 5000);
  } finally {
    uploadBtn.disabled = false;
  }
}

/* ================= duplicates ================= */
async function findDuplicates() {
  if (!state.currentProjectId) return;
  try {
    const { pairs, count } = await api(`/api/projects/${state.currentProjectId}/duplicates`);
    if (!count) { toast('No near-duplicates found'); return; }
    if (confirm(`Found ${count} near-duplicate pair${count === 1 ? '' : 's'}. Reject the weaker frame in each pair?`)) {
      const dropIds = pairs.map(p => p.drop_id);
      await api(`/api/projects/${state.currentProjectId}/reject-duplicates`, { method: 'POST', body: JSON.stringify({ ids: dropIds }) });
      toast(`Rejected ${dropIds.length} duplicate frame${dropIds.length === 1 ? '' : 's'} (favourites/ratings untouched)`);
      await loadPhotos(); await refreshProjectHero();
    }
  } catch (e) { toast('Duplicate scan failed: ' + e.message); }
}

/* ================= auto-sort by time ================= */
async function openAutoSort() {
  if (!state.currentProjectId) return;
  try {
    const { clusters } = await api(`/api/projects/${state.currentProjectId}/auto-sort`, { method: 'POST' });
    if (!clusters.length) { toast('No timestamped photos yet. EXIF time is needed to auto-sort.'); return; }
    const ceremonies = state.projectDetail.ceremonies;
    $('#clusterList').innerHTML = clusters.map(c => `
      <div class="cluster-row" data-ids="${esc(c.photo_ids.join(','))}">
        <img src="/api/photos/${c.sample_id}/thumb" alt="cluster sample">
        <div class="cluster-info">
          <b>${fmtTime(c.start)} → ${fmtTime(c.end)}</b>
          <div>${c.count} photos · avg quality ${c.avg_quality}</div>
        </div>
        <select class="select cluster-assign">
          <option value="">Skip</option>
          ${ceremonies.map(cer => `<option value="${cer.id}">${esc(cer.name)}</option>`).join('')}
        </select>
      </div>`).join('');
    $('#autoSortModal').classList.remove('hidden');
  } catch (e) { toast('Auto-sort failed: ' + e.message); }
}

async function applyAutoSort() {
  const rows = $$('#clusterList .cluster-row');
  const jobs = [];
  for (const row of rows) {
    const val = $('.cluster-assign', row).value;
    if (!val) continue;
    const ids = row.dataset.ids.split(',').filter(Boolean).map(Number);
    jobs.push({ ids, ceremony_id: +val });
  }
  for (const job of jobs) {
    await api('/api/photos/bulk', { method: 'POST', body: JSON.stringify({ ids: job.ids, action: 'ceremony', value: job.ceremony_id }) });
  }
  $('#autoSortModal').classList.add('hidden');
  await loadPhotos(); await refreshProjectHero();
  toast(`Assigned ${jobs.length} cluster${jobs.length === 1 ? '' : 's'} to ceremonies`);
}

/* ================= cull session & burst review & client picks ================= */
async function startCullSession() {
  if (!state.currentProjectId) return;
  $('#filterShow').value = 'unreviewed';
  $('#sortBy').value = 'sharpness_asc';
  $('#filterCeremony').value = '';
  $('#filterScene').value = '';
  state.activeQuery = '';
  $('#searchInput').value = '';
  $('#searchNote').textContent = '';
  await loadPhotos();
  if (!state.photos.length) {
    toast('Every photo has been reviewed');
    return;
  }
  state.cullMode = true;
  openLightbox(state.photos, 0);
  toast(`Cull session: ${state.photos.length} to review, blurriest first`);
}

let burstGroupsCache = [];

function openBurstModal() {
  if (!state.currentProjectId) return;
  const unique = new Map();
  for (const p of [...state.allPhotos, ...state.photos]) if (p.burst_group != null) unique.set(p.id, p);
  const groups = {};
  for (const p of unique.values()) (groups[p.burst_group] ||= []).push(p);
  burstGroupsCache = Object.values(groups).map(g =>
    [...g].sort((a, b) => (b.burst_best - a.burst_best) || (b.quality - a.quality)));
  if (!burstGroupsCache.length) {
    toast('No bursts. A burst is frames from one camera within 2.5 seconds.');
    return;
  }
  renderBurstGroups();
  $('#burstModal').classList.remove('hidden');
}

function renderBurstGroups() {
  $('#burstList').innerHTML = burstGroupsCache.map((g, gi) => {
    const best = g.find(p => p.burst_best) || g[0];
    const rejectable = g.filter(p => p.id !== best.id && !p.rejected).map(p => p.id);
    return `
    <div class="burst-group" data-group="${gi}">
      <div class="burst-head">
        <b>Burst ${esc(g[0].burst_group)}</b>
        <span>${g.length} frames · sharpest ${Math.round(best.quality)} quality</span>
        <button class="btn-mini" data-reject-group="${gi}" ${rejectable.length ? '' : 'disabled'}>Reject ${rejectable.length} other${rejectable.length === 1 ? '' : 's'}</button>
      </div>
      <div class="burst-strip">${g.map(p => `
        <div class="burst-frame ${p.id === best.id ? 'keep' : ''} ${p.rejected ? 'rejected' : ''}" data-id="${p.id}" data-group="${gi}" title="Quality ${Math.round(p.quality)}${p.rejected ? ' · rejected' : ''}">
          <img loading="lazy" src="/api/photos/${p.id}/thumb" alt="Burst frame ${p.id}">
          <span class="burst-q">${Math.round(p.quality)}</span>
        </div>`).join('')}</div>
    </div>`;
  }).join('');
}

async function rejectBurstFrames(ids) {
  if (!ids.length) return;
  const unique = new Map();
  for (const p of [...state.allPhotos, ...state.photos]) unique.set(p.id, p);
  const before = ids.map(id => ({ id, fields: { rejected: unique.get(id)?.rejected ?? false } }));
  await api('/api/photos/bulk', { method: 'POST', body: JSON.stringify({ ids, action: 'reject' }) });
  pushUndo({ label: `rejected ${ids.length} burst frame${ids.length === 1 ? '' : 's'}`, photos: before });
  await loadProjects(); await loadPhotos();
  toast(`Rejected ${ids.length} burst frame${ids.length === 1 ? '' : 's'}`, 3500, { label: 'Undo', fn: undoLastAction });
}

async function onBurstListClick(e) {
  const rejectBtn = e.target.closest('[data-reject-group]');
  if (rejectBtn && !rejectBtn.disabled) {
    const g = burstGroupsCache[+rejectBtn.dataset.rejectGroup];
    const best = g.find(p => p.burst_best) || g[0];
    await rejectBurstFrames(g.filter(p => p.id !== best.id && !p.rejected).map(p => p.id));
    $('#burstModal').classList.add('hidden');
    return;
  }
  const frame = e.target.closest('.burst-frame');
  if (frame) {
    const g = burstGroupsCache[+frame.dataset.group];
    openLightbox(g, g.findIndex(p => p.id === +frame.dataset.id));
  }
}

async function rejectAllNonBest() {
  const ids = burstGroupsCache.flatMap(g => {
    const best = g.find(p => p.burst_best) || g[0];
    return g.filter(p => p.id !== best.id && !p.rejected).map(p => p.id);
  });
  if (!ids.length) { toast('Every burst is already culled'); return; }
  await rejectBurstFrames(ids);
  $('#burstModal').classList.add('hidden');
}

async function onPicksChosen(e) {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  const text = await f.text();
  try {
    const res = await api(`/api/projects/${state.currentProjectId}/import-selections`, {
      method: 'POST', body: JSON.stringify({ text }),
    });
    toast(`Favourited ${res.matched} client-picked photo${res.matched === 1 ? '' : 's'}${res.missing_count ? ` · ${res.missing_count} filename${res.missing_count === 1 ? '' : 's'} not found` : ''}`);
    await loadProjects(); await loadPhotos();
  } catch (err) { toast('Could not import picks: ' + err.message); }
}

/* ================= people (face AI) ================= */
async function loadPeople() {
  if (!state.currentProjectId) return;
  try {
    state.persons = await api(`/api/projects/${state.currentProjectId}/persons`);
    renderPeople();
  } catch (e) { toast('Could not load people: ' + e.message); }
}

function renderPeople() {
  const grid = $('#peopleGrid');
  $('#peopleEmpty').classList.toggle('hidden', state.persons.length > 0);
  grid.innerHTML = state.persons.map(p => `
    <div class="person-card" data-id="${p.id}">
      <img class="person-face" src="/api/faces/${p.rep_instance_id}/thumb" alt="Unnamed person" loading="lazy" data-view="1">
      <input class="person-label" data-label-for="${p.id}" value="${esc(p.label || '')}" placeholder="Name this person…" maxlength="80" aria-label="Name person">
      <div class="person-count">${p.photo_count} photo${p.photo_count === 1 ? '' : 's'}</div>
      <div class="person-actions">
        <button class="btn-mini btn-mini-dim person-view" data-view="1">View photos</button>
        <button class="btn-mini btn-mini-danger" data-forget="${p.id}">Forget</button>
      </div>
      <select class="person-merge-select" data-merge-for="${p.id}" aria-label="Merge this person into another">
        <option value="">Merge into…</option>
        ${state.persons.filter(q => q.id !== p.id).map(q => `<option value="${q.id}">${esc(q.label || 'Person #' + q.id)}</option>`).join('')}
      </select>
    </div>`).join('');
}

async function startFaceScan(force) {
  try {
    const job = await api(`/api/projects/${state.currentProjectId}/jobs/faces`, { method: 'POST', body: JSON.stringify({ force }) });
    trackJob(job);
  } catch (e) { toast('Face scan did not start: ' + e.message); }
}

function onPeopleGridClick(e) {
  const card = e.target.closest('.person-card'); if (!card) return;
  const id = +card.dataset.id;
  const forget = e.target.closest('[data-forget]');
  if (forget) {
    if (!confirm('Forget this face cluster? Photos stay; this group stops matching.')) return;
    api(`/api/persons/${id}`, { method: 'DELETE' }).then(() => loadPeople());
    return;
  }
  if (e.target.closest('[data-view]')) {
    const p = state.persons.find(x => x.id === id);
    setPersonFilter(p || { id, label: '', rep_instance_id: null });
  }
}

function onPeopleLabelChange(e) {
  const mergeSel = e.target.closest('.person-merge-select');
  if (mergeSel) {
    const sourceId = +mergeSel.dataset.mergeFor;
    const targetId = +mergeSel.value;
    if (!targetId) return;
    const src = state.persons.find(p => p.id === sourceId);
    const tgt = state.persons.find(p => p.id === targetId);
    const sName = (src && src.label) || `Person #${sourceId}`;
    const tName = (tgt && tgt.label) || `Person #${targetId}`;
    if (!confirm(`Merge “${sName}” into “${tName}”? Its faces move into ${tName}, and this holds after a new scan.`)) {
      mergeSel.value = '';
      return;
    }
    api(`/api/persons/${targetId}/merge`, { method: 'POST', body: JSON.stringify({ source_id: sourceId }) })
      .then(() => { toast(`Merged into “${tName}”`); loadPeople(); })
      .catch(err => toast('Merge failed: ' + err.message));
    return;
  }
  const input = e.target.closest('.person-label'); if (!input) return;
  const id = +input.dataset.labelFor;
  const label = input.value.trim();
  api(`/api/persons/${id}`, { method: 'PATCH', body: JSON.stringify({ label }) })
    .then(() => { const p = state.persons.find(x => x.id === id); if (p) p.label = label; });
}

function setPersonFilter(person) {
  state.currentPersonId = person.id;
  $('#personChipLabel').textContent = person.label || 'Unnamed person';
  const img = $('#personChipImg');
  if (person.rep_instance_id) {
    img.src = `/api/faces/${person.rep_instance_id}/thumb`;
    img.classList.remove('hidden');
  } else {
    img.classList.add('hidden');
  }
  $('#personFilterChip').classList.remove('hidden');
  setActiveTab('photos');
  loadPhotos();
}

function clearPersonFilter() {
  state.currentPersonId = null;
  $('#personFilterChip').classList.add('hidden');
  loadPhotos();
}

/* ================= ceremonies manager ================= */
function openCeremoniesModal() {
  if (!state.projectDetail) return;
  renderCeremonyRows();
  $('#ceremoniesModal').classList.remove('hidden');
}

function renderCeremonyRows() {
  $('#ceremonyRows').innerHTML = state.projectDetail.ceremonies.map((c, i) => `
    <div class="ceremony-row" data-id="${c.id}">
      <span class="c-order">${i + 1}</span>
      <input class="text-input ceremony-name" value="${esc(c.name)}" data-name-for="${c.id}" maxlength="60" aria-label="Ceremony name">
      <button class="icon-mini" data-move="-1" title="Move up" aria-label="Move ${esc(c.name)} up">↑</button>
      <button class="icon-mini" data-move="1" title="Move down" aria-label="Move ${esc(c.name)} down">↓</button>
      <button class="icon-mini icon-mini-danger" data-del="${c.id}" title="Delete ceremony" aria-label="Delete ${esc(c.name)}">×</button>
    </div>`).join('');
}

async function refreshCeremonies() {
  state.projectDetail = await api(`/api/projects/${state.currentProjectId}`);
  fillCeremonyFilters();
  renderCeremonyRows();
  await loadPhotos();
}

async function addCeremony() {
  const input = $('#ceremonyAddInput');
  const name = input.value.trim();
  if (!name) return;
  await api(`/api/projects/${state.currentProjectId}/ceremonies`, { method: 'POST', body: JSON.stringify({ name }) });
  input.value = '';
  await refreshCeremonies();
}

function onCeremonyNameChange(e) {
  const input = e.target.closest('.ceremony-name'); if (!input) return;
  const id = +input.dataset.nameFor;
  const name = input.value.trim();
  if (!name) { toast('Ceremony name cannot be empty'); return; }
  api(`/api/ceremonies/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) })
    .then(() => { const c = state.projectDetail.ceremonies.find(c => c.id === id); if (c) c.name = name; });
}

async function onCeremonyRowClick(e) {
  const row = e.target.closest('.ceremony-row'); if (!row) return;
  const id = +row.dataset.id;
  const list = state.projectDetail.ceremonies;
  const idx = list.findIndex(c => c.id === id);
  const moveBtn = e.target.closest('[data-move]');
  if (moveBtn) {
    const dir = +moveBtn.dataset.move, j = idx + dir;
    if (j < 0 || j >= list.length) return;
    const a = list[idx], b = list[j];
    await api(`/api/ceremonies/${a.id}`, { method: 'PATCH', body: JSON.stringify({ sort_order: b.sort_order }) });
    await api(`/api/ceremonies/${b.id}`, { method: 'PATCH', body: JSON.stringify({ sort_order: a.sort_order }) });
    await refreshCeremonies();
    return;
  }
  if (e.target.closest('[data-del]')) {
    if (!confirm('Delete this ceremony? Its photos become "Unassigned" (not deleted).')) return;
    await api(`/api/ceremonies/${id}`, { method: 'DELETE' });
    refreshCeremonies();
  }
}

/* ================= library delete ================= */
async function lbDeletePhoto() {
  const p = currentPhoto(); if (!p) return;
  if (!confirm(`Delete "${p.filename}" from the library? The file is deleted permanently.`)) return;
  await api(`/api/photos/${p.id}`, { method: 'DELETE' });
  state.lightboxList.splice(state.lightboxIndex, 1);
  if (state.lightboxList.length === 0) {
    closeLightbox();
  } else {
    state.lightboxIndex = Math.min(state.lightboxIndex, state.lightboxList.length - 1);
    syncLightboxImage(); syncLightboxPanel();
  }
  await loadProjects(); await refreshProjectHero(); await loadPhotos();
  toast('Photo deleted');
}

async function bulkDeletePhotos() {
  const ids = [...state.selection];
  if (!ids.length) return;
  if (!confirm(`Delete ${ids.length} photo${ids.length === 1 ? '' : 's'} from the library? Files are deleted permanently.`)) return;
  await api('/api/photos/delete-bulk', { method: 'POST', body: JSON.stringify({ ids }) });
  state.selection.clear(); updateBulkBar();
  await loadProjects(); await refreshProjectHero(); await loadPhotos();
  toast(`Deleted ${ids.length} photo${ids.length === 1 ? '' : 's'}`);
}

/* ================= best picks ================= */
async function runBestPicks() {
  if (!state.currentProjectId) return;
  const per = Math.max(1, Math.min(50, +$('#perCeremony').value || 8));
  const { groups } = await api(`/api/projects/${state.currentProjectId}/best-picks`, {
    method: 'POST', body: JSON.stringify({ per_ceremony: per }),
  });
  if (!groups.length) { $('#bestGroups').innerHTML = '<div class="grid-empty"><h3>No photos yet</h3></div>'; return; }
  $('#bestGroups').innerHTML = groups.map(g => `
    <div class="best-group" data-picked="${esc(g.picked.join(','))}">
      <div class="best-group-head">
        <h3>${esc(g.ceremony)}</h3>
        <span>top ${g.picked.length} of ${g.available} · avg quality ${g.avg_quality}</span>
      </div>
      <div class="photo-grid">
        ${g.picked.map(id => `
          <div class="photo-card" data-id="${id}"><img loading="lazy" src="/api/photos/${id}/thumb" alt="Best pick ${id}"></div>`).join('')}
      </div>
    </div>`).join('');
}

async function bestGroupClick(e) {
  const card = e.target.closest('.photo-card'); if (!card) return;
  const id = +card.dataset.id;
  // build lightbox list from all picked ids across groups
  const ids = $$('#bestGroups .photo-card').map(c => +c.dataset.id);
  const details = await Promise.all(ids.map(async i => {
    // lightweight fetch via full list endpoint cached per id is not available; synthesize from cached project photos if present
    const cached = state.allPhotos.find(p => p.id === i);
    return cached || { id: i, filename: `Photo ${i}`, quality: 0, tags: [], palette: [], faces: 0, smiling_faces: 0, scene: 'unsure', exposure: 'ok', sharpness: 0 };
  }));
  openLightbox(details, details.findIndex(p => p.id === id));
}

async function addBestPicksToAlbum() {
  await ensureAlbumsLoaded();
  const ids = $$('#bestGroups .photo-card').map(c => +c.dataset.id);
  if (!ids.length) { toast('Press Pick first'); return; }
  const target = state.albums[0];
  if (!target) { toast('Create an album first (Albums tab)'); return; }
  await addPhotosToAlbum(target.id, ids, target.name);
}

/* ================= albums ================= */
async function ensureAlbumsLoaded() {
  if (!state.currentProjectId) return;
  state.albums = await api(`/api/projects/${state.currentProjectId}/albums`);
}

async function loadAlbums() {
  await ensureAlbumsLoaded();
  renderAlbumsList();
  fillAlbumSelect($('#bulkAlbum'));
}

function renderAlbumsList() {
  const el = $('#albumsList');
  if (!state.albums.length) {
    el.innerHTML = '<div class="muted" style="padding:10px 4px">No albums yet. Create one above.</div>';
    return;
  }
  el.innerHTML = state.albums.map(a => `
    <div class="album-item ${a.id === state.currentAlbumId ? 'active' : ''}" data-id="${a.id}">
      <div><div class="a-name">${esc(a.name)}</div><div class="a-count">${a.photo_count} photo${a.photo_count === 1 ? '' : 's'}</div></div>
      <div class="a-count">›</div>
    </div>`).join('');
}

function onAlbumListClick(e) {
  const item = e.target.closest('.album-item'); if (!item) return;
  openAlbum(+item.dataset.id);
}

async function openAlbum(id) {
  state.currentAlbumId = id;
  $('#albumDetailEmpty').classList.add('hidden');
  $('#albumDetail').classList.remove('hidden');
  const { album, photos } = await api(`/api/albums/${id}`);
  state.albumPhotos = photos;
  $('#albumNameInput').value = album.name;
  $('#albumCount').textContent = `${photos.length} photo${photos.length === 1 ? '' : 's'}`;
  $('#albumGrid').innerHTML = photos.map(p => `
    <div class="photo-card" draggable="true" data-id="${p.id}">
      <img loading="lazy" src="/api/photos/${p.id}/thumb" alt="${esc(p.filename)}">
      <span class="drag-handle">drag</span>
      <button class="remove-album-photo" data-remove="${p.id}" title="Remove from album">×</button>
    </div>`).join('');
  // drag reorder
  $$('#albumGrid .photo-card').forEach(card => {
    card.addEventListener('dragstart', () => { state.draggedPhotoId = +card.dataset.id; });
    card.addEventListener('dragover', e => e.preventDefault());
    card.addEventListener('drop', async e => {
      e.preventDefault();
      const targetId = +card.dataset.id;
      const draggedId = state.draggedPhotoId;
      if (!draggedId || draggedId === targetId) return;
      const ids = state.albumPhotos.map(p => p.id);
      const from = ids.indexOf(draggedId), to = ids.indexOf(targetId);
      ids.splice(to, 0, ids.splice(from, 1)[0]);
      await api(`/api/albums/${id}/reorder`, { method: 'POST', body: JSON.stringify({ photo_ids: ids }) });
      openAlbum(id);
    });
  });
  renderAlbumsList();
}

const currentAlbumId = () => state.currentAlbumId;

function onAlbumGridClick(e) {
  const rm = e.target.closest('[data-remove]');
  if (rm) {
    e.stopPropagation();
    removePhotoFromAlbum(+rm.dataset.remove);
    return;
  }
  const card = e.target.closest('.photo-card');
  if (card) openLightbox(state.albumPhotos, state.albumPhotos.findIndex(p => p.id === +card.dataset.id));
}

async function removePhotoFromAlbum(photoId) {
  await api(`/api/albums/${state.currentAlbumId}/photos/${photoId}`, { method: 'DELETE' });
  openAlbum(state.currentAlbumId);
  loadAlbums();
}

async function createAlbum() {
  const name = $('#newAlbumName').value.trim(); if (!name) { toast('Name the album first'); return; }
  const { id } = await api(`/api/projects/${state.currentProjectId}/albums`, { method: 'POST', body: JSON.stringify({ name }) });
  $('#newAlbumName').value = '';
  await loadAlbums();
  openAlbum(id);
}

async function renameAlbum() {
  if (!state.currentAlbumId) return;
  await api(`/api/albums/${state.currentAlbumId}`, { method: 'PATCH', body: JSON.stringify({ name: $('#albumNameInput').value.trim() || 'Album' }) });
  loadAlbums();
}

async function deleteAlbum() {
  if (!state.currentAlbumId) return;
  if (!confirm('Delete this album? Photos are NOT deleted, only the album.')) return;
  await api(`/api/albums/${state.currentAlbumId}`, { method: 'DELETE' });
  state.currentAlbumId = null;
  $('#albumDetail').classList.add('hidden');
  $('#albumDetailEmpty').classList.remove('hidden');
  loadAlbums();
}

async function fillAlbumSelect(sel) {
  await ensureAlbumsLoaded();
  const cur = sel.value;
  sel.innerHTML = ['<option value="">Add to album…</option>']
    .concat(state.albums.map(a => `<option value="${a.id}">${esc(a.name)}</option>`)).join('');
  sel.value = cur;
}

async function addPhotosToAlbum(albumId, ids, albumName) {
  const { added } = await api(`/api/albums/${albumId}/photos`, { method: 'POST', body: JSON.stringify({ photo_ids: ids }) });
  toast(`Added ${added} photo${added === 1 ? '' : 's'} to “${albumName}”`);
  loadAlbums();
  if (state.currentAlbumId === +albumId) openAlbum(+albumId);
}

async function addSelectionToAlbum(albumId) {
  const album = state.albums.find(a => a.id === +albumId);
  await addPhotosToAlbum(+albumId, [...state.selection], album?.name || 'album');
  $('#bulkAlbum').value = '';
}

/* ================= shot list ================= */
async function loadShotlist() {
  const items = await api(`/api/projects/${state.currentProjectId}/shotlist`);
  const byCat = {};
  for (const i of items) (byCat[i.category] ||= []).push(i);
  const done = items.filter(i => i.done).length;
  const pct = items.length ? Math.round((done / items.length) * 100) : 0;
  $('#ringPct').textContent = pct + '%';
  const C = 2 * Math.PI * 34;
  $('#ringFg').style.strokeDashoffset = String(C * (1 - pct / 100));
  $('#shotlistWrap').innerHTML = Object.entries(byCat).map(([cat, list]) => `
    <div class="shotlist-cat">
      <h3>${esc(cat)}</h3>
      ${list.map(i => `
        <div class="shot-item ${i.done ? 'done' : ''}" data-id="${i.id}" role="checkbox" aria-checked="${i.done}" tabindex="0">
          <div class="shot-check"><svg viewBox="0 0 24 24" width="15" height="15"><path d="M9.5 16.2 5.8 12.5l-1.8 1.8 5.5 5.5 12-12-1.8-1.8z" fill="currentColor"/></svg></div>
          <span class="shot-text">${esc(i.text)}</span>
          ${i.auto_done ? '<span class="shot-auto">AI ✓</span>' : ''}
          <button class="shot-remove" data-remove="${i.id}" title="Remove this shot" aria-label="Remove ${esc(i.text)}">×</button>
        </div>`).join('')}
    </div>`).join('');
}

async function onShotlistClick(e) {
  const rm = e.target.closest('[data-remove]');
  if (rm) {
    e.stopPropagation();
    await api(`/api/shotlist/${rm.dataset.remove}`, { method: 'DELETE' });
    loadShotlist();
    return;
  }
  const item = e.target.closest('.shot-item'); if (!item) return;
  const id = +item.dataset.id;
  const nowDone = !item.classList.contains('done');
  await api(`/api/shotlist/${id}`, { method: 'PATCH', body: JSON.stringify({ done: nowDone }) });
  loadShotlist();
}

async function addShotlistItem() {
  const input = $('#shotAddInput');
  const text = input.value.trim();
  if (!text) return;
  await api(`/api/projects/${state.currentProjectId}/shotlist`, { method: 'POST', body: JSON.stringify({ text }) });
  input.value = '';
  toast('Shot added to your checklist');
  loadShotlist();
}

async function automatchShotlist() {
  const { matched } = await api(`/api/projects/${state.currentProjectId}/shotlist/automatch`, { method: 'POST' });
  toast(matched ? `Matched ${matched} shots from the list` : 'No new matches. Add more photos and try again.');
  loadShotlist();
}

/* ================= stats ================= */
async function loadStats() {
  const s = await api(`/api/projects/${state.currentProjectId}/stats`);
  $('#statCards').innerHTML = [
    [s.total, 'total photos'],
    [s.avg_quality, 'avg quality'],
    [s.favorites, 'favourites'],
    [s.rejected, 'rejected'],
    [s.blurry, 'blurry shots'],
    [s.dark + s.bright, 'exposure issues'],
  ].map(([n, label]) => `<div class="stat-card"><b>${n}</b><span>${label}</span></div>`).join('');
  const maxCount = Math.max(1, ...s.per_ceremony.map(c => c.count));
  $('#ceremonyBars').innerHTML = s.per_ceremony.length
    ? s.per_ceremony.map(c => `
      <div class="ceremony-bar">
        <span>${esc(c.ceremony)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${(c.count / maxCount) * 100}%"></div></div>
        <span class="bar-num">${c.count} · q${c.avg_quality}</span>
      </div>`).join('')
    : '<p class="muted">No photos yet.</p>';
  const scene = s.scene_split;
  const sceneTotal = Math.max(1, (scene.indoor || 0) + (scene.outdoor || 0) + (scene.unsure || 0));
  $('#sceneSplit').innerHTML = [
    ['outdoor', 'Outdoor'], ['indoor', 'Indoor'], ['unsure', 'Unsure'],
  ].map(([k, label]) => {
    const n = scene[k] || 0; if (!n) return '';
    return `<div class="scene-seg scene-${k}" style="flex:${n}" title="${label}: ${n}">${Math.round((n / sceneTotal) * 100)}% ${label} (${n})</div>`;
  }).join('');
  const ratings = [0, 1, 2, 3, 4, 5].map(r => s.rating_dist[String(r)] || 0);
  const maxRating = Math.max(1, ...ratings);
  $('#ratingDist').innerHTML = ratings.map((n, i) => `
    <div class="rd-col"><div class="rd-bar" style="height:${(n / maxRating) * 84}px" title="${n} photos"></div><div class="rd-label">${i === 0 ? 'unrated' : '★'.repeat(i)} · ${n}</div></div>`).join('');
  $('#topPhotos').innerHTML = s.top_photos.map(t =>
    `<img src="/api/photos/${t.id}/thumb" alt="Top pick (quality ${t.quality})" title="Quality ${t.quality}" data-topid="${t.id}">`).join('');
}

/* ================= settings ================= */
async function loadSettings() {
  const s = await api('/api/settings');
  $('#setApiBase').value = s.api_base || '';
  $('#setApiKey').value = '';
  $('#setApiKey').placeholder = s.has_key ? `Saved (${s.api_key}). Type to replace` : 'sk-…';
  $('#setModel').value = s.vision_model || 'gpt-4o-mini';
  $('#setWatermark').value = s.watermark || '';
  $('#setPhotographer').value = s.photographer || '';
  $('#setPrefix').value = s.filename_prefix || '';
}

async function saveSettings() {
  const body = {
    api_base: $('#setApiBase').value.trim(),
    vision_model: $('#setModel').value.trim(),
    watermark: $('#setWatermark').value.trim(),
    photographer: $('#setPhotographer').value.trim(),
    filename_prefix: $('#setPrefix').value.trim(),
  };
  const key = $('#setApiKey').value.trim();
  if (key) body.api_key = key;
  await api('/api/settings', { method: 'POST', body: JSON.stringify(body) });
  $('#setApiKey').value = '';
  toast('Settings saved');
  loadSettings();
}

async function testConnection() {
  await saveSettings();
  const res = await api('/api/settings/test', { method: 'POST' });
  toast(res.ok ? 'Connected to your endpoint' : `Connection failed: ${res.error}`);
}

async function clearKey() {
  await api('/api/settings', { method: 'POST', body: JSON.stringify({ clear_key: true }) });
  toast('API key removed. ShaadiLens is fully offline now.');
  loadSettings();
}

async function runCloudAnalysis() {
  const btn = $('#runCloudBtn');
  btn.disabled = true;
  $('#cloudProgress').classList.remove('hidden');
  let totalAnalyzed = 0, remaining = Infinity;
  try {
    while (remaining > 0) {
      const res = await api(`/api/projects/${state.currentProjectId}/analyze-cloud`, {
        method: 'POST', body: JSON.stringify({ limit: 10 }),
      });
      totalAnalyzed += res.analyzed;
      remaining = res.remaining;
      const firstBatch = Math.max(1, totalAnalyzed + remaining);
      $('#cloudBar').style.width = `${Math.round((totalAnalyzed / firstBatch) * 100)}%`;
      $('#cloudProgressText').textContent = `Captioned ${totalAnalyzed} photos · ${remaining} remaining`;
      if (res.analyzed === 0 && res.remaining === 0) break;
      if (res.analyzed === 0) break; // endpoint down — stop looping
    }
    toast(`${totalAnalyzed} photos captioned`);
    loadPhotos();
  } catch (e) {
    toast('Cloud analysis stopped: ' + e.message);
  } finally {
    btn.disabled = false;
    setTimeout(() => $('#cloudProgress').classList.add('hidden'), 2500);
  }
}

async function deleteProject() {
  if (!state.currentProjectId) return;
  const name = state.projectDetail?.project?.name || 'this wedding';
  if (!confirm(`Delete “${name}” and ALL its uploaded photos? This cannot be undone.`)) return;
  await api(`/api/projects/${state.currentProjectId}`, { method: 'DELETE' });
  state.currentProjectId = null;
  state.projectDetail = null;
  $('#projectView').classList.add('hidden');
  $('#emptyState').classList.remove('hidden');
  loadProjects();
  toast('Wedding deleted');
}

/* ================= tabs ================= */
function setActiveTab(tab) {
  state.activeTab = tab;
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === tab));
  $$('.tab-panel').forEach(p => p.classList.add('hidden'));
  $(`#tab-${tab}`).classList.remove('hidden');
  if (tab === 'best') runBestPicks();
  else if (tab === 'albums') loadAlbums();
  else if (tab === 'people') loadPeople();
  else if (tab === 'shotlist') loadShotlist();
  else if (tab === 'stats') loadStats();
  else if (tab === 'settings') loadSettings();
}

/* ================= keyboard ================= */
function onKeydown(e) {
  const tag = (e.target.tagName || '').toLowerCase();
  const inField = tag === 'input' || tag === 'textarea' || tag === 'select';
  if (e.key === 'Escape') {
    state.cullMode = false;
    $('#cullBanner').classList.add('hidden');
    closeLightbox();
    $$('.modal').forEach(m => m.classList.add('hidden'));
    return;
  }
  if (inField) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); undoLastAction(); return; }
  const key = e.key.toLowerCase();
  const lightboxOpen = !$('#lightbox').classList.contains('hidden');
  if (key === '/') { e.preventDefault(); $('#searchInput').focus(); return; }
  if (lightboxOpen && key === 'arrowleft') return stepLightbox(-1);
  if (lightboxOpen && key === 'arrowright') return stepLightbox(1);
  const sel = () => [...state.selection];
  const p = currentPhoto();
  if (key === 'f') {
    if (lightboxOpen && p) return lbToggle('favorite');
    if (sel().length) return bulkAction('favorite');
  }
  if (key === 'x') {
    if (lightboxOpen && p) return lbToggle('rejected');
    if (sel().length) return bulkAction('reject');
  }
  if (key === 'a' && lightboxOpen && p) {
    toggleSelect(p.id);
    return;
  }
  if (/^[0-5]$/.test(key)) {
    const rating = +key;
    if (lightboxOpen && p) { patchPhoto(p.id, { rating }).then(() => { p.rating = rating; syncLightboxPanel(); }); return; }
    if (sel().length) return bulkAction('rate', rating);
  }
  if (key === 'u') { e.preventDefault(); $('#fileInput').click(); }
  if (key === 'e') {
    if (state.currentAlbumId) exportAlbumPdf();
    else toast('Open an album first, then press E to export its PDF');
  }
}


/* ================= background jobs ================= */
const JOB_LABELS = { import: 'Reading folder', faces: 'Scanning faces', eyes: 'Checking for closed eyes' };
const trackedJobs = new Set();

async function resumeJobs(pid) {
  $('#jobsBar').innerHTML = '';
  $('#jobsBar').classList.add('hidden');
  try {
    const list = await api(`/api/projects/${pid}/jobs`);
    list.filter(j => j.status === 'running').forEach(trackJob);
    // photos added before the closed-eye check existed get checked once, quietly
    trackJob(await api(`/api/projects/${pid}/jobs/eyes`, { method: 'POST' }));
  } catch (e) { console.error(e); }
}

function jobRow(job) {
  let row = document.getElementById('job-' + job.id);
  if (!row) {
    row = document.createElement('div');
    row.id = 'job-' + job.id;
    row.className = 'job-row';
    row.innerHTML = '<span class="job-name"></span><div class="job-track"><div class="job-fill"></div></div><span class="job-count"></span>';
    $('#jobsBar').appendChild(row);
    $('#jobsBar').classList.remove('hidden');
  }
  return row;
}

function renderJob(job) {
  if (job.status !== 'running' && !job.total) { document.getElementById('job-' + job.id)?.remove(); return; }
  const row = jobRow(job);
  row.classList.toggle('done', job.status === 'done');
  row.classList.toggle('failed', job.status === 'failed');
  row.querySelector('.job-name').textContent = JOB_LABELS[job.kind] || job.kind;
  row.querySelector('.job-fill').style.width = job.total ? `${Math.round((job.done / job.total) * 100)}%` : '0%';
  row.querySelector('.job-count').textContent =
    job.status === 'failed' ? 'Stopped: ' + job.error
    : job.status === 'done' ? (job.message || 'Done')
    : `${job.done.toLocaleString()} of ${job.total ? job.total.toLocaleString() : '…'}`;
}

async function trackJob(job) {
  if (!job || trackedJobs.has(job.id)) return;
  trackedJobs.add(job.id);
  const pid = job.project_id;
  let lastDone = job.done;
  renderJob(job);
  while (job.status === 'running') {
    await new Promise(r => setTimeout(r, 1000));
    try { job = await api(`/api/jobs/${job.id}`); } catch (e) { job = { ...job, status: 'failed', error: e.message }; }
    if (state.currentProjectId !== pid) { trackedJobs.delete(job.id); return; }
    renderJob(job);
    // new photos from a folder read show up as they land, every 50 or so
    if (job.kind === 'import' && job.done - lastDone >= 50) { lastDone = job.done; loadPhotos(); }
  }
  trackedJobs.delete(job.id);
  if (state.currentProjectId !== pid) return;
  if (job.status === 'done' && job.kind === 'import') {
    const r = job.result || {};
    if (r.failed) toast(`${r.failed} file${r.failed === 1 ? '' : 's'} could not be read. First one: ${(r.errors || [])[0] || ''}`, 8000);
  }
  if (job.status === 'done' && job.kind === 'faces') loadPeople();
  if (job.status === 'done') { await loadProjects(); await refreshProjectHero(); loadPhotos(); }
  setTimeout(() => {
    document.getElementById('job-' + job.id)?.remove();
    if (!$('#jobsBar').children.length) $('#jobsBar').classList.add('hidden');
  }, 6000);
}

/* ================= folder import ================= */
function openFolderModal() {
  $('#folderModal').classList.remove('hidden');
  $('#folderPath').focus();
}

async function startFolderImport() {
  const path = $('#folderPath').value.trim();
  if (!path) { $('#folderPath').focus(); return; }
  try {
    const job = await api(`/api/projects/${state.currentProjectId}/import-folder`, { method: 'POST', body: JSON.stringify({ path }) });
    $('#folderModal').classList.add('hidden');
    setActiveTab('photos');
    trackJob(job);
  } catch (e) { toast(e.message, 6000); }
}

/* ================= camera clocks ================= */
async function openCamerasModal() {
  const rows = await api(`/api/projects/${state.currentProjectId}/cameras`);
  $('#cameraRows').innerHTML = rows.map(c => `
    <div class="camera-row">
      <div>
        <div class="camera-name">${esc(c.body || 'Camera not recorded')}</div>
        <div class="camera-meta">${c.photos.toLocaleString()} photos${c.first ? `, ${esc(fmtTime(c.first))} to ${esc(fmtTime(c.last))}` : ''}</div>
      </div>
      <label class="camera-offset">Clock is off by
        <input class="text-input" type="number" step="1" value="${Math.round(c.offset_seconds / 60)}" data-body="${esc(c.body)}" aria-label="Minutes to add for ${esc(c.body || 'unknown camera')}">
        minutes
      </label>
    </div>`).join('') || '<p class="muted">No photos yet.</p>';
  $('#camerasModal').classList.remove('hidden');
}

async function onCameraOffsetChange(e) {
  const input = e.target.closest('input[data-body]'); if (!input) return;
  const minutes = parseInt(input.value, 10);
  if (Number.isNaN(minutes)) { toast('Enter whole minutes, for example 12 or -90'); return; }
  try {
    const r = await api(`/api/projects/${state.currentProjectId}/cameras`, {
      method: 'PUT', body: JSON.stringify({ camera_body: input.dataset.body, offset_seconds: minutes * 60 }),
    });
    toast(r.moved_by ? `Moved ${input.dataset.body || 'those'} photos by ${Math.round(r.moved_by / 60)} min. Bursts regrouped.` : 'No change');
    loadPhotos();
  } catch (err) { toast(err.message, 6000); }
}

/* ================= backup, restore, print PDF ================= */
function backupProject() {
  if (!state.currentProjectId) return;
  toast('Preparing the backup. Large weddings take a minute before the download starts.', 6000);
  window.location = `/api/projects/${state.currentProjectId}/backup.zip`;
}

async function onRestoreChosen(e) {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file) return;
  toast('Restoring ' + file.name + '…', 6000);
  const fd = new FormData();
  fd.append('file', file);
  try {
    const r = await api('/api/restore', { method: 'POST', body: fd });
    await loadProjects();
    await selectProject(r.project_id);
    toast(`Restored ${r.photos.toLocaleString()} photos`);
  } catch (err) { toast('Restore failed: ' + err.message, 8000); }
}

function exportAlbumPdf() {
  const id = currentAlbumId(); if (!id) return;
  const dpi = $('#pdfQuality').value, layout = $('#pdfLayout').value;
  if (dpi === '300') toast('Building the print PDF. This takes a while for big albums.', 6000);
  window.location = `/api/albums/${id}/export.pdf?dpi=${dpi}&layout=${layout}`;
}


/* ================= theme ================= */
const THEMES = ['system', 'light', 'dark'];
function currentTheme() { return document.documentElement.dataset.theme || 'system'; }
function syncThemeButton() {
  const t = currentTheme();
  $('#themeBtn').textContent = 'Theme: ' + t[0].toUpperCase() + t.slice(1);
}
function cycleTheme() {
  const next = THEMES[(THEMES.indexOf(currentTheme()) + 1) % THEMES.length];
  if (next === 'system') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = next;
  try { if (next === 'system') localStorage.removeItem('shaadilens-theme'); else localStorage.setItem('shaadilens-theme', next); } catch (_) {}
  syncThemeButton();
}


/* ================= demo wedding + updates ================= */
async function loadDemo() {
  const btn = $('#demoBtn');
  btn.disabled = true; btn.textContent = 'Reading 22 sample photos...';
  try {
    const r = await api('/api/demo', { method: 'POST' });
    await loadProjects();
    await selectProject(r.id);
  } catch (e) { toast('Could not load the demo: ' + e.message); }
  finally { btn.disabled = false; btn.textContent = 'Load the demo wedding'; }
}

async function checkForUpdates() {
  const out = $('#updateResult');
  out.textContent = 'Checking...';
  try {
    const r = await api('/api/update-check');
    $('#appVersion').textContent = r.current;
    if (r.newer) {
      out.innerHTML = `Version ${esc(r.latest)} is out. <a href="${esc(r.url)}" target="_blank" rel="noopener">Download it from GitHub</a>, then run the installer. Your weddings stay.`;
    } else {
      out.textContent = `You have the newest version (${r.current}).`;
    }
  } catch (e) { out.textContent = e.message; }
}
