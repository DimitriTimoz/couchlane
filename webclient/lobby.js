/* Everything before the stream: games, captures, files and settings. */

import { GameLibrary, artwork, storeName } from './shared/library.js';
import * as gamepads from './gamepads.js';
import { $, attempt, button, bytes, day, el, played, toast } from './page.js';
import { videoCodecs } from './player.js';
import { api, download, login, picture, request } from './server.js';
import { autoSize, save, screenSize, settings } from './settings.js';

export const state = { apps: [], games: [], activity: {}, session: null };
let connect;

export const find = (id) => [...state.games, ...state.apps].find((item) => item.id === id);
export const nameOf = (id) => find(id)?.name || id;
export const running = () => (state.session?.app && state.session.state !== 'stopping' ? state.session.app : null);

// --- Games ------------------------------------------------------------------------

let library;

export async function refreshSession() {
    state.session = await api('GET', '/api/session').catch(() => null);
    drawNow();
    return state.session;
}

async function refreshLibrary() {
    const data = await api('GET', '/api/library');
    Object.assign(state, { games: data.games, activity: data.activity });
    library.update(state.games, running());
    drawNow();
}

/** The game played last, offered while nothing runs. */
const latest = () => state.games.filter((g) => g.installed && g.last_played).sort((a, b) => b.last_played - a.last_played)[0];

function drawNow() {
    const app = running();
    const item = app ? find(app) : latest();
    $('nowTitle').textContent = app ? nameOf(app) : item?.name || 'Ready to play';
    const status = state.session;
    $('nowText').textContent = !status ? 'The server does not answer.'
        : !app ? (item ? `Last played ${day(item.last_played)}` : 'Open the home screen of the server to install your first game.')
            : status.paused ? 'Paused. It continues when you connect.' : status.state === 'starting' ? 'It is starting.' : 'It is running, where you left it.';
    $('connect').textContent = app ? 'Resume' : item ? 'Continue' : 'Home screen';
    $('home').hidden = !item;
    $('closeApp').hidden = !app;
    const box = $('nowPicture');
    const path = status?.preview && app ? `/api/session/preview?at=${status.preview}` : item?.hero ? artwork(item.id, 'hero') : '';
    if (box.dataset.path !== path) {
        box.dataset.path = path;
        box.style.backgroundImage = '';
        box.classList.toggle('empty', !path);
        if (path) picture(path).then((url) => { if (box.dataset.path === path) box.style.backgroundImage = `url("${url}")`; }).catch(() => {});
    }
}

