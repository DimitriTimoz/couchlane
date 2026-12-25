/* What opens over the screens: options of a game, the quick menu and the opening screen. */

import { collectionNames, FRAME_LIMITS, storeName } from '/shared/library.js';
import { manageGame } from './added.js';
import { api, artwork, picture } from './api.js';
import { close, focusFirst, isOpen, open } from './navigation.js';
import { collect, find, isGame, isRunning, nameOf, play, running, send, setSession, state, stop, toggleFavorite, toggleHidden, tune } from './state.js';
import { $, ago, button, bytes, clock, el, icon, notify, played, sound } from './ui.js';
import { volumeSlider } from './settings.js';

/** Where a game comes from, and how much it was played. */
export function facts(item) {
    if (item.moment) return ['A moment', 'your own progress stays as it is'];
    if (!isGame(item)) return [item.tag, played(item.seconds || 0), item.last_played && `last used ${ago(item.last_played)}`].filter(Boolean);
    return [storeName(item.store), played(item.seconds), item.last_played ? `last played ${ago(item.last_played)}` : 'not played yet',
        item.size ? bytes(item.size) : ''].filter(Boolean);
}

// --- Options of a game ------------------------------------------------------------

export const options = { name: 'options', root: $('options'), back: hideOptions, command: (name) => name === 'options' && (hideOptions(), true) };

export function showOptions(item) {
    if (!item || isOpen(options)) return;
    const act = (action) => () => { hideOptions(); action(); };
    const active = isRunning(item);
    const sheet = options.root.firstElementChild;
    const launcher = isGame(item) && find(item.launcher);
    const cover = el('div', { class: 'sheet-cover' });
    if (isGame(item) && item.cover) picture(artwork(item.game || item.id, 'cover')).then((url) => cover.append(el('img', { src: url, alt: '' }))).catch(() => {});
    else if (item.icon) cover.append(icon(item.icon));
    sheet.replaceChildren(cover, el('h2', { text: item.name }), el('p', { text: facts(item).join(', ') }),
        el('div', { class: 'sheet-list' },
            button(active ? 'Resume' : item.setup ? 'Run its installer' : 'Play', act(() => play(item)), { class: 'k-btn primary', 'data-first': true }),
            !active && item.resumes && button('Start from the beginning', act(() => play(item, true))),
            active && !item.moment && button('Restart', act(() => play(item, true))),
            active && button('Close', act(stop)),
            !item.moment && button(item.favorite ? 'Remove from favorites' : 'Add to favorites', act(() => toggleFavorite(item))),
            isGame(item) && !item.moment && button('Collections', () => showCollections(item.id)),
            item.performance && button('Performance', () => showPerformance(item.id)),
            isGame(item) && !item.moment && button(item.hidden ? 'Show in the library' : 'Hide from the library', act(() => toggleHidden(item))),
            !item.moment && item.store === 'own' && item.progress === null && button('Program and files', act(() => manageGame(item))),
            launcher && button(`Open ${launcher.name}`, act(() => play(launcher)))));
    options.root.hidden = false;
    sound('page');
    open(options);
    focusFirst(sheet);
}

/** Choose the collections of a game, or make a new one. */
function showCollections(id, focused) {
    const item = find(id);
    const sheet = options.root.firstElementChild;
    const toggle = async (name, member) => {
        await collect(item, name, member);
        if (isOpen(options)) showCollections(id, name);
    };
    const names = collectionNames(state.games);
    sheet.replaceChildren(el('h2', { text: 'Collections' }), el('p', { text: item.name }),
        el('div', { class: 'sheet-list' },
            ...names.map((name) => {
                const member = item.collections.includes(name);
                return button(name, () => toggle(name, !member), { class: 'k-btn member', 'aria-pressed': String(member), 'data-first': name === focused });
            }),
            button('New collection', async () => {
                const name = await window.couchlaneType({ title: 'Name of the collection', action: 'Create' });
                if (name?.trim()) toggle(name.trim(), true);
            }, { 'data-first': !names.includes(focused) }),
            button('Done', hideOptions)));
    focusFirst(sheet);
}

