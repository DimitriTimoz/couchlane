/*
 * The on-screen menu of the server. It is shown in the stream, and driven with a
 * controller, a keyboard or a mouse. The session manager starts and stops applications;
 * this page only asks for it and shows the state it reports.
 */
(function () {
    'use strict';

    const $ = (id) => document.getElementById(id);
    const TOKEN_KEY = 'kyber-kiosk';

    // The browser is started with the token in the address, which is removed at once.
    const fromAddress = new URLSearchParams(location.hash.slice(1)).get('kiosk');
    if (fromAddress) {
        sessionStorage.setItem(TOKEN_KEY, fromAddress);
        history.replaceState(null, '', location.pathname);
    }
    const token = sessionStorage.getItem(TOKEN_KEY);

    const state = {
        categories: [], items: [], shown: [], category: 0, index: 0,
        session: { state: 'idle', view: 'hub', app: null },
        launching: null, asking: false, usesPad: false, error: null,
    };

    // --- Server ---------------------------------------------------------

    async function api(method, path, body, options = {}) {
        let response;
        try {
            response = await fetch(path, {
                method, cache: 'no-store', ...options,
                headers: { Authorization: `Kiosk ${token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
                body: body ? JSON.stringify(body) : options.body,
            });
        } catch {
            throw new Error('The server is not responding');
        }
        const answer = await response.json().catch(() => ({}));
        if (!response.ok) {
            const error = new Error(answer.error || `The server answered ${response.status}`);
            error.refused = response.status < 500 && response.status !== 429;
            error.code = response.status;
            throw error;
        }
        return answer;
    }

    function block(title, text) {
        $('blockedTitle').textContent = title;
        $('blockedText').textContent = text;
        $('blocked').hidden = false;
    }

    let noticeTimer;
    function notify(text) {
        $('notice').textContent = text;
        $('notice').hidden = false;
        clearTimeout(noticeTimer);
        noticeTimer = setTimeout(() => { $('notice').hidden = true; }, 7000);
        sound(220, 0.12);
    }

    // --- Sound ------------------------------------------------------------

    let audio;
    function sound(frequency, seconds = 0.045) {
        try {
            audio ??= new AudioContext();
            if (audio.state === 'suspended') audio.resume();
            const oscillator = audio.createOscillator();
            const gain = audio.createGain();
            const now = audio.currentTime;
            oscillator.frequency.value = frequency;
            gain.gain.setValueAtTime(0.05, now);
            gain.gain.exponentialRampToValueAtTime(0.0001, now + seconds);
            oscillator.connect(gain).connect(audio.destination);
            oscillator.start(now);
            oscillator.stop(now + seconds);
        } catch { /* The menu works without sound. */ }
    }

    // --- Drawing ------------------------------------------------------------

    const iconPath = (item) => window.HUB_ICONS[item.icon] || window.HUB_ICONS.gamepad;
    const color = (item) => (/^#[0-9a-f]{6}$/i.test(item.color || '') ? item.color : '#94a3b8');
    const nameOf = (id) => state.items.find((item) => item.id === id)?.name || id;
    const isRunning = (item) => item && state.session.app === item.id && state.session.state !== 'idle';
    const selected = () => state.shown[state.index];

    function drawTabs() {
        $('tabs').replaceChildren(...state.categories.map((category, i) => {
            const tab = document.createElement('button');
            tab.type = 'button';
            tab.tabIndex = -1;
            tab.textContent = category.name;
            tab.setAttribute('aria-pressed', String(i === state.category));
            tab.addEventListener('click', () => selectCategory(i));
            return tab;
        }));
    }

    function drawCards() {
        const id = state.categories[state.category]?.id;
        state.shown = state.items.filter((item) => id === 'all' || item.category === id);
        $('carousel').replaceChildren(...state.shown.map((item, i) => {
            const card = document.createElement('button');
            card.type = 'button';
            card.tabIndex = -1;
            card.className = `card${item.installed ? '' : ' missing'}`;
            card.setAttribute('role', 'option');
            card.style.setProperty('--color', color(item));
            const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
            svg.setAttribute('viewBox', '0 0 24 24');
            const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
            path.setAttribute('d', iconPath(item));
            svg.append(path);
            const name = document.createElement('span');
            name.className = 'name';
            const label = document.createElement('span');
            label.textContent = item.name;
            const status = document.createElement('span');
            status.className = 'state';
            name.append(label, status);
            card.append(svg, name);
            card.addEventListener('click', () => (i === state.index ? play() : select(i)));
            return card;
        }));
    }

    function place() {
        [...$('carousel').children].forEach((card, i) => {
            const d = i - state.index;
            const far = Math.min(Math.abs(d), 4);
            const side = Math.sign(d);
            card.style.transform = d === 0 ? 'translateZ(60px)'
                : `translateX(${side * (18 + far * 92)}%) translateY(${far * 3}%) rotateY(${side * -22}deg) scale(${1 - far * 0.07})`;
            card.style.opacity = far > 3 ? 0 : 1 - far * 0.24;
            card.style.zIndex = 10 - far;
            card.setAttribute('aria-selected', String(d === 0));
        });
    }

    let glow = 'glowA';
    function drawSelection() {
        const item = selected();
        if (!item) return;
        document.body.style.setProperty('--accent', color(item));
        const next = glow === 'glowA' ? 'glowB' : 'glowA';
        $(next).style.setProperty('--glow', color(item));
        $(next).classList.add('on');
        $(glow).classList.remove('on');
        glow = next;
        $('emblem').firstElementChild.setAttribute('d', iconPath(item));
        $('tag').textContent = item.tag || '';
        $('title').textContent = item.name;
        $('desc').textContent = item.desc || '';
        place();
        drawActions();
    }

    function hint(key, pad, text) {
        const node = document.createElement('span');
        const cap = document.createElement('kbd');
        cap.textContent = state.usesPad ? pad : key;
        node.append(cap, text);
        return node;
    }

    function drawActions() {
        const item = selected();
        if (!item) return;
        const running = isRunning(item);
        const label = !item.installed ? 'Not installed' : running ? 'Resume' : item.id === 'rom-manager' ? 'Open' : 'Play';
        const text = item.category === 'system' && label === 'Play' ? 'Open' : label;
        $('play').hidden = false;
        $('play').textContent = text;
        $('play').disabled = !item.installed;
        const app = state.session.app;
        $('closeApp').hidden = !app;
        if (app) $('closeApp').textContent = state.session.state === 'stopping' ? `Closing ${nameOf(app)}` : `Close ${nameOf(app)}`;
        [...$('carousel').children].forEach((card, i) => {
            const it = state.shown[i];
            card.querySelector('.state').textContent = !it.installed ? 'Not installed' : isRunning(it) ? 'Running' : '';
        });
        const hints = [hint('\u2190 \u2192', '\u25C0 \u25B6', 'Choose'), hint('Tab', 'LB RB', 'Category')];
        if (app) hints.push(hint('Del', 'X', `Close ${nameOf(app)}`));
        if (item.installed) hints.push(hint('Enter', 'A', text));
        $('hints').replaceChildren(...hints);
    }

    // --- Actions ----------------------------------------------------------

    function select(index, quiet = false) {
        const count = state.shown.length;
        if (!count) return;
        state.index = (index + count) % count;
        if (!quiet) sound(620);
        drawSelection();
    }

    function selectCategory(index) {
        const count = state.categories.length;
        state.category = (index + count) % count;
        sound(420, 0.07);
        drawTabs();
        drawCards();
        select(0, true);
    }

    async function ask(options) {
        state.asking = true;
        try {
            return await window.kyberAsk(options);
        } finally {
            state.asking = false;
        }
    }

    async function play() {
        const item = selected();
        if (!item || state.launching || state.asking) return;
        if (!item.installed) return notify(`${item.name} is not installed on this server.`);
        if (item.id === 'rom-manager') return openLibrary();
        const app = state.session.app;
        if (app && app !== item.id && !await ask({
            title: `Close ${nameOf(app)}?`, action: `Close and open ${item.name}`, danger: true,
            text: `${nameOf(app)} is running. Only one application runs at a time, and progress that is not saved will be lost.`,
        })) return;
        sound(880, 0.25);
        state.launching = item.id;
        state.error = state.session.error;
        drawLaunch('');
        try {
            show(await api('POST', '/api/session', { action: 'launch', app: item.id }));
        } catch (error) {
            state.launching = null;
            drawLaunch();
            notify(error.message);
        }
    }

    async function send(action) {
        try {
            show(await api('POST', '/api/session', { action }));
        } catch (error) {
            notify(error.message);
        }
    }

    async function closeApp() {
        const app = state.session.app;
        if (!app || state.asking) return;
        if (await ask({
            title: `Close ${nameOf(app)}?`, text: 'Progress that is not saved will be lost.',
            action: 'Close', danger: true,
        })) send('stop');
    }

    function drawLaunch(text) {
        const item = state.items.find((i) => i.id === state.launching);
        $('launch').hidden = !item;
        if (!item) return;
        $('launchIcon').setAttribute('d', iconPath(item));
        $('launchTitle').textContent = `Opening ${item.name}`;
        $('launchText').textContent = text;
    }

    function cancelLaunch() {
        if (!state.launching) return;
        state.launching = null;
        drawLaunch();
        send('stop');
    }

    /** Apply a status answer from the server. */
    function show(session) {
        const before = JSON.stringify([state.session.state, state.session.app]);
        state.session = session;
        if (state.launching) {
            if (session.state === 'running' && session.app === state.launching) state.launching = null;
            else if (session.state === 'idle' && !session.next) state.launching = null;
            const waiting = session.app && session.app !== state.launching ? `Closing ${nameOf(session.app)}`
                : session.seconds > 20 ? 'This takes longer than usual. The first start downloads updates.' : '';
            drawLaunch(waiting);
        }
        if (session.error && session.error !== state.error) notify(session.error);
        state.error = session.error;
        if (before !== JSON.stringify([session.state, session.app])) drawActions();
    }

    // --- ROM library --------------------------------------------------------

    let library;
    function openLibrary() {
        // Files are uploaded from a client: this browser only sees the disk of the server.
        library ??= new window.RomManager($('roms'), { api, uploads: false });
        $('library').hidden = false;
        library.open();
        $('libraryClose').focus();
    }

    function closeLibrary() {
        $('library').hidden = true;
        document.activeElement?.blur();
    }

    // --- Input ----------------------------------------------------------------

    function focusables() {
        const root = document.querySelector('dialog[open]') || (!$('library').hidden && $('library'));
        return root ? [...root.querySelectorAll('button, input')].filter((n) => !n.disabled && n.offsetParent) : [];
    }

    function moveFocus(step) {
        const nodes = focusables();
        const at = nodes.indexOf(document.activeElement);
        const next = nodes[at < 0 ? 0 : Math.max(0, Math.min(nodes.length - 1, at + step))];
        next?.focus();
        next?.scrollIntoView({ block: 'nearest' });
        sound(620);
    }

    /** Up and down follow the rows of the screen instead of the order of the page. */
    function moveFocusRow(direction) {
        const nodes = focusables();
        const current = document.activeElement?.getBoundingClientRect();
        if (!current || !nodes.includes(document.activeElement)) return moveFocus(0);
        const next = nodes.map((node) => ({ node, box: node.getBoundingClientRect() }))
            .filter(({ box }) => (direction > 0 ? box.top >= current.bottom - 4 : box.bottom <= current.top + 4))
            .map((entry) => ({ ...entry, far: Math.abs(entry.box.top - current.top) * 3 + Math.abs(entry.box.left - current.left) }))
            .sort((a, b) => a.far - b.far)[0];
        next?.node.focus();
        next?.node.scrollIntoView({ block: 'nearest' });
        sound(620);
    }

    function back() {
        const dialog = document.querySelector('dialog[open]');
        if (dialog) dialog.close();
        else if (state.launching) cancelLaunch();
        else if (!$('library').hidden) closeLibrary();
    }

    /** The same actions for the keyboard and the controller. */
    function command(name) {
        if (!$('blocked').hidden) return;
        const inPanel = state.asking || document.querySelector('dialog[open]') || !$('library').hidden;
        if (name === 'back') return back();
        if (state.launching) {
            if (name === 'accept') cancelLaunch();
            return;
        }
        if (inPanel) {
            if (name === 'left') moveFocus(-1);
            else if (name === 'right') moveFocus(1);
            else if (name === 'up') moveFocusRow(-1);
            else if (name === 'down') moveFocusRow(1);
            else if (name === 'accept') document.activeElement?.click();
            return;
        }
        if (name === 'left') select(state.index - 1);
        else if (name === 'right') select(state.index + 1);
        else if (name === 'previous') selectCategory(state.category - 1);
        else if (name === 'next') selectCategory(state.category + 1);
        else if (name === 'accept') play();
        else if (name === 'close') closeApp();
    }

    function usePad(value) {
        if (state.usesPad === value) return;
        state.usesPad = value;
        drawActions();
    }

    const KEYS = {
        ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down',
        Enter: 'accept', Escape: 'back', Delete: 'close', PageUp: 'previous', PageDown: 'next',
    };

    document.addEventListener('keydown', (event) => {
        usePad(false);
        let name = KEYS[event.key];
        const inPanel = document.querySelector('dialog[open]') || !$('library').hidden;
        if (event.key === 'Tab' && !inPanel) name = event.shiftKey ? 'previous' : 'next';
        if (!name || (event.repeat && name !== 'left' && name !== 'right')) return;
        const typing = event.target.matches?.('input');
        // Native controls already handle these.
        if (inPanel && (name === 'accept' || (typing && !['ArrowUp', 'ArrowDown', 'Escape'].includes(event.key)))) return;
        event.preventDefault();
        command(name);
    });

    let wheelAt = 0;
    $('carousel').addEventListener('wheel', (event) => {
        if (performance.now() - wheelAt < 130) return;
        wheelAt = performance.now();
        command((event.deltaY || event.deltaX) > 0 ? 'right' : 'left');
    }, { passive: true });

    const BUTTONS = { 0: 'accept', 1: 'back', 2: 'close', 4: 'previous', 5: 'next', 12: 'up', 13: 'down', 14: 'left', 15: 'right' };
    const REPEATED = new Set(['left', 'right', 'up', 'down']);
    let held = new Map();
    // The button that closed the game must not act here too.
    let armed = false;

    function readPads() {
        const pressed = new Set();
        for (const pad of navigator.getGamepads()) {
            if (!pad?.connected) continue;
            pad.buttons.forEach((button, i) => { if (button.pressed && BUTTONS[i]) pressed.add(BUTTONS[i]); });
            const [x = 0, y = 0] = pad.axes;
            if (Math.max(Math.abs(x), Math.abs(y)) > 0.6) {
                pressed.add(Math.abs(x) > Math.abs(y) ? (x > 0 ? 'right' : 'left') : (y > 0 ? 'down' : 'up'));
            }
        }
        const now = performance.now();
        if (document.hidden || state.session.view === 'app' || !armed) {
            armed = !document.hidden && state.session.view !== 'app' && pressed.size === 0;
            held.clear();
            return;
        }
        if (pressed.size) usePad(true);
        for (const name of pressed) {
            const until = held.get(name);
            if (until === undefined || (REPEATED.has(name) && now > until)) {
                held.set(name, now + (until === undefined ? 380 : 120));
                command(name);
            }
        }
        held = new Map([...held].filter(([name]) => pressed.has(name)));
    }

    // --- Loop -------------------------------------------------------------------

    let hadPad = false;
    function frame() {
        // Reading controllers is cheap, but only needed while the menu is on screen.
        if (hadPad ||= navigator.getGamepads().some(Boolean)) readPads();
        requestAnimationFrame(frame);
    }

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

    let failures = 0;
    async function poll() {
        try {
            if (!document.hidden) {
                show(await api('GET', '/api/session'));
                failures = 0;
                $('blocked').hidden = true;
            }
        } catch (error) {
            failures += 1;
            if (error.code === 401) return denied();
            if (failures === 5) block('Reconnecting', 'The control service is restarting. This page continues by itself.');
        }
        return setTimeout(poll, state.launching ? 500 : 1500);
    }

    function denied() {
        block('This is the menu of the server', `It is part of the stream. To play, open the web client: https://${location.hostname}:8080/webclient/`);
    }

    function tick() {
        $('clock').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }

    function describeSystem() {
        api('GET', '/api/system').then((info) => {
            $('system').textContent = [info.gpu, info.resolution].filter(Boolean).join(', ');
        }).catch(() => {});
    }

    async function start() {
        tick();
        setInterval(tick, 5000);
        if (!token) return denied();
        for (;;) {
            try {
                const data = await api('GET', '/api/launchers');
                Object.assign(state, data);
                break;
            } catch (error) {
                if (error.code === 401) return denied();
                block('Starting', 'Waiting for the control service.');
                await new Promise((resolve) => setTimeout(resolve, 1000));
            }
        }
        $('blocked').hidden = true;
        drawTabs();
        drawCards();
        select(0, true);
        poll();
        describeSystem();
        // The resolution follows the client.
        let resized;
        window.addEventListener('resize', () => {
            clearTimeout(resized);
            resized = setTimeout(describeSystem, 1000);
        });
        requestAnimationFrame(frame);
        setTimeout(measure, 1500);
    }

    $('play').addEventListener('click', play);
    $('closeApp').addEventListener('click', closeApp);
    $('launchCancel').addEventListener('click', cancelLaunch);
    $('libraryClose').addEventListener('click', closeLibrary);
    start();
})();