function drawApps() {
    $('apps').replaceChildren(...state.apps.filter((app) => app.id !== 'rom-manager' && app.installed).map((app) => {
        const node = button(app.name, () => play(app), 'app');
        if (/^#[0-9a-f]{6}$/i.test(app.color || '')) node.style.setProperty('--color', app.color);
        return node;
    }));
}

/** Start something on the server, then open the stream. */
export async function play(item, restart = false) {
    const app = running();
    if (item.progress !== null && item.progress !== undefined) { toast(`${item.name} is still being installed.`); return; }
    if (app === item.id && !restart) { connect(item); return; }
    if (app && item.launcher !== app && !await window.kyberAsk({
        title: `Close ${nameOf(app)}?`, action: restart ? 'Restart' : 'Close and play', danger: true,
        text: 'Only one game runs at a time. Progress that is not saved will be lost.',
    })) return;
    connect(item, () => api('POST', '/api/session', { action: 'launch', app: item.id, restart }));
}

async function closeApp() {
    const app = running();
    if (app && await window.kyberAsk({ title: `Close ${nameOf(app)}?`, text: 'Progress that is not saved will be lost.', action: 'Close', danger: true })) {
        await attempt(() => api('POST', '/api/session', { action: 'stop' }));
        refreshSession();
    }
}

function showDetails(game) {
    const dialog = $('details');
    const active = running() === game.id;
    const cover = el('div', { class: 'details-cover' });
    if (game.cover) picture(artwork(game.id, 'cover')).then((url) => cover.append(el('img', { src: url, alt: '' }))).catch(() => {});
    const act = (action) => () => { dialog.close(); action(); };
    const installing = game.progress !== null && game.progress !== undefined;
    const start = button(installing ? `Installing, ${game.progress}%` : active ? 'Resume' : 'Play', act(() => play(game)), 'k-btn primary big');
    start.disabled = installing || !game.installed;
    dialog.replaceChildren(cover, el('div', {},
        el('h2', { text: game.name }),
        el('p', { text: [storeName(game.store), played(game.seconds), game.last_played ? `last played ${day(game.last_played)}` : 'not played yet', game.size && bytes(game.size)].filter(Boolean).join(', ') }),
        el('div', { class: 'details-actions' }, start,
            active && button('Restart', act(() => play(game, true))),
            button(game.favorite ? 'Remove from favorites' : 'Add to favorites', act(() => attempt(async () => {
                await api('POST', '/api/library/favorite', { id: game.id, favorite: !game.favorite });
                await refreshLibrary();
            }))),
            find(game.launcher) && button(`Open ${nameOf(game.launcher)}`, act(() => play(find(game.launcher)))),
            button('Back', () => dialog.close()))));
    dialog.showModal();
    start.focus();
}

// --- Captures ------------------------------------------------------------------------

async function openCaptures() {
    let captures = [];
    await attempt(async () => { captures = (await api('GET', '/api/captures')).captures; });
    const box = $('captures');
    if (!captures.length) {
        box.replaceChildren(el('p', { class: 'empty', text: 'No capture yet. Choose Screenshot in the menu while you play: it is taken on the server, in full quality.' }));
        return;
    }
    const loader = new IntersectionObserver((entries) => {
        for (const { target, isIntersecting } of entries) {
            if (!isIntersecting) continue;
            loader.unobserve(target);
            picture(target.dataset.path).then((url) => { target.src = url; }).catch(() => {});
        }
    }, { rootMargin: '300px' });
    box.replaceChildren(...captures.map((capture) => {
        const image = el('img', { alt: `Capture of ${nameOf(capture.app)}`, 'data-path': `/api/captures/file?name=${encodeURIComponent(capture.name)}` });
        loader.observe(image);
        return el('figure', {}, image, el('figcaption', {},
            el('span', {}, el('b', { text: capture.app === 'screen' ? 'Home screen' : nameOf(capture.app) }), el('i', { text: day(capture.when) })),
            button('Download', () => attempt(() => download('/api/captures/ticket', { name: capture.name }, capture.name))),
            button('Delete', async () => {
                if (!await window.kyberAsk({ title: 'Delete this capture?', text: 'It will be deleted for good.', action: 'Delete', danger: true })) return;
                if (await attempt(() => api('POST', '/api/captures/delete', { name: capture.name }))) openCaptures();
            }, 'k-btn danger')));
    }));
}

// --- Files -----------------------------------------------------------------------------

let files;
function openFiles() {
    files ??= new window.RomManager($('roms'), {
        api,
        sendChunk: (query, blob, signal) => request('POST', `/api/roms/upload_chunk?${new URLSearchParams(query)}`, { raw: blob, signal }),
        download: (path, name) => download('/api/roms/download_ticket', { path }, name),
    });
    files.open();
}
window.addEventListener('beforeunload', (event) => { if (files?.upload) event.preventDefault(); });

// --- Settings ----------------------------------------------------------------------------

function bindSettings() {
    const text = ([width, height]) => `${width} x ${height}`;
    $('resolution').options[0].textContent = `Automatic (${text(autoSize())})`;
    $('resolution').options[1].textContent = `Every pixel of this screen (${text(screenSize())})`;
    for (const name of ['resolution', 'rate', 'bitrate', 'codec', 'transport', 'touch']) {
        const field = $(name);
        field.value = String(settings[name]);
        if (!field.value) field.selectedIndex = 0;
        field.addEventListener('change', () => {
            settings[name] = typeof settings[name] === 'number' ? Number(field.value) : field.value;
            save();
        });
    }
    $('nintendo').checked = gamepads.options.nintendo = settings.nintendo;
    $('nintendo').addEventListener('change', () => {
        settings.nintendo = gamepads.options.nintendo = $('nintendo').checked;
        save();
    });
    videoCodecs().then((found) => {
        const hevc = $('codec').querySelector('[value="hevc"]');
        const names = Object.keys(found);
        if (names.length && !names.some((name) => /hevc|h\.?265/.test(name))) {
            hevc.disabled = true;
            hevc.textContent = 'HEVC (not supported by this browser)';
            if (settings.codec === 'hevc') $('codec').value = settings.codec = 'h264';
        }
    }).catch(() => {});
    for (const [id, read] of [['idle_minutes', (n) => Number(n.value)], ['pause', (n) => n.checked], ['backup', (n) => n.checked]]) {
        $(id).addEventListener('change', () => attempt(() => api('POST', '/api/settings', { [id]: read($(id)) })));
    }
    $('backupNow').addEventListener('click', async () => {
        if (await attempt(() => api('POST', '/api/saves/backup', {}))) drawSaves();
    });
    $('saveGame').addEventListener('change', drawVersions);
    $('saveRestore').addEventListener('click', restore);
}

export function showPads() {
    const pads = gamepads.connected();
    $('pads').textContent = pads.length ? pads.map((pad) => pad.id.replace(/\s*\(.*\)$/, '')).join(', ')
        : 'None. Connect one and press any button.';
}

function openSettings() {
    showPads();
    attempt(async () => {
        const values = await api('GET', '/api/settings');
        $('idle_minutes').value = String(values.idle_minutes);
        $('pause').checked = values.pause;
        $('backup').checked = values.backup;
        $('serverSettings').hidden = false;
    });
    drawSaves();
}

let saves = [];
let savesTimer;
async function drawSaves() {
    clearTimeout(savesTimer);
    const data = await api('GET', '/api/saves').catch(() => null);
    $('saves').hidden = !data?.available;
    if (!data?.available) return;
    $('savesState').textContent = data.running ? 'A backup is running.' : data.error ? `The last backup failed: ${data.error}`
        : data.finished ? `The last backup was made on ${day(data.finished)}.` : '';
    $('backupNow').disabled = data.running;
    if (data.running) savesTimer = setTimeout(drawSaves, 2000);
    else {
        saves = data.saves;
        const before = $('saveGame').value;
        $('saveGame').replaceChildren(...saves.map((entry) => el('option', { text: entry.game })));
        if (saves.some((entry) => entry.game === before)) $('saveGame').value = before;
        $('saveGame').parentElement.hidden = !saves.length;
        drawVersions();
    }
}

function drawVersions() {
    const entry = saves.find((s) => s.game === $('saveGame').value);
    $('saveVersion').replaceChildren(...(entry?.backups || []).map((b) => el('option', { value: b.id, text: `${day(b.when)}, ${bytes(b.bytes)}` })));
}

async function restore() {
    const [game, id] = [$('saveGame').value, $('saveVersion').value];
    if (!id || !await window.kyberAsk({ title: `Restore ${game}?`, action: 'Restore', text: 'The current save is backed up first.' })) return;
    $('saveRestore').disabled = true;
    await attempt(() => api('POST', '/api/saves/restore', { game, id }), `The save of ${game} was restored`);
    $('saveRestore').disabled = false;
    drawSaves();
}

// --- Screens ---------------------------------------------------------------------------------

const VIEWS = { Games: null, Captures: openCaptures, Files: openFiles, Settings: openSettings };
let view = 'Games';

function show(name) {
    view = name;
    for (const id of Object.keys(VIEWS)) $(`view${id}`).hidden = id !== name;
    for (const node of $('tabs').children) node.setAttribute('aria-current', String(node.textContent === name));
    VIEWS[name]?.();
}

let timer;
let ticks = 0;
async function poll() {
    clearTimeout(timer);
    if ($('lobby').hidden) return;
    if (!document.hidden) {
        const before = running();
        await refreshSession();
        ticks += 1;
        const installing = state.games.some((g) => g.progress !== null && g.progress !== undefined);
        if (before !== running() || ticks % (installing ? 1 : 4) === 0) await refreshLibrary().catch(() => {});
    }
    clearTimeout(timer);
    timer = setTimeout(poll, 4000);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && login) poll(); });