/** The frame limit, and the measurements over the game. ``done`` draws them again. */
function performanceControls(id, { fps, overlay }, done) {
    const set = async (values) => { await tune(id, values); done(); };
    return [
        el('h3', { text: 'Frame limit, in frames per second' }),
        el('div', { class: 'keys', 'data-row': true }, ...FRAME_LIMITS.map(([value, label]) => button(
            label, () => set({ fps: value }), { class: 'k-btn limit', 'aria-pressed': String(value === fps) }))),
        button(overlay ? 'Hide the measurements' : 'Show the measurements over the game', () => set({ overlay: !overlay }),
            { 'aria-pressed': String(overlay) }),
    ];
}

function showPerformance(id) {
    const item = find(id);
    const sheet = options.root.firstElementChild;
    const at = [...sheet.querySelectorAll('.performance button')].indexOf(document.activeElement);
    sheet.replaceChildren(el('h2', { text: 'Performance' }), el('p', { text: item.name }),
        el('div', { class: 'sheet-list performance' },
            ...performanceControls(id, item.performance, () => { if (isOpen(options)) showPerformance(id); }),
            el('p', { class: 'hint', text: 'A limit that the game always reaches feels smoother than a higher one that it misses. For Windows games and others that use Vulkan.' }),
            button('Done', hideOptions)));
    if (at >= 0) sheet.querySelectorAll('.performance button')[at].focus();
    else focusFirst(sheet);
}

function hideOptions() {
    options.root.hidden = true;
    close(options);
}

$('options').addEventListener('click', (event) => { if (event.target === $('options') && isOpen(options)) hideOptions(); });

// --- Quick menu, over the picture of the game ---------------------------------------------

export const menu = { name: 'menu', root: $('menu'), back: () => (part ? show(null) : send('resume')), command: (name) => name === 'start' && (send('resume'), true) };
const KEYS = [['Esc', ['escape']], ['Enter', ['enter']], ['Tab', ['tab']], ['Alt+Enter', ['alt', 'enter']], ['F11', ['f11']]];
let drawnFor = '';

async function run(action, done) {
    try {
        await action();
        if (done) notify(done, 'done');
    } catch (error) {
        notify(error.message);
    }
}

async function type() {
    const text = await window.couchlaneType({ title: `Type in ${nameOf(running())}`, action: 'Send' });
    if (text) run(() => api('POST', '/api/text', { text }));
}

async function record(enabled) {
    if (await send('record', { enabled }) && !enabled) notify('The video will be in Moments shortly', 'done');
}

/** The rarer parts of the menu open over it, so that everything fits on the screen. */
let part = null;
function show(name) {
    part = name;
    drawnFor = '';
    drawMenu();
    focusFirst(menu.root);
}

function controlsPart(mouse) {
    return [
        button('Type text', type, { 'data-first': true }),
        button(mouse ? 'Stop using the controller as a mouse' : 'Use the controller as a mouse', () => send('mouse', { enabled: !mouse })),
        el('p', { class: 'hint', text: 'The left stick moves the pointer and the right one scrolls. A clicks, X right-clicks, B is Esc, Y is Enter.' }),
        el('h3', { text: 'Press a key' }),
        el('div', { class: 'keys', 'data-row': true }, ...KEYS.map(([label, keys]) => button(label, () => run(() => api('POST', '/api/keys', { keys }))))),
    ];
}

