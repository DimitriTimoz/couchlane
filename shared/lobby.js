/*
 * What the web client and the desktop client show of a server: its games, captures, files
 * and settings.
 *
 * The page provides: api(method, path, body), picture(path) -> Promise of an address,
 * sendChunk(query, blob, signal), downloadFile(path, name), downloadCapture(name), maybe
 * watch(name) for a video, guestLink(token) -> address for a friend, and connect(item, before),
 * which runs ``before`` and opens the stream. It may also provide
 * deviceSettings, an element for the settings screen, onSettings() and onSystem(info).
 */

import { FRAME_LIMITS, GameLibrary, artwork, collectionNames, storeName } from './library.js';
import { createAdded } from './added.js';
import { showInvitation } from './invite.js';
import { attempt, button, bytes, day, el, played, toast } from './page.js';

const MARKUP = `
    <header>
        <div class="server"><h1 id="serverName">Couchlane</h1><p id="serverInfo"></p></div>
        <nav id="tabs" aria-label="Screens"></nav>
    </header>
    <p class="k-error" id="lobbyError" role="alert"></p>

    <div class="view" id="viewGames">
        <div class="now">
            <div class="now-picture" id="nowPicture"></div>
            <div class="now-text"><h2 id="nowTitle"></h2><p id="nowText"></p></div>
            <button class="k-btn primary big" id="connect" type="button"></button>
            <button class="k-btn big" id="home" type="button">Home screen</button>
            <button class="k-btn big" id="invite" type="button">Play together</button>
            <button class="k-btn big" id="closeApp" type="button" hidden>Close</button>
        </div>
        <div class="apps" id="apps" aria-label="Applications"></div>
        <div id="games"></div>
    </div>

    <div class="view" id="viewCaptures" hidden><div class="captures" id="captures"></div></div>
    <div class="view" id="viewFiles" hidden><div id="roms"></div></div>

    <div class="view" id="viewSettings" hidden>
        <div class="settings" id="settings">
            <section id="serverSettings" hidden>
                <h2>When you disconnect</h2>
                <div class="grid">
                    <label class="k-field">The running game
                        <select id="idle_minutes"><option value="0">Keeps running</option><option value="5">Closes after 5 minutes</option><option value="15">Closes after 15 minutes</option><option value="30">Closes after 30 minutes</option><option value="60">Closes after 1 hour</option><option value="120">Closes after 2 hours</option><option value="240">Closes after 4 hours</option></select>
                    </label>
                </div>
                <label class="check"><input id="pause" type="checkbox"> Pause the game until you are back</label>
            </section>
            <section id="videoSettings">
                <h2>Videos</h2>
                <label class="check"><input id="replay" type="checkbox"> Keep the last minute of a game, ready to be saved in the menu</label>
            </section>
            <section id="saves" hidden>
                <h2>Game saves</h2>
                <label class="check"><input id="backup" type="checkbox"> Back up the saves after each game</label>
                <p id="savesState"></p>
                <div class="line"><select class="k-input" id="saveGame" aria-label="Game"></select><select class="k-input" id="saveVersion" aria-label="Version"></select><button class="k-btn" id="saveRestore" type="button">Restore</button></div>
                <div class="line"><button class="k-btn" id="backupNow" type="button">Back up now</button></div>
            </section>
        </div>
    </div>
    <dialog class="k-dialog details" id="details"></dialog>`;