export async function open(message = '') {
    $('lobbyError').textContent = message;
    show(view);
    api('GET', '/api/system').then((info) => {
        $('serverName').textContent = info.hostname;
        document.title = info.hostname;
        $('serverInfo').textContent = [info.gpu, info.accelerated ? '' : 'software rendering'].filter(Boolean).join(', ');
    }).catch((error) => { if (error.code !== 401) $('lobbyError').textContent = error.message; });
    try {
        state.apps = (await api('GET', '/api/launchers')).items;
        drawApps();
        await refreshSession();
        await refreshLibrary();
    } catch { /* The error is already shown. */ }
    clearTimeout(timer);
    timer = setTimeout(poll, 4000);
}

/** ``connect(item, before)`` opens the stream, after ``before`` has run. */
export function setup(onConnect) {
    connect = onConnect;
    library = new GameLibrary($('games'), { picture, onPlay: showDetails, onOptions: showDetails });
    $('tabs').append(...Object.keys(VIEWS).map((name) => button(name, () => show(name), '')));
    $('connect').addEventListener('click', () => {
        const app = running();
        if (app || !latest()) connect(find(app));
        else play(latest());
    });
    $('home').addEventListener('click', () => connect(null, () => api('POST', '/api/session', { action: 'hub' })));
    $('closeApp').addEventListener('click', closeApp);
    bindSettings();
}
