// Browser tests of the hub and the web client. Needs Node 22 and a Chromium browser:
//   CHROME=/path/to/chrome node tests/ui.mjs [folder for screenshots]
import { spawn } from 'node:child_process';
import { mkdirSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import assert from 'node:assert/strict';

const chrome = process.env.CHROME || ['/usr/bin/google-chrome', '/usr/bin/chromium',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser'].find((path) => existsSync(path));
if (!chrome || !existsSync(chrome)) throw new Error('No Chromium browser found. Set CHROME to the path of one.');
const shots = process.argv[2];
if (shots) mkdirSync(shots, { recursive: true });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const server = spawn('python3', [join(import.meta.dirname, 'dev_server.py')], { stdio: ['ignore', 'pipe', 'inherit'] });
process.once('exit', () => server.kill());
const info = await new Promise((resolve, reject) => {
    server.stdout.once('data', (data) => resolve(JSON.parse(String(data).split('\n')[0])));
    server.once('exit', () => reject(new Error('The dev server stopped')));
});
const profile = mkdtempSync(join(tmpdir(), 'kyber-ui-'));
const browser = spawn(chrome, ['--headless=new', '--no-sandbox', '--no-first-run', '--window-size=1920,1080',
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });

async function connect() {
    const file = join(profile, 'DevToolsActivePort');
    // The first start of Chrome can take long on a busy machine.
    for (let i = 0; i < 600; i += 1) {
        const port = existsSync(file) && readFileSync(file, 'utf8').split('\n')[0];
        if (port) return `http://127.0.0.1:${port}`;
        if (browser.exitCode !== null) throw new Error(`The browser stopped with code ${browser.exitCode}`);
        await sleep(100);
    }
    browser.kill();
    throw new Error('The browser did not start within 60 seconds');
}
const devtools = await connect();

async function open(url, setup = '') {
    const target = await (await fetch(`${devtools}/json/new?about:blank`, { method: 'PUT' })).json();
    const socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve) => { socket.onopen = resolve; });
    let id = 0;
    const waiting = new Map();
    const errors = [];
    socket.onmessage = ({ data }) => {
        const message = JSON.parse(data);
        if (message.id) waiting.get(message.id)(message.result || message.error);
        else if (message.method === 'Runtime.exceptionThrown') errors.push(JSON.stringify(message.params.exceptionDetails).slice(0, 400));
        else if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') errors.push(`${message.params.entry.text} ${message.params.entry.url || ''}`);
    };
    const send = (method, params = {}) => new Promise((resolve) => {
        id += 1;
        waiting.set(id, resolve);
        socket.send(JSON.stringify({ id, method, params }));
    });
    const page = {
        errors, send,
        async eval(expression) {
            const { result, exceptionDetails } = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, userGesture: true });
            if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
            return result.value;
        },
        async until(expression, text = expression) {
            for (let i = 0; i < 60; i += 1) {
                // The page may still be loading.
                if (await page.eval(expression).catch(() => false)) return;
                await sleep(100);
            }
            throw new Error(`Timed out: ${text}`);
        },
        async key(key, code = key) {
            const keyCode = { Enter: 13, Escape: 27, ArrowLeft: 37, ArrowRight: 39, ArrowUp: 38, ArrowDown: 40, PageUp: 33, PageDown: 34, F2: 113, Tab: 9, Delete: 46, F10: 121 }[key] || 0;
            const event = { key, code, windowsVirtualKeyCode: keyCode, ...(key === 'Enter' ? { text: '\r' } : key.length === 1 ? { text: key } : {}) };
            await send('Input.dispatchKeyEvent', { type: 'keyDown', ...event });
            await send('Input.dispatchKeyEvent', { type: 'keyUp', ...event });
            await sleep(60);
        },
        async shot(name) {
            if (!shots) return;
            await sleep(700);
            writeFileSync(join(shots, `${name}.png`), Buffer.from((await send('Page.captureScreenshot')).data, 'base64'));
        },
    };
    for (const domain of ['Runtime', 'Page', 'Log']) await send(`${domain}.enable`);
    if (setup) await send('Page.addScriptToEvaluateOnNewDocument', { source: setup });
    await send('Page.navigate', { url });
    return page;
}

const PAD = `(() => {
    const pad = { index: 0, id: 'Test pad (Vendor: 045e)', connected: true, mapping: 'standard', axes: [0, 0, 0, 0],
        buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0, touched: false })), timestamp: 0 };
    navigator.getGamepads = () => [pad, null, null, null];
    window.press = async (i, ms = 60) => { pad.buttons[i].pressed = true; await new Promise((r) => setTimeout(r, ms)); pad.buttons[i].pressed = false; await new Promise((r) => setTimeout(r, 60)); };
})()`;