function drawMenu() {
    const { app, windows = [], seconds, preview, paused, mouse, video = {}, performance, guests, moment = {} } = state.session;
    const item = find(app) || { id: app, name: app };
    const signature = JSON.stringify([app, windows, preview, paused, mouse, video.recording, video.replay > 0, video.saving, performance, guests, moment.available, moment.saving]);
    if (signature === drawnFor) return;
    drawnFor = signature;
    const panel = menu.root.lastElementChild;
    const at = [...panel.querySelectorAll('button, input')].indexOf(document.activeElement);
    const volume = state.settings.volume !== null && state.settings.volume !== undefined;
    const head = [el('h2', { text: item.name }), el('p', { text: [item.moment ? 'A moment, your own progress stays as it is' : `This session: ${clock(seconds)}`, paused && 'paused', video.recording && 'recording'].filter(Boolean).join(', ') })];
    if (part && (part !== 'performance' || performance)) {
        panel.replaceChildren(...head,
            ...(part === 'controls' ? controlsPart(mouse) : performanceControls(app, performance, async () => setSession(await api('GET', '/api/session')))),
            el('div', { class: 'quick-group end' }, button('Back', () => show(null))));
    } else {
        panel.replaceChildren(...[...head,
            button('Resume', () => send('resume'), { class: 'k-btn primary', 'data-first': true }),
            moment.available && button(moment.saving ? 'Keeping this moment' : 'Save this moment', () => { if (!moment.saving) run(() => api('POST', '/api/moments', {})); }),
            el('div', { class: 'row3', 'data-row': true },
                button('Screenshot', () => run(() => api('POST', '/api/captures', {}), 'The screenshot is in Moments')),
                button(video.recording ? 'Stop recording' : 'Record', () => record(!video.recording)),
                !moment.available && !video.recording && video.replay > 0 && button('Last minute', () => run(() => api('POST', '/api/session', { action: 'save-replay' }), 'The last minute will be in Moments shortly'))),
            windows.length > 1 && el('div', { class: 'windows' }, el('h3', { text: 'Windows' }), ...windows.map((w) => button(
                w.title || 'Untitled window', () => send('resume', { window: w.id }), { class: `k-btn window${w.active ? ' active' : ''}` }))),
            mouse ? button('Stop using the controller as a mouse', () => send('mouse', { enabled: false })) : null,
            button('Text, mouse and keys', () => show('controls')),
            performance && button('Performance', () => show('performance')),
            volume && el('h3', { text: 'Volume' }), volume && volumeSlider(state.settings.volume),
            el('div', { class: 'quick-group end' },
                Number.isInteger(guests) && !moment.playing?.friend && button(guests ? `End the invitation, ${guests} ${guests > 1 ? 'friends play' : 'friend plays'} along` : 'End the invitation',
                    () => run(async () => { await api('POST', '/api/guests', { active: false }); setSession(await api('GET', '/api/session')); }, 'The invitation has ended')),
                button('Go to the home screen', () => send('hub')),
                button(`Close ${item.name}`, stop, { class: 'k-btn danger' }))].filter(Boolean));
    }
    const box = $('menuPicture');
    box.style.backgroundImage = '';
    if (preview) picture(`/api/session/preview?at=${preview}`).then((url) => { box.style.backgroundImage = `url("${url}")`; }).catch(() => {});
    if (isOpen(menu)) {
        const nodes = panel.querySelectorAll('button, input');
        if (at >= 0) nodes[Math.min(at, nodes.length - 1)].focus();
    }
}

/** Follow what the server says about the quick menu. */
export function syncMenu() {
    const wanted = Boolean(state.session.menu && state.session.view === 'hub' && running());
    if (wanted && !isOpen(menu)) part = null;
    if (wanted) drawMenu();
    if (wanted && !isOpen(menu)) {
        api('GET', '/api/settings').then((settings) => Object.assign(state.settings, settings)).catch(() => {});
        menu.root.hidden = false;
        open(menu);
        focusFirst(menu.root);
        sound('page');
    } else if (!wanted && isOpen(menu)) {
        menu.root.hidden = true;
        drawnFor = '';
        close(menu);
    }
}

// --- Opening ------------------------------------------------------------------------

export const launch = { name: 'launch', root: $('launch'), back: cancel };

function cancel() {
    if (!state.launching) return;
    state.launching = null;
    syncLaunch();
    send('stop');
}

let shownArt = null;
export function syncLaunch() {
    const item = find(state.launching);
    launch.root.hidden = !item;
    if (!item) {
        shownArt = null;
        close(launch);
        return;
    }
    const { app, seconds, state: status } = state.session;
    $('launchTitle').textContent = item.name;
    $('launchText').textContent = app && app !== item.id && status === 'stopping' ? `Closing ${nameOf(app)}`
        : app === item.id && seconds > 45 ? 'Still starting. The first start of a game installs what it needs, which can take several minutes.'
            : app === item.id && seconds > 15 ? 'This takes a little longer than usual' : 'Starting';
    if (shownArt !== item.id) {
        shownArt = item.id;
        const art = $('launchArt');
        art.replaceChildren(...(isGame(item) ? [] : [icon(item.icon)]));
        if (isGame(item) && item.cover) picture(artwork(item.game || item.id, 'cover')).then((url) => { if (shownArt === item.id) art.replaceChildren(el('img', { src: url, alt: '' })); }).catch(() => {});
    }
    if (!isOpen(launch)) {
        open(launch);
        $('launchCancel').focus();
    }
}

$('launchCancel').addEventListener('click', cancel);