export function createLobby(root, host) {
    root.classList.add('lobby');
    root.innerHTML = MARKUP;
    const $ = (id) => root.querySelector(`#${id}`);
    const { api, picture } = host;
    const state = { apps: [], games: [], activity: {}, session: null };
    const find = (id) => [...state.games, ...state.apps].find((item) => item.id === id);
    const nameOf = (id) => find(id)?.name || id;
    const running = () => (state.session?.app && state.session.state !== 'stopping' ? state.session.app : null);

    // --- Games ------------------------------------------------------------------------

    let known = false;
    function readSystem() {
        return api('GET', '/api/system').then((info) => {
            known = true;
            $('serverName').textContent = info.hostname;
            host.onSystem?.(info);
            $('serverInfo').textContent = [info.gpu, info.accelerated ? '' : 'software rendering'].filter(Boolean).join(', ');
        });
    }

    async function refreshSession() {
        const lost = state.session === null;
        state.session = await api('GET', '/api/session').catch(() => null);
        // It was perhaps updated while it was away.
        if (lost && state.session && known) readSystem().catch(() => {});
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
    const latest = () => state.games.filter((g) => g.installed && g.last_played && !g.hidden).sort((a, b) => b.last_played - a.last_played)[0];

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
    async function play(item, restart = false) {
        const app = running();
        if (item.progress !== null && item.progress !== undefined) { toast(`${item.name} is still being installed.`); return; }
        if (app === item.id && !restart) { host.connect(item); return; }
        if (app && item.launcher !== app && !await window.couchlaneAsk({
            title: `Close ${nameOf(app)}?`, action: restart ? 'Restart' : 'Close and play', danger: true,
            text: 'Only one game runs at a time. Progress that is not saved will be lost.',
        })) return;
        host.connect(item, () => api('POST', '/api/session', { action: 'launch', app: item.id, restart }));
    }

    async function closeApp() {
        const app = running();
        if (app && await window.couchlaneAsk({ title: `Close ${nameOf(app)}?`, text: 'Progress that is not saved will be lost.', action: 'Close', danger: true })) {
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
        const start = button(installing ? `Installing, ${game.progress}%` : active ? 'Resume' : game.setup ? 'Run its installer' : 'Play', act(() => play(game)), 'k-btn primary big');
        start.disabled = installing || !game.installed;
        dialog.replaceChildren(cover, el('div', {},
            el('h2', { text: game.name }),
            el('p', { text: [storeName(game.store), played(game.seconds), game.last_played ? `last played ${day(game.last_played)}` : 'not played yet', game.size && bytes(game.size)].filter(Boolean).join(', ') }),
            el('div', { class: 'details-actions' }, start,
                active && button('Restart', act(() => play(game, true))),
                button(game.favorite ? 'Remove from favorites' : 'Add to favorites', act(() => change('favorite', { id: game.id, favorite: !game.favorite }))),
                button('Collections', () => showCollections(game.id)),
                game.store === 'own' && !installing && button('Program and files', () => showAdded((added) => added.manage(game))),
                game.performance && button('Performance', () => showPerformance(game.id)),
                button(game.hidden ? 'Show in the library' : 'Hide from the library', act(() => change('hidden', { id: game.id, hidden: !game.hidden }))),
                find(game.launcher) && button(`Open ${nameOf(game.launcher)}`, act(() => play(find(game.launcher)))),
                button('Back', () => dialog.close()))));
        dialog.showModal();
        start.focus();
    }

    // --- Games that come from no store ---------------------------------------------------

    let addedPanel;
    function showAdded(open) {
        const dialog = $('details');
        const box = el('div', { class: 'added' });
        dialog.replaceChildren(box);
        addedPanel?.stop();
        addedPanel = createAdded(box, {
            api, toast, button: (label, action, options) => button(label, action, options?.class), list: 'details-actions', close: () => dialog.close(), changed: () => refreshLibrary().catch(() => {}),
            ask: ({ title, action, value, empty }) => window.couchlaneAsk({ title, action, empty, input: value }),
            browse: () => { dialog.close(); play(find('browser')); }, canBrowse: Boolean(find('browser')?.installed),
            sendChunk: host.sendChunk,
        });
        // This event comes late: the dialog may already be open again.
        dialog.onclose = () => { if (!dialog.open) addedPanel.stop(); };
        open(addedPanel);
        if (!dialog.open) dialog.showModal();
    }

    const change = (what, values) => attempt(async () => {
        await api('POST', `/api/library/${what}`, values);
        await refreshLibrary();
    });

    /** The frame limit of a game, and the measurements over it. */
    function showPerformance(id) {
        const game = find(id);
        const { fps, overlay } = game.performance;
        const set = async (values) => {
            await change('performance', { id, ...values });
            if ($('details').open) showPerformance(id);
        };
        const choice = (label, pressed, values) => {
            const node = button(label, () => set(values), 'k-btn member');
            node.setAttribute('aria-pressed', String(pressed));
            return node;
        };
        $('details').replaceChildren(el('div', {},
            el('h2', { text: 'Performance' }), el('p', { text: game.name }),
            el('div', { class: 'details-actions' },
                ...FRAME_LIMITS.map(([value, label]) => choice(value ? `At most ${label} fps` : 'No frame limit', value === fps, { fps: value })),
                choice('Measurements over the game', overlay, { overlay: !overlay }),
                button('Done', () => $('details').close()))));
    }

    /** Choose the collections of a game, or make a new one. */
    function showCollections(id) {
        const game = find(id);
        const toggle = async (name, member) => {
            await change('collection', { id, name, member });
            if ($('details').open) showCollections(id);
        };
        $('details').replaceChildren(el('div', {},
            el('h2', { text: 'Collections' }), el('p', { text: game.name }),
            el('div', { class: 'details-actions' },
                ...collectionNames(state.games).map((name) => {
                    const member = game.collections.includes(name);
                    const node = button(name, () => toggle(name, !member), 'k-btn member');
                    node.setAttribute('aria-pressed', String(member));
                    return node;
                }),
                button('New collection', async () => {
                    const name = await window.couchlaneAsk({ title: 'Name of the collection', input: '', action: 'Create' });
                    if (name) toggle(name, true);
                }),
                button('Done', () => $('details').close(), 'k-btn primary'))));
    }

    // --- Captures ------------------------------------------------------------------------

    async function openCaptures() {
        let captures = [];
        await attempt(async () => { captures = (await api('GET', '/api/captures')).captures; });
        const box = $('captures');
        if (!captures.length) {
            box.replaceChildren(el('p', { class: 'empty', text: 'No capture yet. Take a screenshot or record a video in the menu while you play: both are made on the server, in full quality.' }));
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
            const image = el('img', { alt: `Capture of ${nameOf(capture.app)}`, 'data-path': `/api/captures/file?name=${encodeURIComponent(capture.name)}${capture.video ? '&poster=1' : ''}` });
            loader.observe(image);
            return el('figure', { class: capture.video ? 'video' : '' }, image, el('figcaption', {},
                el('span', {}, el('b', { text: capture.app === 'screen' ? 'Home screen' : nameOf(capture.app) }), el('i', { text: day(capture.when) })),
                capture.video && host.watch && button('Watch', () => attempt(() => host.watch(capture.name))),
                button('Download', () => attempt(async () => { const saved = await host.downloadCapture(capture.name); if (saved) toast(saved); })),
                button('Delete', async () => {
                    if (!await window.couchlaneAsk({ title: 'Delete this capture?', text: 'It will be deleted for good.', action: 'Delete', danger: true })) return;
                    if (await attempt(() => api('POST', '/api/captures/delete', { name: capture.name }))) openCaptures();
                }, 'k-btn danger')));
        }));
    }

    // --- Files -----------------------------------------------------------------------------

    let files;
    function openFiles() {
        files ??= new window.RomManager($('roms'), {
            api,
            sendChunk: host.sendChunk,
            download: host.downloadFile,
        });
        files.open();
    }

    // --- Settings ----------------------------------------------------------------------------

    function bindSettings() {
        for (const [id, read] of [['idle_minutes', (n) => Number(n.value)], ['pause', (n) => n.checked], ['backup', (n) => n.checked], ['replay', (n) => n.checked]]) {
            $(id).addEventListener('change', () => attempt(() => api('POST', '/api/settings', { [id]: read($(id)) })));
        }
        $('backupNow').addEventListener('click', async () => {
            if (await attempt(() => api('POST', '/api/saves/backup', {}))) drawSaves();
        });
        $('saveGame').addEventListener('change', drawVersions);
        $('saveRestore').addEventListener('click', restore);
    }

    function openSettings() {
        host.onSettings?.();
        attempt(async () => {
            const values = await api('GET', '/api/settings');
            $('idle_minutes').value = String(values.idle_minutes);
            $('pause').checked = values.pause;
            $('backup').checked = values.backup;
            $('replay').checked = values.replay;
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
        if (!id || !await window.couchlaneAsk({ title: `Restore ${game}?`, action: 'Restore', text: 'The current save is backed up first.' })) return;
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
    let closed = false;
    async function poll() {
        clearTimeout(timer);
        if (closed || root.hidden) return;
        if (!document.hidden) {
            const before = running();
            await refreshSession();
            ticks += 1;
            const installing = state.games.some((g) => g.progress !== null && g.progress !== undefined);
            if (before !== running() || ticks % (installing ? 1 : 4) === 0) await refreshLibrary().catch(() => {});
        }
        clearTimeout(timer);
        if (!closed) timer = setTimeout(poll, 4000);
    }
    const whenShown = () => { if (!document.hidden) poll(); };

    async function open(message = '') {
        closed = false;
        document.addEventListener('visibilitychange', whenShown);
        $('lobbyError').textContent = message;
        show(view);
        readSystem().catch((error) => { if (!error.handled) $('lobbyError').textContent = error.message; });
        try {
            state.apps = (await api('GET', '/api/launchers')).items;
            drawApps();
            await refreshSession();
            await refreshLibrary();
        } catch { /* The error is already shown. */ }
        clearTimeout(timer);
        if (!closed) timer = setTimeout(poll, 4000);
    }

    /** Stop asking the server for news. */
    function close() {
        closed = true;
        document.removeEventListener('visibilitychange', whenShown);
        clearTimeout(timer);
        clearTimeout(savesTimer);
    }

    const library = new GameLibrary($('games'), { picture, onPlay: showDetails, onOptions: showDetails, onAdd: () => showAdded((added) => added.open()) });
    $('tabs').append(...Object.keys(VIEWS).map((name) => button(name, () => show(name), '')));
    $('connect').addEventListener('click', () => {
        const app = running();
        if (app || !latest()) host.connect(find(app));
        else play(latest());
    });
    $('home').addEventListener('click', () => host.connect(null, () => api('POST', '/api/session', { action: 'hub' })));
    $('invite').addEventListener('click', () => showInvitation(host));
    $('closeApp').addEventListener('click', closeApp);
    bindSettings();
    if (host.deviceSettings) $('settings').prepend(host.deviceSettings);

    return { state, find, nameOf, running, refreshSession, open, close, uploading: () => Boolean(files?.upload || addedPanel?.uploading()) };
}