const tests = {
    async 'hub: choose, launch, quick menu and close'() {
        const page = await open(info.hub, PAD);
        const title = (screen) => page.eval(`document.querySelector(".${screen} h1").textContent`);
        await page.until('document.querySelector(".home h1")?.textContent');
        assert.equal(await page.eval('location.hash'), '', 'the token must leave the address');
        assert.ok(await page.eval('document.fonts.ready.then(() => document.fonts.check("16px Geist"))'));
        assert.equal(await title('home'), 'Alan Wake 2', 'the game played last comes first');
        await page.shot('hub-home');
        await page.key('ArrowRight');
        assert.equal(await title('home'), 'Baldur\'s Gate 3');
        await page.key('ArrowDown');
        await page.shot('hub-home-favorites');
        await page.key('ArrowDown');
        await page.until('document.querySelector(".home h1").textContent === "Steam"', 'the applications are below');
        await page.shot('hub-home-apps');
        await page.key('ArrowUp');
        await page.key('ArrowUp');
        assert.equal(await title('home'), 'Baldur\'s Gate 3', 'a row remembers its place');
        await page.key('Enter');
        await page.until('!document.querySelector("#launch").hidden');
        await page.shot('hub-launch');
        await page.until('document.querySelector("#launch").hidden', 'the opening screen closes');
        await page.until('document.querySelector(".now b")?.textContent.startsWith("Baldur")', 'the running game comes first');
        await page.shot('hub-running');
        await page.eval(`fetch('/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"menu"}' })`);
        await page.until('!document.querySelector("#menu").hidden', 'the quick menu opens');
        assert.equal(await page.eval('document.activeElement.textContent'), 'Resume');
        assert.equal(await page.eval('document.querySelectorAll("#menu .window").length'), 2);
        await page.shot('hub-menu');
        assert.ok(await page.eval('document.querySelector(".quick-panel").scrollHeight <= document.querySelector(".quick-panel").clientHeight'), 'the menu fits on the screen');
        const press = (text) => page.eval(`[...document.querySelectorAll("#menu button")].find((b) => b.textContent === "${text}").click()`);
        assert.ok(!/(null|false|undefined)/.test(await page.eval('document.querySelector("#menu").textContent')));
        await press('Performance');
        await page.shot('hub-menu-performance');
        const limit = (text) => `[...document.querySelectorAll("#menu button")].find((b) => b.textContent === "${text}")`;
        await page.eval(`${limit('60')}.click()`);
        await page.until(`${limit('60')}.getAttribute('aria-pressed') === 'true'`, 'the frame limit changes in the running game');
        await page.key('Escape');
        assert.equal(await page.eval('document.activeElement.textContent'), 'Resume', 'back to the menu, not to the game');
        await press('Text, mouse and keys');
        await page.shot('hub-menu-controls');
        const mouse = '[...document.querySelectorAll("#menu button")].find((b) => b.textContent.includes("as a mouse"))';
        assert.equal(await page.eval(`${mouse}.textContent`), 'Use the controller as a mouse');
        await page.eval(`${mouse}.click()`);
        await page.until('document.querySelector("#menu").hidden', 'the game comes back with the mouse');
        await page.eval(`fetch('/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"menu"}' })`);
        await page.until('!document.querySelector("#menu").hidden');
        assert.equal(await page.eval(`${mouse}.textContent`), 'Stop using the controller as a mouse');
        await page.shot('hub-menu-mouse');
        await press('Last minute');
        await press('Record');
        await page.until('document.querySelector("#menu").hidden', 'the game comes back to be recorded');
        await page.eval(`fetch('/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"menu"}' })`);
        await page.until('!document.querySelector("#menu").hidden');
        assert.match(await page.eval('document.querySelector("#menu p").textContent'), /recording/);
        await press('Stop recording');
        await page.until('[...document.querySelectorAll("#menu button")].some((b) => b.textContent === "Record")');
        await page.key('Escape');
        await page.until('document.querySelector("#menu").hidden');
        await page.key('ArrowRight');
        await page.key('Enter');
        await page.until('document.querySelector("dialog[open]")', 'asks before closing the running game');
        await page.shot('hub-confirm');
        await page.key('Escape');
        await page.until('!document.querySelector("dialog")');
        await page.key('Delete');
        await page.until('document.querySelector("dialog[open]")');
        await page.eval('document.querySelector("dialog .danger").click()');
        await page.until('!document.querySelector(".now")', 'the application closes');
        assert.deepEqual(page.errors, []);
    },
    async 'hub: a large library'() {
        const page = await open(info.hub, PAD);
        await page.until('document.querySelector(".home h1")?.textContent');
        await page.key('Tab');
        const shown = () => page.eval('document.querySelectorAll(".library-grid .game").length');
        const focused = () => page.eval('document.activeElement.getAttribute("aria-label")');
        await page.until('document.activeElement.classList.contains("game")');
        const all = await shown();
        assert.ok(all > 60);
        assert.match(await focused(), /^7 Days/);
        await page.shot('hub-games');
        await page.key('PageDown');
        assert.match(await focused(), /^Alan Wake/, 'jumps to the next letter');
        await page.key('PageDown');
        assert.match(await focused(), /^Balatro/);
        await page.shot('hub-games-letter');
        await page.key('PageUp');
        assert.match(await focused(), /^Alan Wake/);
        await page.key('w');
        await page.key('i');
        await page.key('t');
        assert.equal(await shown(), 2, 'typing searches');
        await page.shot('hub-games-search');
        await page.key('Escape');
        assert.equal(await shown(), all);
        await page.eval('document.querySelector("[data-collection=\\"store:gog\\"]").click()');
        assert.ok(await shown() < all / 3);
        await page.eval('document.querySelector("[data-collection=all]").click()');
        await page.eval('document.querySelectorAll(".library-choice")[0].click()');
        assert.match(await page.eval('document.querySelector(".library-grid .game").getAttribute("aria-label")'), /^Alan Wake/, 'played last');
        await page.eval('document.querySelector(".library-grid .game").focus()');
        await page.key('F2');
        await page.until('!document.querySelector("#options").hidden');
        await page.shot('hub-options');
        await page.eval('[...document.querySelectorAll("#options button")].find((b) => b.textContent === "Add to favorites").click()');
        await page.until('document.querySelector(".library-grid .game").classList.contains("favorite")');
        const option = (label) => page.eval(`[...document.querySelectorAll('#options button')].find((b) => b.textContent === '${label}').click()`);
        await page.eval('document.querySelector(".library-grid .game").focus()');
        await page.key('F2');
        await option('Collections');
        await option('New collection');
        await page.until('document.querySelector(".osk")');
        for (const letter of 'Horror') await page.key(letter);
        await page.key('Enter');
        await page.until('document.querySelector("#options .member[aria-pressed=true]")?.textContent === "Horror"');
        await page.shot('hub-collections');
        await option('Done');
        assert.equal(await page.eval('document.querySelector("[data-collection=\\"own:Horror\\"] .library-number").textContent'), '1');
        await page.eval('document.querySelector(".library-grid .game").focus()');
        await page.key('F2');
        await option('Performance');
        await option('40');
        await page.until('document.querySelector("#options .limit[aria-pressed=true]").textContent === "40"');
        await page.shot('hub-performance');
        await option('None');
        await page.until('document.querySelector("#options .limit[aria-pressed=true]").textContent === "None"');
        await option('Done');
        await page.eval('document.querySelector(".library-grid .game").focus()');
        await page.key('F2');
        await option('Hide from the library');
        await page.until('document.querySelector("[data-collection=hidden]")');
        assert.equal(await shown(), all - 1);
        await page.eval('document.querySelector("[data-collection=hidden]").click()');
        assert.equal(await shown(), 1);
        await page.eval('document.querySelector(".library-grid .game").focus()');
        await page.key('F2');
        await option('Show in the library');
        await page.until('document.querySelector("[data-collection=hidden] .library-number").textContent === "0"');
        await page.eval('document.querySelector("[data-collection=all]").click()');
        assert.deepEqual(page.errors, []);
    },
    async 'hub: controller, keyboard on screen, errors and files'() {
        const page = await open(info.hub, PAD);
        await page.until('document.querySelector(".home h1")?.textContent');
        await page.eval('press(5)');
        await page.until('document.activeElement.classList.contains("game")');
        await page.eval('press(8)');
        await page.until('document.querySelector("dialog.osk")', 'the on-screen keyboard opens');
        await page.shot('hub-keyboard');
        await page.eval('press(0)');
        assert.equal((await page.eval('document.querySelector(".osk-field").value')).length, 1);
        await page.eval('press(2)');
        assert.equal(await page.eval('document.querySelector(".osk-field").value'), '');
        await page.eval('press(1)');
        await page.until('!document.querySelector("dialog")');
        await page.eval('press(4)');
        const start = (name) => page.eval(`(() => { const tile = [...document.querySelectorAll('.home .app')].find((n) => n.textContent.startsWith('${name}')); tile.focus(); return press(0); })()`);
        await start('Heroic');
        await page.until('document.querySelector("#notice").textContent.includes("closed before")', 'a failed start is explained');
        await start('RetroArch');
        await page.until('/RetroArch is not installed/.test(document.querySelector("#notice").textContent)');
        await start('ROM library');
        await page.until('document.querySelectorAll(".roms-row").length === 3', 'the files open');
        assert.equal(await page.eval('[...document.querySelectorAll("#roms button")].some((b) => b.textContent === "Upload")'), false);
        await page.shot('hub-files');
        await page.eval('press(1)');
        assert.equal(await page.eval('document.querySelector(".files").hidden'), true);
        assert.deepEqual(page.errors, []);
    },
    async 'hub: moments, settings and saves'() {
        const page = await open(info.hub, PAD);
        await page.until('document.querySelector(".home h1")?.textContent');
        await page.key('Tab');
        await page.key('Tab');
        await page.until('document.querySelectorAll(".kept").length === 9');
        assert.equal(await page.eval('document.querySelector(".moments-grid h2").textContent'), 'Today');
        await page.shot('hub-moments');
        await page.key('Enter');
        await page.until('!document.querySelector("#viewer").hidden');
        assert.equal(await page.eval('document.activeElement.textContent'), 'Play from here');
        await page.shot('hub-viewer');
        await page.key('Enter');
        await page.until('!document.querySelector("#launch").hidden', 'a moment starts');
        const name = await page.eval('document.querySelector("#launchTitle").textContent');
        await page.shot('hub-moment-launch');
        await page.until('document.querySelector("#launch").hidden');
        await page.eval(`fetch('/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"menu"}' })`);
        await page.until('!document.querySelector("#menu").hidden');
        assert.equal(await page.eval('document.querySelector("#menu h2").textContent'), name, 'a moment has the name of its game');
        assert.ok(await page.eval('document.querySelector(".quick-panel").scrollHeight <= document.querySelector(".quick-panel").clientHeight'), 'the menu fits on the screen');
        await page.eval('[...document.querySelectorAll("#menu button")].find((b) => b.textContent === "Save this moment").click()');
        await page.until('document.querySelector("#notice").textContent === "The moment is kept"');
        await page.shot('hub-moment-menu');
        await page.eval(`fetch('/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"stop"}' })`);
        await page.until('document.querySelector("#menu").hidden');
        await page.key('Tab');
        await page.key('Tab');
        await page.until('document.querySelectorAll(".setting").length >= 6');
        await page.shot('hub-settings');
        await page.key('ArrowRight');
        await page.until('document.activeElement.textContent === "Close after 5 minutes"');
        await page.until(`fetch('/api/settings', { headers: { Authorization: 'Kiosk kiosk' } }).then((r) => r.json()).then((s) => s.idle_minutes === 5)`);
        await page.eval('[...document.querySelectorAll(".settings button")].find((b) => b.textContent === "Restore a save").click()');
        await page.until('document.querySelectorAll("#options .sheet-list button").length === 4');
        await page.eval('document.querySelector("#options .sheet-list button").click()');
        await page.until('document.querySelectorAll("#options .sheet-list button").length === 3');
        await page.shot('hub-saves');
        await page.key('Escape');
        await page.key('Escape');
        assert.equal(await page.eval('document.querySelector("#options").hidden'), true);
        assert.deepEqual(page.errors, []);
    },
    async 'hub: refuses a visitor without the token'() {
        const page = await open(info.hub.split('#')[0]);
        await page.until('!document.querySelector("#blocked").hidden');
        assert.match(await page.eval('document.querySelector("#blockedText").textContent'), /web client/);
    },
    async 'web: login, settings and library'() {
        const page = await open(info.web);
        await page.until('!document.querySelector("#login").hidden');
        await page.shot('web-login');
        const login = (password) => page.eval(`document.querySelector('#user').value='${info.user}';document.querySelector('#password').value='${password}';document.querySelector('#loginForm').requestSubmit()`);
        await login('wrong');
        await page.until('document.querySelector("#loginError").textContent.includes("Wrong")');
        await login(info.password);
        await page.until('document.querySelector("#serverName").textContent === "Living room"');
        assert.equal(await page.eval('JSON.stringify({...localStorage}).includes("test-password")'), false, 'the password is never stored');
        await page.until('document.querySelectorAll("#games .game").length > 60');
        await page.until('document.querySelectorAll("#games .pictured").length > 5');
        await page.shot('web-games');
        await page.eval('document.querySelector("#games .game").click()');
        await page.until('document.querySelector("#details").open');
        const actions = 'document.querySelector("#details").textContent';
        assert.ok(!(await page.eval(actions)).includes('from the beginning'));
        await page.shot('web-details');
        await page.eval(`document.querySelector("#details").close(); document.querySelector('[data-id="steam-1000"]').click()`);
        assert.ok((await page.eval(actions)).includes('Start from the beginning'));
        await page.eval('document.querySelector("#details").close()');
        const tab = (name) => page.eval(`[...document.querySelectorAll('#tabs button')].find((b) => b.textContent === '${name}').click()`);
        await tab('Moments');
        await page.until('document.querySelectorAll("#moments .kept").length === 9');
        await page.until('document.querySelector("#moments .video img").src', 'a video has a picture');
        await page.shot('web-moments');
        await page.eval('document.querySelector("#moments .proposal button").click()');
        await page.until('document.querySelectorAll("#moments .kept").length === 9 && !document.querySelector("#moments .proposal")');
        await page.eval('document.querySelector("#moments .moment").click()');
        await page.until('document.querySelector(".watch video")?.src.includes("ticket=")');
        await page.eval('window.first = document.querySelector(".watch video").src; [...document.querySelectorAll(".watch button")].find((b) => b.textContent === "See their try").click()');
        await page.until('document.querySelector(".watch video").src !== window.first');
        assert.equal(await page.eval('fetch(document.querySelector(".watch video").src).then((r) => r.headers.get("Content-Type"))'), 'video/mp4');
        await page.shot('web-moment');
        await page.eval('document.querySelector(".watch").close()');
        await page.until('!document.querySelector(".watch")');
        await page.eval('document.querySelector("#moments .video").click()');
        await page.until('document.querySelector(".watch video")?.src.includes("ticket=")');
        assert.equal(await page.eval('fetch(document.querySelector(".watch video").src).then((r) => r.headers.get("Content-Type"))'), 'video/mp4');
        await page.eval('document.querySelector(".watch").close()');
        await page.until('!document.querySelector(".watch")');
        await tab('Settings');
        await page.until('!document.querySelector("#saves").hidden && !document.querySelector("#serverSettings").hidden');
        const chosen = (action) => page.eval(`document.querySelector('[data-action="${action}"]').textContent`);
        const pick = (action) => page.eval(`document.querySelector('[data-action="${action}"]').focus(); document.querySelector('[data-action="${action}"]').click()`);
        await pick('stats');
        await page.key('s', 'KeyS');
        assert.equal(await chosen('stats'), 'Press the keys', 'a letter belongs to the game');
        await page.key('F10');
        assert.equal(await chosen('stats'), 'Press the keys', 'the key of the menu is taken');
        await page.key('F9');
        assert.equal(await chosen('stats'), 'F9');
        await pick('menu');
        await page.key('F8');
        assert.equal(await page.eval('document.querySelector("#menuKey").textContent'), 'F8');
        await page.shot('web-settings');
        await page.eval('import("./stage.js").then((stage) => { stage.connect(); })');
        await page.until('!document.querySelector("#stage").hidden');
        await page.key('F9');
        assert.equal(await page.eval('document.querySelector("#stats").hidden'), false);
        await page.key('F9');
        assert.equal(await page.eval('document.querySelector("#stats").hidden'), true);
        await page.key('F10');
        assert.equal(await page.eval('document.querySelector("#menu").hidden'), true, 'F10 is free for the game');
        await page.key('F8');
        assert.equal(await page.eval('document.querySelector("#menu").hidden'), false);
        await page.eval('document.querySelector("#menuDisconnect").click()');
        await page.until('!document.querySelector("#lobby").hidden');
        await tab('Settings');
        for (const [action, left] of [['stats', 'None'], ['menu', 'F10']]) {
            await pick(action);
            await page.key('Backspace');
            assert.equal(await chosen(action), left);
        }
        await tab('Files');
        await page.until('document.querySelectorAll(".roms-row").length === 3');
        assert.equal(await page.eval('document.querySelectorAll(".roms-row b").length'), 0, 'file names are not HTML');
        await page.eval(`(() => {
            const data = new DataTransfer();
            data.items.add(new File([new Uint8Array(40 * 1024 * 1024).fill(7)], 'big.nsp'));
            const input = document.querySelector('#roms input[type=file]');
            input.files = data.files;
            input.dispatchEvent(new Event('change'));
        })()`);
        await page.until('document.querySelector(".roms-status").textContent.includes("Uploaded big.nsp")');
        const stored = readFileSync(join(info.roms, 'eglantine/games/big.nsp'));
        assert.ok(stored.length === 40 * 1024 * 1024 && stored.every((byte) => byte === 7));
        await page.shot('web-files');
        // There is no stream behind the test server.
        assert.deepEqual(page.errors.filter((text) => !/401|\/api\/resize|\/capabilities|\/bitrate/.test(text)), []);
    },
    async 'web: a failed stream returns to the settings'() {
        const page = await open(info.web);
        await page.until('!document.querySelector("#lobby").hidden');
        await page.eval('import("./server.js").then(({ api }) => api("POST", "/api/session", { action: "launch", app: "steam-1000" })).then(() => true)');
        await page.eval('document.querySelector("#connect").click()');
        await page.until('!document.querySelector("#stage").hidden');
        await page.shot('web-connecting');
        await page.until(`import('./server.js').then(({ api }) => api('GET', '/api/session')).then((session) => session.state === 'running')`);
        await page.key('F10');
        await page.until('!document.querySelector("#menuPerformance").hidden', 'the running game has a frame limit');
        const limit = '[...document.querySelectorAll("#menuLimit button")].find((b) => b.textContent === "40")';
        await page.eval(`${limit}.click()`);
        await page.until(`${limit}.getAttribute('aria-pressed') === 'true'`);
        await page.key('F10');
        await page.eval('document.querySelector("#coverCancel").click()');
        await page.until('!document.querySelector("#lobby").hidden && document.querySelector("#stage").hidden');
        await page.eval('import("./server.js").then(({ api }) => api("POST", "/api/session", { action: "stop" })).then(() => true)');
        assert.deepEqual(page.errors.filter((text) => text.includes('exceptionId')), []);
    },
    async 'web: the menu in a phone, with the controls on the screen'() {
        const page = await open('about:blank');
        await page.send('Emulation.setDeviceMetricsOverride', { width: 844, height: 390, deviceScaleFactor: 2, mobile: true });
        await page.send('Emulation.setTouchEmulationEnabled', { enabled: true });
        await page.send('Page.navigate', { url: info.web });
        await page.until('!document.querySelector("#lobby").hidden && document.querySelectorAll("#games .game").length');
        await page.shot('web-phone');
        await page.eval('import("./stage.js").then((stage) => { stage.connect(); })');
        await page.until('!document.querySelector("#stage").hidden');
        await page.key('F10');
        await page.until('!document.querySelector("#menu").hidden');
        assert.equal(await page.eval('document.activeElement.id'), 'menuResume');
        await page.shot('web-phone-menu');
        await page.eval('[...document.querySelectorAll("#menuTouch button")].find((b) => b.textContent === "Controller").click()');
        assert.equal(await page.eval('navigator.getGamepads().filter(Boolean).length'), 1, 'the game sees a controller');
        await page.key('F10');
        await page.until('!document.querySelector("#menu").hidden');
        assert.deepEqual(await page.eval(`[...document.querySelectorAll('#menu button')].filter((b) => {
            const { left, top, width, height } = b.getBoundingClientRect();
            const found = width && document.elementFromPoint(left + width / 2, top + height / 2);
            return found && !b.contains(found);
        }).map((b) => b.id || b.textContent)`), [], 'nothing covers the buttons of the menu');
        await page.key('ArrowDown');
        assert.equal(await page.eval('document.activeElement.id'), 'menuShot');
        await page.key('ArrowRight');
        assert.equal(await page.eval('document.activeElement.id'), 'menuType');
        await page.eval('window.sent = 0; const real = window.fetch; window.fetch = (url, ...rest) => { window.sent += String(url).includes("/api/microphone"); return real(url, ...rest); }; document.querySelector("#menuMicrophone").click()');
        await page.until('document.querySelector("#menuMicrophone").getAttribute("aria-pressed") === "true" && window.sent > 3');
        await page.shot('web-phone-microphone');
        await page.eval('document.querySelector("#menuDisconnect").click()');
        await page.until('!document.querySelector("#lobby").hidden');
        const sent = await page.eval('window.sent');
        await new Promise((resolve) => { setTimeout(resolve, 500); });
        assert.ok(await page.eval('window.sent') <= sent + 1, 'the microphone is off after the game');
        assert.equal(await page.eval('navigator.getGamepads().filter(Boolean).length'), 0);
        await page.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
        await page.shot('web-phone-portrait');
        assert.deepEqual(page.errors.filter((text) => text.includes('exceptionId')), []);
    },
    async 'web: a friend is invited'() {
        const host = await open(info.web);
        await host.until('!document.querySelector("#login").hidden || !document.querySelector("#lobby").hidden');
        if (await host.eval('document.querySelector("#lobby").hidden')) {
            await host.eval(`document.querySelector('#user').value = '${info.user}'; document.querySelector('#password').value = '${info.password}'; document.querySelector('#loginForm').requestSubmit()`);
            await host.until('!document.querySelector("#lobby").hidden');
        }
        await host.eval('document.querySelector("#invite").click()');
        await host.until('document.querySelector("dialog.invite")?.open');
        const link = await host.eval('document.querySelector("dialog.invite input").value');
        assert.match(link, /\/webclient\/#guest=[\w.-]+$/);
        await host.shot('web-invite');

        await host.eval(`fetch('http://127.0.0.1:${info.port}/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"launch","app":"steam-1000"}' })`);
        const page = await open(`${link}&${info.web.split('#')[1]}`, PAD);
        await page.until('!document.querySelector("#invited").hidden');
        assert.ok(await page.eval('document.querySelector("#login").hidden && document.querySelector("#lobby").hidden'));
        assert.equal(await page.eval('document.querySelector("#guestPads").textContent'), 'Your controller is ready.');
        assert.match(await page.eval('location.hash'), /^#guest=/, 'the page can be loaded again');
        await page.until('!document.querySelector("#invitedPicture").hidden');
        assert.equal(await page.eval('document.querySelector("#invitedName").textContent'), 'Alan Wake 2');
        await page.shot('web-guest');
        await page.eval('window.asked = []; const real = window.fetch; window.fetch = (url, ...rest) => { window.asked.push(String(url)); return real(url, ...rest); }; document.querySelector("#join").click()');
        await page.until('!document.querySelector("#stage").hidden');
        await page.key('F10');
        await page.until('!document.querySelector("#menu").hidden');
        assert.equal(await page.eval(`getComputedStyle(document.querySelector('#menuHub')).display`), 'none');
        await page.shot('web-guest-menu');
        await page.eval('document.querySelector("#menuDisconnect").click()');
        await page.until('!document.querySelector("#invited").hidden', 'a guest who leaves can come back');
        assert.ok(!(await page.eval('window.asked')).some((url) => url.includes('/api/')), 'the control API is not for guests');

        await host.send('Page.bringToFront');
        await host.eval('[...document.querySelectorAll("dialog.invite button")].find((b) => b.textContent === "End the invitation").click()');
        await host.until('!document.querySelector("dialog.invite")');
        assert.deepEqual(host.errors, []);
        await host.eval(`fetch('http://127.0.0.1:${info.port}/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"stop"}' })`);
    },

    async 'web: a moment is shared, and played by a friend'() {
        const host = await open(info.web);
        await host.until('!document.querySelector("#login").hidden || !document.querySelector("#lobby").hidden');
        if (await host.eval('document.querySelector("#lobby").hidden')) {
            await host.eval(`document.querySelector('#user').value = '${info.user}'; document.querySelector('#password').value = '${info.password}'; document.querySelector('#loginForm').requestSubmit()`);
            await host.until('!document.querySelector("#lobby").hidden');
        }
        const press = (text) => host.eval(`[...document.querySelectorAll('dialog[open] button, #tabs button')].find((b) => b.textContent === '${text}').click()`);
        await press('Moments');
        await host.until('document.querySelectorAll("#moments .kept").length === 9');
        await host.eval('document.querySelector("#moments .moment").click()');
        await press('Share');
        await host.until('document.querySelector("dialog.invite")?.open');
        const link = await host.eval('document.querySelector("dialog.invite input[readonly]").value');
        assert.match(link, /\/webclient\/#moment=[0-9a-f]{16}\.[\w-]+$/);
        await host.shot('web-share');

        // The port of these tests is only in the address.
        const page = await open(`${link}&${info.web.split('#')[1]}`);
        await page.until('document.querySelector("#momentPlay")?.disabled === false');
        assert.ok(await page.eval('document.querySelector("#login").hidden && document.querySelector("#lobby").hidden'));
        assert.equal(await page.eval('document.querySelector("#momentMessage").textContent'), 'Three hearts left. Can you do better?');
        assert.match(await page.eval('document.querySelector("#momentPads").textContent'), /keyboard/);
        await page.shot('web-friend');
        await page.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
        await page.shot('phone-friend');
        await page.send('Emulation.clearDeviceMetricsOverride');
        await page.eval('document.querySelector("#momentPlay").click()');
        await page.until('!document.querySelector("#stage").hidden');
        const session = `fetch('http://127.0.0.1:${info.port}/api/session', { headers: { Authorization: 'Kiosk kiosk' } }).then((r) => r.json())`;
        await page.until(`${session}.then((s) => s.moment.playing?.friend === true)`);
        // Without a server for the stream, the page comes back and can try again.
        await page.eval('document.querySelector("#coverCancel").click()');
        await page.until('!document.querySelector("#moment").hidden && document.querySelector("#momentPlay").textContent === "Play again from here"');
        await page.eval(`import('./gamepads.js').then((pads) => { pads.options.keyboard = true; pads.pressKey('KeyX', true); })`);
        assert.equal(await page.eval('navigator.getGamepads()[0].buttons[1].pressed'), true, 'the keyboard is a controller');
        await page.eval('window.dispatchEvent(new Event("blur"))');
        assert.equal(await page.eval('navigator.getGamepads()[0].buttons[1].pressed'), false, 'no key stays pressed in another window');

        await host.send('Page.bringToFront');
        await press('Stop sharing');
        await host.until('!document.querySelector("dialog.invite")');
        await page.send('Page.reload');
        await page.until('document.querySelector("#momentError")?.textContent.includes("does not work anymore")');
        assert.deepEqual(host.errors, []);
        await host.eval(`fetch('http://127.0.0.1:${info.port}/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '{"action":"stop"}' })`);
    },

    async 'hub: a game that comes from no store'() {
        const page = await open(info.hub, PAD);
        await page.until('document.querySelector(".home h1")?.textContent');
        await page.key('Tab');
        await page.until('document.activeElement.classList.contains("game")');
        const press = async (text) => {
            const node = `[...document.querySelectorAll('#added button, dialog[open] button')].find((b) => b.textContent === '${text}')`;
            await page.until(`Boolean(${node})`, `a button ${text}`);
            await page.eval(`${node}.click()`);
        };
        await page.eval('document.querySelector(".library-add").focus()');
        await page.key('Enter');
        await page.until('document.querySelectorAll("#added .added-actions").length === 2', 'only what can be installed is offered');
        assert.equal(await page.eval('document.activeElement.textContent'), 'Find it with the browser');
        await page.shot('hub-add-game');
        await page.key('ArrowDown');
        assert.equal(await page.eval('document.activeElement.textContent'), 'Download from a link');
        const install = (file) => page.eval(`[...document.querySelectorAll('#added .added-row')].find((r) => r.textContent.includes('${file}')).querySelector('button').click()`);
        await install('Star_Garden');
        await page.until('document.querySelector(".osk-field")?.value === "Star Garden"', 'a name is proposed');
        await page.eval('document.querySelector(".osk .accept").click()');
        await page.until('document.querySelector("#notice").textContent === "Star Garden is in your library"');
        await install('setup_old_quest');
        await page.until('document.querySelector(".osk-field")');
        await page.eval('document.querySelector(".osk .accept").click()');
        await page.until('document.querySelector("#added .added-row progress")', 'the progress is shown');
        await page.shot('hub-add-game-progress');
        await page.until('document.querySelector("#notice").textContent === "Old Quest is in your library"');
        await press('Use a folder that is on the server');
        await press('ksa');
        await page.until('document.querySelector(".osk-field")');
        await page.eval('document.querySelector(".osk .accept").click()');
        await page.until('document.querySelector("#notice").textContent.endsWith("is in your library")');
        await press('Done');
        await page.until('document.querySelector("#added").hidden');
        const tile = (id) => `document.querySelector('.library-grid [data-id="${id}"]')`;
        await page.until(`${tile('own-old-quest')}?.textContent.includes('Ready to install')`);
        await page.eval(`${tile('own-star-garden')}.focus()`);
        await page.key('F2');
        await page.eval('[...document.querySelectorAll("#options button")].find((b) => b.textContent === "Program and files").click()');
        await page.until('document.querySelector("#added .member[aria-pressed=true]")?.textContent === "StarGarden"');
        await page.shot('hub-manage-game');
        await press('Show 1 more');
        await press('editor');
        await page.until('document.querySelector("#added .member[aria-pressed=true]")?.textContent === "editor"');
        await press('Remove from the library');
        await page.until('document.querySelector("dialog[open] .danger")');
        await page.eval('document.querySelector("dialog[open] .danger").click()');
        await page.until(`!${tile('own-star-garden')} && document.querySelector('#added').hidden`);
        assert.deepEqual(page.errors, []);
    },
    async 'web: a game is uploaded and installed'() {
        const page = await open(info.web);
        await page.until('!document.querySelector("#login").hidden || !document.querySelector("#lobby").hidden');
        if (await page.eval('document.querySelector("#lobby").hidden')) {
            await page.eval(`document.querySelector('#user').value = '${info.user}'; document.querySelector('#password').value = '${info.password}'; document.querySelector('#loginForm').requestSubmit()`);
        }
        await page.until('document.querySelectorAll("#games .game").length');
        // The dialog of the system is replaced by a file.
        await page.eval(`HTMLInputElement.prototype.click = function () {
            const files = new DataTransfer();
            files.items.add(new File([window.nextFile[1]], window.nextFile[0]));
            this.files = files.files;
            this.dispatchEvent(new Event('change'));
        }; window.nextFile = ['Tiny_Game.sh', '#!/bin/sh\\necho hello\\n']; 0`);
        const press = async (text) => {
            const node = `[...document.querySelectorAll('dialog[open]')].at(-1)?.querySelectorAll('button')`;
            await page.until(`[...(${node} || [])].some((b) => b.textContent === '${text}')`, `a button ${text}`);
            await page.eval(`[...${node}].find((b) => b.textContent === '${text}').click()`);
        };
        await page.eval('document.querySelector(".library-add").click()');
        await press('Upload a file from this device');
        const row = `[...document.querySelectorAll('.added-row')].find((r) => r.textContent.includes('Tiny_Game.sh') && r.querySelector('.added-actions'))`;
        await page.until(`Boolean(${row})`, 'the upload is ready to install');
        await page.shot('web-add-game');
        await page.eval(`${row}.querySelector('button').click()`);
        await page.until('document.querySelector(".k-dialog .k-input:not(.library-search)")?.value === "Tiny Game"');
        await press('Install');
        await page.until('document.querySelector("#toast").textContent === "Tiny Game is in your library"');
        await press('Done');
        await page.until(`Boolean(document.querySelector('[data-id="own-tiny-game"]'))`);
        await page.eval(`document.querySelector('[data-id="own-tiny-game"]').click()`);
        await press('Program and files');
        await page.until('document.querySelector(".added .member[aria-pressed=true]")?.textContent === "Tiny_Game.sh"');
        await page.shot('web-manage-game');
        await page.eval(`window.nextFile = ['cover.png', Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='), (c) => c.charCodeAt(0))]; 0`);
        await press('Choose a cover');
        await page.until('document.querySelector("#toast").textContent === "The cover was changed"');
        await press('Start it with options');
        await page.eval('document.querySelector(".k-dialog:not(.details) .k-input").value = "-windowed"');
        await press('Save');
        await press('Options: -windowed');
        await page.eval('document.querySelector(".k-dialog:not(.details) .k-input").value = ""');
        await press('Save');
        await press('Start it with options');
        await press('Cancel');
        await press('Done');
        await page.eval(`document.querySelector('[data-id="own-tiny-game"]').scrollIntoView()`);
        await page.until(`Boolean(document.querySelector('[data-id="own-tiny-game"] img'))`, 'the cover is shown');
        assert.deepEqual(page.errors, []);
    },
    async 'web: opened by the desktop client, only the player is shown'() {
        const page = await open(`${info.web}&player=1&token=invalid`);
        await page.until('!document.querySelector("#stage").hidden || !document.querySelector("#over").hidden');
        assert.equal(await page.eval('document.querySelector("#login").hidden && document.querySelector("#lobby").hidden'), true);
        assert.equal(await page.eval('location.hash'), '');
        assert.equal(await page.eval('JSON.stringify({...localStorage, ...sessionStorage}).includes("invalid")'), false);
        await page.until('!document.querySelector("#over").hidden');
        await page.shot('web-player-ended');
    },
};

// The Rust side, with the real control API behind it.
const tauri = (port, token) => `(() => {
    const servers = [{ id: 'a', name: 'Living room', address: '192.0.2.5:8080', user: 'gamer', has_password: true, can_wake: true },
        { id: 'b', name: 'New rig', address: 'rig.lan:8080', user: 'gamer', has_password: false, can_wake: false },
        { id: 'c', name: 'Office', address: 'office.lan:8080', user: 'gamer', has_password: true, can_wake: true }];
    let trusted = false;
    let awake = false;
    window.calls = [];
    const request = (path, options = {}) => fetch('http://127.0.0.1:${port}' + path, { ...options, headers: { Authorization: 'Bearer ${token}', 'Content-Type': 'application/json' } });
    window.__TAURI__ = { core: { Channel: class {}, async invoke(command, args = {}) {
        window.calls.push([command, args]);
        const untrusted = { kind: 'untrusted', changed: false, certificate: { fingerprint: 'AA:BB', public_key: 'key' } };
        if (command === 'overview') return { servers, native: true, version: '9.9.9', settings: window.common ||= { resolution: 'auto', rate: 60, bitrate: 0, codec: 'h264', transport: 'quic', player: 'native', stats: false } };
        if (command === 'save_settings') {
            const server = servers.find((s) => s.id === args.id);
            if (server) server.settings = args.own ? args.settings : null;
            if (!args.own) window.common = args.settings;
            return null;
        }
        if (command === 'controller_blocked') return window.blocked || null;
        if (command === 'install_controller_helper') { window.blocked = null; return true; }
        if (command === 'scan') return [{ name: 'Attic', address: '192.0.2.9:8080' }];
        if (command === 'trust_certificate') { trusted = true; return null; }
        if (command === 'wake') { setTimeout(() => { awake = true; }, 500); return null; }
        if (command === 'ping' && args.id === 'c' && !awake) throw { kind: 'unreachable', message: 'The server cannot be reached.' };
        if (['ping', 'play', 'api', 'picture'].includes(command) && !trusted) throw untrusted;
        if (command === 'ping') return 3.2;
        if (command === 'play') { await new Promise((r) => setTimeout(r, 400)); return null; }
        if (command === 'picture') return (await request(args.path)).arrayBuffer();
        if (command === 'api') {
            const answer = await request(args.path, { method: args.method, body: args.body && JSON.stringify(args.body) });
            const value = await answer.json();
            if (!answer.ok) throw { kind: 'refused', message: value.error };
            return value;
        }
        if (command === 'advice') return window.advice || 'nothing';
        if (command === 'update') { args.progress.onmessage(40); await new Promise((r) => { window.finish = r; }); throw 'no space'; }
        if (command === 'download') return 'Saved as ' + args.name;
        return null;
    } } };
})()`;

tests['desktop: trust, library, play, settings and wake up'] = async () => {
    const answer = await open(info.web);
    const token = await answer.eval(`import('./server.js').then(({ api }) => api('POST', '/api/auth/login', { user: '${info.user}', password: '${info.password}' })).then((a) => a.token)`);
    const page = await open(info.desktop, tauri(info.port, token));
    await page.until('document.querySelectorAll("#servers .card").length === 3');
    await page.until('!document.querySelector("#nearby").hidden');
    const click = (server, label) => page.eval(`[...document.querySelectorAll('#servers .card')][${server}].querySelectorAll('button').forEach((b) => { if (b.textContent === '${label}') b.click(); })`);
    const press = (text, root = '#lobby') => page.eval(`[...document.querySelectorAll('${root} button')].find((b) => b.textContent === '${text}').click()`);
    await page.until('[...document.querySelectorAll("#servers button")].some((b) => b.textContent === "Wake up" && !b.hidden)');
    await page.shot('desktop');
    await click(1, 'Open');
    await page.until('document.querySelector("#serverDialog").open', 'a missing password is asked');
    await page.shot('desktop-server');
    await page.eval('document.querySelector("#serverCancel").click()');
    await click(0, 'Open');
    await page.until('document.querySelector("dialog[open] p")?.textContent.includes("AA:BB")', 'the certificate is shown');
    await page.shot('desktop-trust');
    await page.eval('document.querySelector("dialog[open] .primary").click()');
    await page.until('document.querySelectorAll("#games .game").length > 60', 'the library is shown after the certificate was accepted');
    await page.until('document.querySelectorAll("#games .pictured").length > 5');
    await page.shot('desktop-games');
    await page.eval('document.querySelector("#games .game").click()');
    await page.until('document.querySelector("#details").open');
    await page.eval('window.blocked = { owner: "Another App", helper: true }');
    await press('Play', '#details');
    await page.until('document.querySelector("dialog[open] h2")?.textContent === "Another App is using your controller"');
    await page.shot('desktop-controller');
    assert.equal(await page.eval('calls.some(([c, a]) => c === "play" || a.path === "/api/session" && a.method === "POST")'), false, 'nothing starts before the answer');
    await press('Take it back', 'dialog[open]');
    await page.until('calls.some(([c]) => c === "install_controller_helper")');
    await page.until('!document.querySelector("#opening").hidden');
    await page.shot('desktop-opening');
    await page.until('document.querySelector("#opening").hidden');
    assert.deepEqual(await page.eval('calls.filter(([c, a]) => c === "play" || a.path === "/api/session" && a.method === "POST").map(([c]) => c)'), ['api', 'play'], 'the game starts, then the stream');
    await page.until('document.querySelector("#connect").textContent === "Resume"');
    await press('Picture');
    await page.shot('desktop-settings');
    await page.eval('document.querySelector("#settingsForm").elements.rate.value = "120"; document.querySelector("#settingsForm").requestSubmit()');
    await page.until('calls.some(([c, a]) => c === "save_settings" && a.settings.rate === "120" && a.settings.bitrate === "0" && a.id === "a" && !a.own)');
    await page.until('!document.querySelector("#settingsDialog").open');
    await press('Picture');
    await page.eval('document.querySelector("#own").click(); document.querySelector("#settingsForm").elements.rate.value = "30"');
    await page.shot('desktop-settings-own');
    await page.eval('document.querySelector("#settingsForm").requestSubmit()');
    await page.until('!document.querySelector("#settingsDialog").open');
    await press('Picture');
    assert.deepEqual(await page.eval('[document.querySelector("#own").checked, document.querySelector("#settingsForm").elements.rate.value]'), [true, '30']);
    await page.eval('document.querySelector("#settingsCancel").click(); document.querySelector("#openSettings").click()');
    assert.deepEqual(await page.eval('[document.querySelector("#ownField").hidden, document.querySelector("#settingsForm").elements.rate.value]'), [true, '120']);
    await page.eval('document.querySelector("#settingsCancel").click()');
    await press('Moments');
    await page.until('document.querySelectorAll("#moments .kept").length === 9');
    await page.eval('document.querySelector("#moments .moment").click()');
    await press('Download', 'dialog[open]');
    await page.until('document.querySelector("#toast").textContent.startsWith("Saved as")');
    await press('Files');
    await page.until('document.querySelectorAll(".roms-row").length >= 3');
    await press('Servers');
    await page.until('!document.querySelector("#homeView").hidden');
    await page.until('[...document.querySelectorAll("#servers button")].some((b) => b.textContent === "Wake up" && !b.hidden)');
    await click(2, 'Wake up');
    await page.until('!document.querySelector("#lobby").hidden', 'a server that wakes up opens');
    assert.deepEqual(page.errors, []);
    await page.eval('window.__TAURI__.core.invoke("api", { method: "POST", path: "/api/session", body: { action: "stop" } })');
};

tests['desktop: follows the version of its server'] = async () => {
    const answer = await open(info.web);
    const token = await answer.eval(`import('./server.js').then(({ api }) => api('POST', '/api/auth/login', { user: '${info.user}', password: '${info.password}' })).then((a) => a.token)`);
    const page = await open(info.desktop, `localStorage.clear(); window.advice = 'update'; ${tauri(info.port, token)}`);
    await page.until('document.querySelectorAll("#servers .card").length === 3');
    const openFirst = () => page.eval('document.querySelector("#servers .card .primary").click()');
    await openFirst();
    await page.until('document.querySelector("dialog[open] .primary")');
    await page.eval('document.querySelector("dialog[open] .primary").click()');
    await page.until('!document.querySelector("#updating").hidden', 'the update starts by itself');
    assert.equal(await page.eval('document.querySelector("#updateBar").value'), 40);
    assert.match(await page.eval('document.querySelector("#updateText").textContent'), /^Living room runs version \d/);
    await page.shot('desktop-update');
    await page.eval('window.finish()');
    await page.until('document.querySelector("#updating").hidden && document.querySelector("#toast").textContent === "The update failed: no space"');
    assert.equal(await page.eval('calls.filter(([c]) => c === "update").length'), 1, 'once');
    assert.deepEqual(page.errors, []);
};

tests['web: a key saves the moment'] = async () => {
    const page = await open(info.web, `localStorage.setItem('kyber-settings', JSON.stringify({ resolution: 'server', shortcuts: { menu: { keys: 'F10', label: 'F10' }, moment: { keys: 'F9', label: 'F9' } } }))`);
    await page.until('!document.querySelector("#login").hidden || !document.querySelector("#lobby").hidden');
    if (await page.eval('document.querySelector("#lobby").hidden')) {
        await page.eval(`document.querySelector('#user').value = '${info.user}'; document.querySelector('#password').value = '${info.password}'; document.querySelector('#loginForm').requestSubmit()`);
    }
    await page.until('document.querySelectorAll("#games .game").length');
    const session = (body) => page.eval(`fetch('http://127.0.0.1:${info.port}/api/session', { method: 'POST', headers: { Authorization: 'Kiosk kiosk', 'Content-Type': 'application/json' }, body: '${JSON.stringify(body)}' }).then((r) => r.status)`);
    // Asked for each time, as the page may still open the stream.
    const press = async (text) => {
        await page.eval('import("./stage.js").then((stage) => { if (!stage.playing()) stage.connect(); })');
        await page.until('!document.querySelector("#stage").hidden');
        await page.key('F9');
        await page.until(`document.querySelector("#toast").textContent.includes(${JSON.stringify(text)})`);
    };
    assert.equal(await session({ action: 'launch', app: 'steam-1000' }), 200);
    await press('only be saved in console games');
    assert.equal(await session({ action: 'launch', app: 'snes-1006' }), 200);
    await press('This moment is kept');
    await session({ action: 'stop' });
};

tests['web: loads the new pages after an update of the server'] = async () => {
    const page = await open(info.web);
    await page.until('!document.querySelector("#login").hidden || !document.querySelector("#lobby").hidden');
    if (await page.eval('document.querySelector("#lobby").hidden')) {
        await page.eval(`document.querySelector('#user').value = '${info.user}'; document.querySelector('#password').value = '${info.password}'; document.querySelector('#loginForm').requestSubmit()`);
    }
    await page.until('document.querySelectorAll("#games .game").length');
    await page.until('localStorage.getItem("kyber-version")');
    await page.eval('window.old = true; localStorage.setItem("kyber-version", "0.0.1"); import("./lobby.js").then((lobby) => { lobby.open(); })');
    await page.until('!window.old && document.readyState === "complete"', 'the page is loaded again');
    // The port of these tests was only in the address.
    await page.send('Page.navigate', { url: 'about:blank' });
    await page.send('Page.navigate', { url: info.web });
    await page.until('document.querySelectorAll("#games .game").length');
    assert.notEqual(await page.eval('localStorage.getItem("kyber-version")'), '0.0.1');
    await page.eval('window.old = true; import("./lobby.js").then((lobby) => { lobby.open(); })');
    await sleep(1500);
    assert.equal(await page.eval('window.old'), true, 'only once');
    assert.deepEqual(page.errors.filter((text) => text.includes('exceptionId')), []);
};

let failed = 0;
for (const [name, test] of Object.entries(tests)) {
    // ONLY=hub runs the tests whose name contains it.
    if (process.env.ONLY && !name.includes(process.env.ONLY)) continue;
    try {
        await test();
        console.log(`ok    ${name}`);
    } catch (error) {
        failed += 1;
        console.log(`FAIL  ${name}\n      ${error.stack}`);
    }
}
browser.kill();
server.kill();
await sleep(500);
rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
process.exit(failed ? 1 : 0);
