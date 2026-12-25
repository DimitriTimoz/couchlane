/*
 * The on-screen menu of the server. It is shown in the stream, and driven with a
 * controller, a keyboard or a mouse. The session manager starts and stops applications;
 * this page only asks for it and shows the state it reports.
 */

import { addGame } from './added.js';
import { api, artwork, picture, token } from './api.js';
import { Games } from './games.js';
import { Home } from './home.js';
import { Moments } from './moments.js';
import { buttonLabel, close, current, focus, open, start as startNavigation, usesPad, whenDeviceChanges } from './navigation.js';
import { facts, launch, menu, showOptions, syncLaunch, syncMenu } from './panels.js';
import { changed, isGame, isRunning, nameOf, refreshLibrary, running, setSession, state, stop, watch } from './state.js';
import { Settings } from './settings.js';
import { $, bytes, el, sound, sounds } from './ui.js';

// --- Background and details of the selected game ------------------------------------------

const layers = [...document.querySelectorAll('.art i')];
let shownArt = '';
let artTimer;

function setArt(item) {
    const wanted = item.hero ? artwork(item.game || item.id, 'hero') : `color:${item.color || ''}`;
    if (wanted === shownArt) return;
    clearTimeout(artTimer);
    // While the player moves fast, only the last picture is worth loading.
    artTimer = setTimeout(async () => {
        const url = item.hero ? await picture(wanted).catch(() => null) : null;
        if (url) {
            const image = new Image();
            image.src = url;
            await image.decode().catch(() => {});
        }
        shownArt = wanted;
        const [shown, next] = layers[0].classList.contains('on') ? layers : [...layers].reverse();
        next.style.backgroundImage = url ? `url("${url}")` : '';
        next.style.setProperty('--tint', !url && /^#[0-9a-f]{6}$/i.test(item.color || '') ? item.color : 'transparent');
        next.classList.toggle('picture', Boolean(url));
        next.classList.add('on');
        shown.classList.remove('on');
    }, 140);
}

function show(item) {
    setArt(item);
    const box = screens[tab].root;
    const title = box.querySelector('h1');
    if (!title) return;
    title.textContent = item.name;
    title.classList.toggle('long', item.name.length > 22);
    box.querySelector('.meta').replaceChildren(...(item.id ? facts(item) : []).map((text) => el('span', { text })));
    const desc = box.querySelector('.desc');
    if (desc) desc.textContent = isRunning(item) ? 'It is running. Your game is where you left it.' : item.desc || '';
    drawHints();
}

// --- Screens ----------------------------------------------------------------------

class Roms {
    constructor() {
        this.name = 'Files';
        this.root = el('section', { class: 'files' });
        this.box = el('div', { id: 'roms' });
        this.root.append(this.box);
    }

    draw() {}

    async open() {
        // Files are uploaded from a client: this browser only sees the disk of the server.
        this.manager ??= new window.RomManager(this.box, { api, uploads: false });
        await this.manager.open();
        if (!this.root.hidden) focus(this.box.querySelector('[aria-current="true"]'), true);
    }

    leave() {}
    selected() { return null; }
}

const screens = [
    new Home({ show, openGames: () => select(1), openRoms: () => select(3) }),
    new Games({ show, showOptions, addGame }),
    new Moments(), new Roms(), new Settings(),
];
let tab = 0;

function select(index, quiet = false) {
    const count = screens.length;
    screens[tab].leave();
    tab = (index + count) % count;
    if (!quiet) sound('page');
    screens.forEach((screen, i) => { screen.root.hidden = i !== tab; });
    [...$('tabs').children].forEach((node, i) => node.setAttribute('aria-current', String(i === tab)));
    document.body.dataset.screen = screens[tab].name.toLowerCase();
    screens[tab].open();
    drawHints();
}

const page = {
    name: 'page',
    root: $('page'),
    back() { if (tab) select(0, true); },
    restore() { (screens[tab].restore || screens[tab].open).call(screens[tab]); },
    command(name) {
        if (screens[tab].command?.(name)) return true;
        const item = screens[tab].selected();
        if (name === 'previous') select(tab - 1);
        else if (name === 'next') select(tab + 1);
        else if (name === 'close') stop();
        else if (name === 'options' || name === 'start') showOptions(item);
        else if (name === 'search') { select(1); screens[1].search(); } else return false;
        return true;
    },
};

const blocked = { name: 'blocked', root: $('blocked') };
function block(title, text) {
    $('blockedTitle').textContent = title;
    $('blockedText').textContent = text;
    if ($('blocked').hidden) open(blocked);
    $('blocked').hidden = false;
}

function unblock() {
    if ($('blocked').hidden) return;
    $('blocked').hidden = true;
    close(blocked);
}

// --- Hints ------------------------------------------------------------------------------

function drawHints() {
    const item = screens[tab].selected();
    const hint = (key, pad, text) => el('span', {}, el('kbd', { text: buttonLabel(key, pad) }), text);
    const list = [hint('Tab', 'LB RB', 'Screens')];
    if (tab === 1) list.push(hint('PgUp PgDn', 'LT RT', 'Jump'), hint('/', 'View', 'Search'));
    if (running()) list.push(hint('Del', 'X', `Close ${nameOf(running())}`));
    if (item) list.push(hint('F2', 'Y', 'Options'), hint('Enter', 'A', isRunning(item) ? 'Resume' : isGame(item) ? 'Play' : 'Open'));
    $('hints').replaceChildren(...list);
}

document.addEventListener('focusin', drawHints);
document.addEventListener('contextmenu', (event) => {
    event.preventDefault();
    const node = event.target.closest('.row-items [data-id]');
    if (node && current() === page) { focus(node, true); showOptions(screens[tab].selected()); }
});

/** Typing anywhere on the games screen starts a search. */
document.addEventListener('keydown', (event) => {
    if (tab !== 1 || current() !== page || event.ctrlKey || event.metaKey || event.altKey || usesPad()) return;
    if (event.key.length !== 1 || !/[\p{L}\p{N}]/u.test(event.key) || event.target.matches('input')) return;
    event.preventDefault();
    screens[1].search(screens[1].library.query + event.key);
});

// --- Loop -------------------------------------------------------------------------------

/** Drop the animations when the machine draws the page slowly. */
function measure() {
    const times = [];
    let last = performance.now();
    const step = (now) => {
        times.push(now - last);
        last = now;
        if (document.hidden) return setTimeout(measure, 3000);
        if (times.length < 60) return requestAnimationFrame(step);
        const median = times.sort((a, b) => a - b)[30];
        document.body.classList.toggle('lite', median > 28);
        return undefined;
    };
    requestAnimationFrame(step);
}

watch((what) => {
    if (what === 'launch' || what === 'session') syncLaunch();
    if (what === 'session') {
        // A page left dark shows no old picture when it comes back.
        document.body.classList.toggle('away', state.session.view === 'app');
        syncMenu();
    }
    if (what !== 'launch') screens[tab].draw();
    if (what === 'library') drawCorner();
    drawHints();
});

function drawCorner() {
    const active = state.games.filter((g) => g.progress !== null && g.progress !== undefined);
    $('downloads').hidden = !active.length;
    if (active.length) $('downloads').textContent = active.length === 1 ? `Installing ${active[0].name}, ${Math.round(active[0].progress)}%` : `Installing ${active.length} games`;
    $('disk').textContent = state.disk ? `${bytes(state.disk.free)} free` : '';
    $('disk').classList.toggle('low', Boolean(state.disk) && state.disk.free < 20 * 1024 ** 3);
}

let failures = 0;
let timer;
let polling = false;
let libraryAt = 0;

async function poll() {
    clearTimeout(timer);
    if (polling) return;
    polling = true;
    try {
        if (!document.hidden) {
            const before = setSession(await api('GET', '/api/session'));
            const installing = state.games.some((g) => g.progress !== null && g.progress !== undefined);
            const ended = before.app && before.app !== state.session.app;
            if (ended || performance.now() - libraryAt > (installing ? 3000 : 12000)) {
                libraryAt = performance.now();
                await refreshLibrary();
            }
            failures = 0;
            unblock();
        }
    } catch (error) {
        failures += 1;
        if (error.code === 401) { denied(); return; }
        if (failures === 5) block('Reconnecting', 'The control service is restarting. This page continues by itself.');
    } finally {
        polling = false;
    }
    timer = setTimeout(poll, state.launching ? 400 : 1200);
}

function denied() {
    block('This is the menu of the server', `It is part of the stream. To play, open the web client: https://${location.hostname}:8080/webclient/`);
}

function tick() {
    $('clock').textContent = new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}

async function start() {
    tick();
    setInterval(tick, 5000);
    open(page);
    if (!token) { denied(); return; }
    for (;;) {
        try {
            const data = await api('GET', '/api/launchers');
            state.categories = data.categories;
            state.apps = data.items;
            Object.assign(state.settings, await api('GET', '/api/settings'));
            sounds.on = state.settings.sounds;
            await refreshLibrary();
            libraryAt = performance.now();
            break;
        } catch (error) {
            if (error.code === 401) { denied(); return; }
            block('Starting', 'Waiting for the control service.');
            await new Promise((resolve) => setTimeout(resolve, 1000));
        }
    }
    unblock();
    $('screens').append(...screens.map((screen) => screen.root));
    $('tabs').append(...screens.map((screen, i) => el('button', { type: 'button', text: screen.name, onclick: () => select(i) })));
    select(0, true);
    changed('library');
    whenDeviceChanges(drawHints);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
    poll();
    startNavigation(() => state.session.view !== 'app');
    setTimeout(measure, 1500);
}

start();
