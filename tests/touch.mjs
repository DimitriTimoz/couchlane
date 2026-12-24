// Browser tests for the on-screen touch controls. Needs Node 22 and a Chromium browser:
//   CHROME=/path/to/chrome node tests/touch.mjs [folder for screenshots]
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { mkdirSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { extname, join, resolve } from 'node:path';
import assert from 'node:assert/strict';

const rootDir = resolve(import.meta.dirname, '..');
const chrome = process.env.CHROME || [
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser',
].find((path) => existsSync(path));
if (!chrome || !existsSync(chrome)) throw new Error('No Chromium browser found. Set CHROME to the path of one.');

const shots = process.argv[2];
if (shots) mkdirSync(shots, { recursive: true });
const sleep = (ms) => new Promise((resolvePromise) => setTimeout(resolvePromise, ms));

const MIME = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.mjs': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.woff2': 'font/woff2',
};

const HARNESS_HTML = `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
    <title>Kyber Touch Controls Test Harness</title>
    <link rel="icon" href="/shared/favicon.svg">
    <link rel="stylesheet" href="/shared/base.css">
    <link rel="stylesheet" href="/webclient/touch.css">
    <style>
        html, body { margin: 0; width: 100%; height: 100%; overflow: hidden; background: #000; }
        #stage { position: fixed; inset: 0; background: #05070b; overflow: hidden; }
        #video { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; }
        @media (orientation: portrait) {
            #video { align-items: flex-start; }
        }
        #scene { display: block; width: 100%; height: 100%; object-fit: contain; }
        @media (orientation: portrait) {
            #scene { width: 100%; height: auto; aspect-ratio: 16 / 9; }
        }
        #overlay { position: absolute; inset: 0; }
    </style>
</head>
<body>
    <div id="stage">
        <div id="video"><canvas id="scene" width="1280" height="720"></canvas></div>
        <div id="overlay"></div>
    </div>
    <script type="module">
        import { TouchControls } from '/webclient/touch.js';

        // Draw a realistic high-contrast game-like backdrop (sky, horizon, HUD, dark foreground)
        // so visual screenshots reveal contrast across both bright and dark regions.
        const canvas = document.getElementById('scene');
        const ctx = canvas.getContext('2d');
        const sky = ctx.createLinearGradient(0, 0, 0, 720);
        sky.addColorStop(0, '#0f1c30');
        sky.addColorStop(0.45, '#2b4f74');
        sky.addColorStop(0.62, '#c88d5c');
        sky.addColorStop(0.65, '#1d2733');
        sky.addColorStop(1, '#090d13');
        ctx.fillStyle = sky;
        ctx.fillRect(0, 0, 1280, 720);

        // Distant mountain silhouette
        ctx.fillStyle = '#182433';
        ctx.beginPath();
        ctx.moveTo(0, 470);
        ctx.lineTo(180, 360);
        ctx.lineTo(350, 430);
        ctx.lineTo(570, 310);
        ctx.lineTo(790, 420);
        ctx.lineTo(1020, 335);
        ctx.lineTo(1280, 445);
        ctx.lineTo(1280, 720);
        ctx.lineTo(0, 720);
        ctx.closePath();
        ctx.fill();

        // Bright sun / horizon bloom near center-top to test legibility over bright scenes
        const sun = ctx.createRadialGradient(640, 340, 12, 640, 340, 220);
        sun.addColorStop(0, 'rgba(255, 240, 210, 0.85)');
        sun.addColorStop(0.45, 'rgba(240, 180, 120, 0.25)');
        sun.addColorStop(1, 'rgba(240, 180, 120, 0)');
        ctx.fillStyle = sun;
        ctx.fillRect(0, 0, 1280, 720);

        // Subtle focal reticle in the exact center to prove controls never cover center
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.28)';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(640, 360, 22, 0, Math.PI * 2);
        ctx.stroke();

        // Track leaked events that reach the underlying stage/video container.
        window.__leaked = [];
        for (const type of ['pointerdown', 'touchstart', 'mousedown', 'click', 'contextmenu']) {
            document.getElementById('stage').addEventListener(type, (e) => {
                if (e.target === document.getElementById('stage') || e.target === document.getElementById('scene')) return;
                window.__leaked.push(type);
            });
        }

        window.__menuCount = 0;
        window.__keyboardCount = 0;
        window.__mouseEvents = [];
        window.__storeData = null;

        const storage = {
            get: () => window.__storeData,
            set: (val) => { window.__storeData = structuredClone(val); },
        };

        window.__createControls = (customStorage = storage) => {
            if (window.__touch) window.__touch.destroy();
            window.__touch = new TouchControls(document.getElementById('overlay'), {
                onMenu: () => { window.__menuCount += 1; },
                onKeyboard: () => { window.__keyboardCount += 1; },
                onMouse: (ev) => {
                    window.__mouseEvents.push({
                        type: ev.type,
                        dx: ev.dx,
                        dy: ev.dy,
                        button: ev.button,
                        buttons: ev.buttons,
                        isPointerEvent: ev.event instanceof PointerEvent,
                        isMouseEvent: ev.event instanceof MouseEvent,
                        isWheelEvent: ev.event instanceof WheelEvent,
                        eventType: ev.event?.type,
                        movementX: ev.event?.movementX ?? null,
                        movementY: ev.event?.movementY ?? null,
                        deltaX: ev.event?.deltaX ?? null,
                        deltaY: ev.event?.deltaY ?? null,
                    });
                },
                storage: customStorage,
            });
            return true;
        };

        window.__createControls();
        window.__ready = true;
    </script>
</body>
</html>`;

const server = createServer((req, res) => {
    const urlPath = (req.url || '/').split('?')[0];
    if (urlPath === '/harness.html' || urlPath === '/') {
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        res.end(HARNESS_HTML);
        return;
    }
    const clean = urlPath.replace(/^\/+/, '');
    if (!clean.startsWith('webclient/') && !clean.startsWith('shared/')) {
        res.writeHead(404);
        res.end('Not found');
        return;
    }
    const filePath = resolve(rootDir, clean);
    if (!filePath.startsWith(rootDir) || !existsSync(filePath)) {
        res.writeHead(404);
        res.end('Not found');
        return;
    }
    const mime = MIME[extname(filePath)] || 'application/octet-stream';
    res.writeHead(200, { 'Content-Type': mime });
    res.end(readFileSync(filePath));
});

await new Promise((resolvePromise) => server.listen(0, '127.0.0.1', resolvePromise));
const { port } = server.address();
const baseUrl = `http://127.0.0.1:${port}/harness.html`;

const profile = mkdtempSync(join(tmpdir(), 'kyber-touch-'));
const browser = spawn(chrome, [
    '--headless=new',
    '--no-sandbox',
    '--no-first-run',
    '--window-size=1280,900',
    '--remote-debugging-port=0',
    `--user-data-dir=${profile}`,
    'about:blank',
], { stdio: 'ignore' });

async function connect() {
    const file = join(profile, 'DevToolsActivePort');
    for (let i = 0; i < 600; i += 1) {
        const dp = existsSync(file) && readFileSync(file, 'utf8').split('\n')[0];
        if (dp) return `http://127.0.0.1:${dp}`;
        if (browser.exitCode !== null) throw new Error(`The browser stopped with code ${browser.exitCode}`);
        await sleep(100);
    }
    browser.kill();
    throw new Error('The browser did not start within 60 seconds');
}
const devtools = await connect();

async function openPage(width, height) {
    const target = await (await fetch(`${devtools}/json/new?about:blank`, { method: 'PUT' })).json();
    const socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolvePromise) => { socket.onopen = resolvePromise; });
    let id = 0;
    const waiting = new Map();
    const errors = [];
    socket.onmessage = ({ data }) => {
        const message = JSON.parse(data);
        if (message.id) waiting.get(message.id)?.(message.result || message.error);
        else if (message.method === 'Runtime.exceptionThrown') errors.push(JSON.stringify(message.params.exceptionDetails).slice(0, 400));
        else if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') errors.push(`${message.params.entry.text} ${message.params.entry.url || ''}`);
    };
    const send = (method, params = {}) => new Promise((resolvePromise) => {
        id += 1;
        waiting.set(id, resolvePromise);
        socket.send(JSON.stringify({ id, method, params }));
    });
    const page = {
        errors,
        send,
        async eval(expression) {
            const { result, exceptionDetails } = await send('Runtime.evaluate', {
                expression,
                awaitPromise: true,
                returnByValue: true,
                userGesture: true,
            });
            if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
            return result.value;
        },
        async until(expression, label = expression) {
            for (let i = 0; i < 80; i += 1) {
                if (await page.eval(expression).catch(() => false)) return;
                await sleep(50);
            }
            throw new Error(`Timed out: ${label}`);
        },
        async resize(w, h) {
            await send('Emulation.setDeviceMetricsOverride', {
                width: w,
                height: h,
                deviceScaleFactor: 2,
                mobile: true,
                screenOrientation: w >= h
                    ? { type: 'landscapePrimary', angle: 90 }
                    : { type: 'portraitPrimary', angle: 0 },
            });
            await send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
            await sleep(120);
        },
        async touch(type, points) {
            await send('Input.dispatchTouchEvent', {
                type,
                touchPoints: points.map((p) => ({
                    x: Math.round(p.x),
                    y: Math.round(p.y),
                    radiusX: 10,
                    radiusY: 10,
                    force: 1,
                    id: p.id,
                })),
            });
            await sleep(20);
        },
        async shot(name) {
            if (!shots) return;
            await sleep(200);
            const { data } = await send('Page.captureScreenshot', { format: 'png' });
            writeFileSync(join(shots, `${name}.png`), Buffer.from(data, 'base64'));
        },
        async close() {
            socket.close();
            await fetch(`${devtools}/json/close/${target.id}`, { method: 'PUT' }).catch(() => {});
        },
    };
    for (const domain of ['Runtime', 'Page', 'Log', 'Emulation']) await send(`${domain}.enable`);
    await page.resize(width, height);
    await send('Page.navigate', { url: baseUrl });
    await page.until('window.__ready === true', 'harness ready');
    await page.eval('document.fonts.ready');
    return page;
}

async function getControlRect(page, id) {
    return page.eval(`(() => {
        const el = document.querySelector('[data-touch-control="${id}"]');
        const r = el.getBoundingClientRect();
        return { x: r.left, y: r.top, w: r.width, h: r.height, cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
    })()`);
}

async function getFaceRect(page, index) {
    return page.eval(`(() => {
        const el = document.querySelector('[data-touch-button="${index}"]');
        const r = el.getBoundingClientRect();
        return { x: r.left, y: r.top, w: r.width, h: r.height, cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
    })()`);
}

async function readPad(page) {
    return page.eval(`(() => {
        const p = window.__touch.pad;
        if (!p) return null;
        return {
            id: p.id,
            index: p.index,
            connected: p.connected,
            mapping: p.mapping,
            timestamp: p.timestamp,
            isGamepad: p instanceof Gamepad,
            isButton: p.buttons[0] instanceof GamepadButton,
            axes: [...p.axes],
            buttons: p.buttons.map((b) => ({ pressed: b.pressed, touched: b.touched, value: b.value })),
        };
    })()`);
}

const tests = {
    async 'api, gamepad shape, target sizes, no blur and center clearance (844x390, 390x844, 1180x820)'() {
        const page = await openPage(844, 390);
        try {
            assert.equal(await page.eval('window.__touch.visible'), false);
            assert.equal(await readPad(page), null);

            await page.eval('window.__touch.show("gamepad")');
            assert.equal(await page.eval('window.__touch.visible'), true);

            const pad = await readPad(page);
            assert.equal(pad.id, 'Kyber touch controls (STANDARD GAMEPAD)');
            assert.equal(pad.index, 0);
            assert.equal(pad.connected, true);
            assert.equal(pad.mapping, 'standard');
            assert.equal(pad.isGamepad, true);
            assert.equal(pad.isButton, true);
            assert.equal(pad.axes.length, 4);
            assert.equal(pad.buttons.length, 17);
            assert.ok(typeof pad.timestamp === 'number' && pad.timestamp > 0);

            // Verify compatibility with gamepads.js shadow/present pattern (no Illegal invocation)
            const propsOk = await page.eval(`(() => {
                const p = window.__touch.pad;
                return p.vibrationActuator === null && Array.isArray(p.hapticActuators);
            })()`);
            assert.equal(propsOk, true);

            // Verify zero blur filters in computed styles across all touch elements
            const hasBlur = await page.eval(`(() => {
                for (const el of document.querySelectorAll('.touch-root, .touch-root *')) {
                    const s = getComputedStyle(el);
                    if ((s.filter && s.filter.includes('blur')) || (s.backdropFilter && s.backdropFilter.includes('blur'))) {
                        return el.className;
                    }
                }
                return null;
            })()`);
            assert.equal(hasBlur, null, 'no blur filters allowed');

            // Check layout invariants at all 3 viewports and capture base screenshots
            const viewports = [
                { name: 'landscape-844x390', w: 844, h: 390 },
                { name: 'portrait-390x844', w: 390, h: 844 },
                { name: 'tablet-1180x820', w: 1180, h: 820 },
            ];

            for (const vp of viewports) {
                await page.resize(vp.w, vp.h);
                await sleep(100);
                await page.shot(vp.name);

                const check = await page.eval(`(() => {
                    const w = ${vp.w};
                    const h = ${vp.h};
                    const issues = [];
                    const ctrls = [...document.querySelectorAll('[data-touch-control]')];
                    for (const el of ctrls) {
                        const r = el.getBoundingClientRect();
                        if (r.width < 43.5 || r.height < 43.5) {
                            issues.push(el.dataset.touchControl + ' too small: ' + r.width + 'x' + r.height);
                        }
                        if (r.left < -2 || r.top < -2 || r.right > w + 2 || r.bottom > h + 2) {
                            issues.push(el.dataset.touchControl + ' out of bounds: ' + JSON.stringify(r));
                        }
                    }
                    // Face buttons must individually be >= 44px
                    for (const fb of document.querySelectorAll('.touch-face-btn')) {
                        const r = fb.getBoundingClientRect();
                        if (r.width < 43.5 || r.height < 43.5) {
                            issues.push('face ' + fb.dataset.touchButton + ' too small: ' + r.width + 'x' + r.height);
                        }
                    }
                    // Center clearance check
                    const clear = w >= h
                        ? { x1: w * 0.34, y1: h * 0.20, x2: w * 0.66, y2: h * 0.78 }
                        : { x1: 0, y1: 0, x2: w, y2: w * (9 / 16) };
                    for (const el of ctrls) {
                        const r = el.getBoundingClientRect();
                        const overlaps = !(r.right <= clear.x1 || r.left >= clear.x2 || r.bottom <= clear.y1 || r.top >= clear.y2);
                        if (overlaps) {
                            issues.push(el.dataset.touchControl + ' overlaps protected video area at ' + w + 'x' + h);
                        }
                    }
                    return issues;
                })()`);
                assert.deepEqual(check, [], `Layout issues at ${vp.name}: ${check.join('; ')}`);
            }
            assert.deepEqual(page.errors, []);
        } finally {
            await page.close();
        }
    },

    async 'sticks: floating origin, dead zone, unit circle clamp, L3/R3 double-tap-hold and zero layout reads'() {
        const page = await openPage(844, 390);
        try {
            await page.eval('window.__touch.show("gamepad")');
            const ls = await getControlRect(page, 'lstick');
            const rs = await getControlRect(page, 'rstick');

            // Touch off-center inside the left stick zone: should float there and output (0, 0) initially
            const startX = ls.cx + 12;
            const startY = ls.cy - 10;
            await page.touch('touchStart', [{ id: 1, x: startX, y: startY }]);
            let pad = await readPad(page);
            assert.equal(pad.axes[0], 0);
            assert.equal(pad.axes[1], 0);

            // Tiny movement inside dead zone -> still 0
            await page.touch('touchMove', [{ id: 1, x: startX + 3, y: startY }]);
            pad = await readPad(page);
            assert.equal(pad.axes[0], 0);
            assert.equal(pad.axes[1], 0);

            // Spy on layout reads during pointermove
            await page.eval(`(() => {
                window.__layoutReads = 0;
                const origRect = Element.prototype.getBoundingClientRect;
                const origStyle = window.getComputedStyle;
                window.__restoreLayoutSpy = () => {
                    Element.prototype.getBoundingClientRect = origRect;
                    window.getComputedStyle = origStyle;
                };
                Element.prototype.getBoundingClientRect = function(...args) {
                    window.__layoutReads += 1;
                    return origRect.apply(this, args);
                };
                window.getComputedStyle = function(...args) {
                    window.__layoutReads += 1;
                    return origStyle.apply(this, args);
                };
            })()`);

            // Drag far diagonally (beyond stick radius) -> clamped to unit circle
            await page.touch('touchMove', [{ id: 1, x: startX + 120, y: startY - 120 }]);
            const layoutReads = await page.eval('window.__restoreLayoutSpy(); window.__layoutReads');
            assert.equal(layoutReads, 0, 'pointermove must perform zero layout reads');

            pad = await readPad(page);
            const mag = Math.hypot(pad.axes[0], pad.axes[1]);
            assert.ok(pad.axes[0] > 0.65 && pad.axes[1] < -0.65, `expected diagonal axes, got ${pad.axes}`);
            assert.ok(mag <= 1.0001 && mag >= 0.99, `expected unit circle clamp, got mag=${mag}`);

            // Release left stick
            await page.touch('touchEnd', []);
            pad = await readPad(page);
            assert.deepEqual(pad.axes, [0, 0, 0, 0]);

            // Double-tap and hold on left stick -> activates L3 (button 10) while allowing movement
            await page.touch('touchStart', [{ id: 2, x: ls.cx, y: ls.cy }]);
            await sleep(40);
            await page.touch('touchEnd', []);
            await sleep(70);
            await page.touch('touchStart', [{ id: 3, x: ls.cx, y: ls.cy }]);
            await page.touch('touchMove', [{ id: 3, x: ls.cx, y: ls.cy - 60 }]);
            pad = await readPad(page);
            assert.equal(pad.buttons[10].pressed, true, 'L3 should be pressed on double-tap-hold');
            assert.ok(pad.axes[1] < -0.8, 'left stick should still steer while L3 is held');
            await page.touch('touchEnd', []);
            pad = await readPad(page);
            assert.equal(pad.buttons[10].pressed, false, 'L3 must release on touchEnd');
            assert.equal(pad.axes[1], 0);

            // Double-tap and hold on right stick -> R3 (button 11) + axes[2]/axes[3]
            await page.touch('touchStart', [{ id: 4, x: rs.cx, y: rs.cy }]);
            await sleep(40);
            await page.touch('touchEnd', []);
            await sleep(70);
            await page.touch('touchStart', [{ id: 5, x: rs.cx, y: rs.cy }]);
            await page.touch('touchMove', [{ id: 5, x: rs.cx + 70, y: rs.cy }]);
            pad = await readPad(page);
            assert.equal(pad.buttons[11].pressed, true, 'R3 should be pressed');
            assert.ok(pad.axes[2] > 0.85, 'right stick X should be positive');
            await page.touch('touchEnd', []);
            pad = await readPad(page);
            assert.equal(pad.buttons[11].pressed, false);
            assert.equal(pad.axes[2], 0);

            assert.deepEqual(await page.eval('window.__leaked'), [], 'no touch leaked to stage');
            assert.deepEqual(page.errors, []);
        } finally {
            await page.close();
        }
    },

    async 'd-pad 8 directions slide and ABXY multi-touch + thumb bridge + active screenshot'() {
        const page = await openPage(844, 390);
        try {
            await page.eval('window.__touch.show("gamepad")');
            const dpad = await getControlRect(page, 'dpad');
            const r = dpad.w * 0.34;

            // Press Up, slide to Up-Right, slide to Right, slide to Down-Left
            await page.touch('touchStart', [{ id: 1, x: dpad.cx, y: dpad.cy - r }]);
            let pad = await readPad(page);
            assert.deepEqual([12, 13, 14, 15].map((i) => pad.buttons[i].pressed), [true, false, false, false], 'Up');

            await page.touch('touchMove', [{ id: 1, x: dpad.cx + r * 0.72, y: dpad.cy - r * 0.72 }]);
            pad = await readPad(page);
            assert.deepEqual([12, 13, 14, 15].map((i) => pad.buttons[i].pressed), [true, false, false, true], 'Up-Right diagonal');

            await page.touch('touchMove', [{ id: 1, x: dpad.cx + r, y: dpad.cy }]);
            pad = await readPad(page);
            assert.deepEqual([12, 13, 14, 15].map((i) => pad.buttons[i].pressed), [false, false, false, true], 'Right');

            await page.touch('touchMove', [{ id: 1, x: dpad.cx - r * 0.72, y: dpad.cy + r * 0.72 }]);
            pad = await readPad(page);
            assert.deepEqual([12, 13, 14, 15].map((i) => pad.buttons[i].pressed), [false, true, true, false], 'Down-Left diagonal');
            await page.touch('touchEnd', []);

            // ABXY: slide A -> B, then thumb bridge midpoint between A and B
            const btnA = await getFaceRect(page, 0);
            const btnB = await getFaceRect(page, 1);
            const btnX = await getFaceRect(page, 2);
            const btnY = await getFaceRect(page, 3);

            await page.touch('touchStart', [{ id: 2, x: btnA.cx, y: btnA.cy }]);
            pad = await readPad(page);
            assert.deepEqual([0, 1, 2, 3].map((i) => pad.buttons[i].pressed), [true, false, false, false], 'A only');

            await page.touch('touchMove', [{ id: 2, x: (btnA.cx + btnB.cx) / 2, y: (btnA.cy + btnB.cy) / 2 }]);
            pad = await readPad(page);
            assert.deepEqual([0, 1, 2, 3].map((i) => pad.buttons[i].pressed), [true, true, false, false], 'A+B thumb bridge');

            await page.touch('touchMove', [{ id: 2, x: btnB.cx, y: btnB.cy }]);
            pad = await readPad(page);
            assert.deepEqual([0, 1, 2, 3].map((i) => pad.buttons[i].pressed), [false, true, false, false], 'B only');
            await page.touch('touchEnd', []);

            // Multi-touch: two separate fingers on A and Y simultaneously, plus Left Stick deflected & LT held!
            const ls = await getControlRect(page, 'lstick');
            const lt = await getControlRect(page, 'lt');
            await page.touch('touchStart', [{ id: 10, x: ls.cx, y: ls.cy }]);
            await page.touch('touchMove', [{ id: 10, x: ls.cx + 32, y: ls.cy - 22 }]);
            await page.touch('touchStart', [
                { id: 10, x: ls.cx + 32, y: ls.cy - 22 },
                { id: 11, x: lt.cx, y: lt.cy },
            ]);
            await page.touch('touchStart', [
                { id: 10, x: ls.cx + 32, y: ls.cy - 22 },
                { id: 11, x: lt.cx, y: lt.cy },
                { id: 12, x: btnA.cx, y: btnA.cy },
            ]);
            await page.touch('touchStart', [
                { id: 10, x: ls.cx + 32, y: ls.cy - 22 },
                { id: 11, x: lt.cx, y: lt.cy },
                { id: 12, x: btnA.cx, y: btnA.cy },
                { id: 13, x: btnX.cx, y: btnX.cy },
            ]);
            pad = await readPad(page);
            assert.ok(pad.axes[0] > 0.5 && pad.axes[1] < -0.3, 'left stick active in multi-touch');
            assert.equal(pad.buttons[6].pressed, true, 'LT active in multi-touch');
            assert.equal(pad.buttons[0].pressed, true, 'A active in multi-touch');
            assert.equal(pad.buttons[2].pressed, true, 'X active in multi-touch');
            assert.equal(pad.buttons[3].pressed, false, 'Y not pressed');

            await page.shot('landscape-844x390-active');
            await page.touch('touchEnd', []);

            // Multi-touch: L3 double-tap-hold + D-pad Up-Right diagonal + RB held!
            const rb = await getControlRect(page, 'rb');
            await page.touch('touchStart', [{ id: 15, x: ls.cx, y: ls.cy }]);
            await sleep(40);
            await page.touch('touchEnd', []);
            await sleep(70);
            await page.touch('touchStart', [{ id: 16, x: ls.cx, y: ls.cy }]);
            await page.touch('touchMove', [{ id: 16, x: ls.cx, y: ls.cy - 26 }]);
            await page.touch('touchStart', [
                { id: 16, x: ls.cx, y: ls.cy - 26 },
                { id: 17, x: dpad.cx + r * 0.72, y: dpad.cy - r * 0.72 },
                { id: 18, x: rb.cx, y: rb.cy },
            ]);
            pad = await readPad(page);
            assert.equal(pad.buttons[10].pressed, true, 'L3 active');
            assert.equal(pad.buttons[12].pressed && pad.buttons[15].pressed, true, 'D-pad Up-Right active');
            assert.equal(pad.buttons[5].pressed, true, 'RB active');
            await page.shot('landscape-844x390-dpad-l3');
            await page.touch('touchEnd', []);

            // Test release on touchCancel (pointercancel)
            await page.touch('touchStart', [
                { id: 10, x: ls.cx, y: ls.cy },
                { id: 11, x: lt.cx, y: lt.cy },
                { id: 12, x: btnA.cx, y: btnA.cy },
            ]);
            await page.touch('touchMove', [
                { id: 10, x: ls.cx + 32, y: ls.cy - 22 },
                { id: 11, x: lt.cx, y: lt.cy },
                { id: 12, x: btnA.cx, y: btnA.cy },
            ]);
            await page.touch('touchCancel', []);
            pad = await readPad(page);
            assert.deepEqual(pad.axes, [0, 0, 0, 0], 'axes released on touchCancel');
            assert.equal(pad.buttons.some((b) => b.pressed), false, 'all buttons released on touchCancel');

            // Test discrete shoulders, system buttons, onMenu and onKeyboard
            for (const [ctrlId, btnIdx] of [['lb', 4], ['rb', 5], ['rt', 7], ['select', 8], ['start', 9], ['guide', 16]]) {
                const rCtrl = await getControlRect(page, ctrlId);
                await page.touch('touchStart', [{ id: 20, x: rCtrl.cx, y: rCtrl.cy }]);
                pad = await readPad(page);
                assert.equal(pad.buttons[btnIdx].pressed, true, `${ctrlId} must press button ${btnIdx}`);
                await page.touch('touchEnd', []);
                pad = await readPad(page);
                assert.equal(pad.buttons[btnIdx].pressed, false, `${ctrlId} must release button ${btnIdx}`);
            }

            const menuR = await getControlRect(page, 'menu');
            await page.touch('touchStart', [{ id: 21, x: menuR.cx, y: menuR.cy }]);
            await page.touch('touchEnd', []);
            assert.equal(await page.eval('window.__menuCount'), 1, 'onMenu callback invoked');

            const kbR = await getControlRect(page, 'keyboard');
            await page.touch('touchStart', [{ id: 22, x: kbR.cx, y: kbR.cy }]);
            await page.touch('touchEnd', []);
            assert.equal(await page.eval('window.__keyboardCount'), 1, 'onKeyboard callback invoked');

            // Test release on window blur and hide()
            await page.touch('touchStart', [{ id: 23, x: btnY.cx, y: btnY.cy }]);
            assert.equal((await readPad(page)).buttons[3].pressed, true);
            await page.eval('window.dispatchEvent(new Event("blur"))');
            assert.equal((await readPad(page)).buttons[3].pressed, false, 'blur must release buttons');
            await page.touch('touchEnd', []);

            await page.touch('touchStart', [{ id: 24, x: btnY.cx, y: btnY.cy }]);
            assert.equal((await readPad(page)).buttons[3].pressed, true);
            await page.eval('window.__touch.hide()');
            assert.equal(await page.eval('window.__touch.visible'), false);
            assert.equal(await readPad(page), null);
            await page.eval('window.__touch.show("gamepad")');
            assert.equal((await readPad(page)).buttons[3].pressed, false, 'hide must release buttons');
            await page.touch('touchEnd', []);

            assert.deepEqual(await page.eval('window.__leaked'), []);
            assert.deepEqual(page.errors, []);
        } finally {
            await page.close();
        }
    },

    async 'edit mode: drag, +/- resize, pinch resize, per-orientation persistence and reset'() {
        const page = await openPage(844, 390);
        try {
            await page.eval('window.__touch.show("gamepad"); window.__touch.edit(true);');
            const dpadBefore = await getControlRect(page, 'dpad');

            // Drag D-pad to the right by 45px and up by 25px
            await page.touch('touchStart', [{ id: 1, x: dpadBefore.cx, y: dpadBefore.cy }]);
            await page.touch('touchMove', [{ id: 1, x: dpadBefore.cx + 45, y: dpadBefore.cy - 25 }]);
            await page.touch('touchEnd', []);

            const dpadMoved = await getControlRect(page, 'dpad');
            assert.ok(dpadMoved.cx > dpadBefore.cx + 35, `expected D-pad X to move right (${dpadBefore.cx} -> ${dpadMoved.cx})`);
            assert.ok(dpadMoved.cy < dpadBefore.cy - 15, `expected D-pad Y to move up (${dpadBefore.cy} -> ${dpadMoved.cy})`);

            // Tap + button on edit toolbar to grow selected control
            const plusRect = await page.eval(`(() => {
                const r = document.querySelector('[aria-label="Increase size"]').getBoundingClientRect();
                return { cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
            })()`);
            await page.touch('touchStart', [{ id: 2, x: plusRect.cx, y: plusRect.cy }]);
            await page.touch('touchEnd', []);
            const dpadBigger = await getControlRect(page, 'dpad');
            assert.ok(dpadBigger.w > dpadMoved.w + 6, `expected D-pad to grow (${dpadMoved.w} -> ${dpadBigger.w})`);

            await page.shot('landscape-844x390-edit');

            // Pinch to resize D-pad larger still
            await page.touch('touchStart', [
                { id: 3, x: dpadBigger.cx - 25, y: dpadBigger.cy },
                { id: 4, x: dpadBigger.cx + 25, y: dpadBigger.cy },
            ]);
            await page.touch('touchMove', [
                { id: 3, x: dpadBigger.cx - 35, y: dpadBigger.cy },
                { id: 4, x: dpadBigger.cx + 35, y: dpadBigger.cy },
            ]);
            await page.touch('touchEnd', []);
            const dpadPinched = await getControlRect(page, 'dpad');
            assert.ok(dpadPinched.w > dpadBigger.w + 8, `expected pinch to grow D-pad (${dpadBigger.w} -> ${dpadPinched.w})`);

            // Tap Done button
            const doneRect = await page.eval(`(() => {
                const r = document.querySelector('.touch-edit-done').getBoundingClientRect();
                return { cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
            })()`);
            await page.touch('touchStart', [{ id: 5, x: doneRect.cx, y: doneRect.cy }]);
            await page.touch('touchEnd', []);

            // Check persisted storage holds fractions in [0, 1] per orientation
            const stored = await page.eval('window.__storeData');
            assert.ok(stored && stored.layout && stored.layout.landscape && stored.layout.portrait);
            assert.ok(stored.layout.landscape.dpad.x > 0.27 && stored.layout.landscape.dpad.x < 0.4);
            assert.ok(stored.layout.landscape.dpad.scale > 1.15);

            // Re-instantiate TouchControls with same storage and confirm persistence!
            await page.eval('window.__createControls(); window.__touch.show("gamepad");');
            await sleep(80);
            const dpadRestored = await getControlRect(page, 'dpad');
            assert.ok(Math.abs(dpadRestored.cx - dpadPinched.cx) <= 3, 'restored X should match saved X');
            assert.ok(Math.abs(dpadRestored.w - dpadPinched.w) <= 3, 'restored width should match saved width');

            // Verify portrait orientation edit screenshot & independent persistence
            await page.resize(390, 844);
            await page.eval('window.__touch.edit(true)');
            await sleep(80);
            await page.shot('portrait-390x844-edit');

            // Reset in landscape restores defaults
            await page.resize(844, 390);
            const resetRect = await page.eval(`(() => {
                const r = document.querySelector('.touch-edit-reset').getBoundingClientRect();
                return { cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
            })()`);
            await page.touch('touchStart', [{ id: 6, x: resetRect.cx, y: resetRect.cy }]);
            await page.touch('touchEnd', []);
            const dpadReset = await getControlRect(page, 'dpad');
            assert.ok(Math.abs(dpadReset.cx - dpadBefore.cx) <= 2, 'Reset should restore default X');
            assert.ok(Math.abs(dpadReset.w - dpadBefore.w) <= 2, 'Reset should restore default size');

            assert.deepEqual(page.errors, []);
        } finally {
            await page.close();
        }
    },

    async 'mouse mode: move, left tap, right two-finger tap, two-finger scroll and double-tap drag'() {
        const page = await openPage(844, 390);
        try {
            await page.eval('window.__touch.show("mouse"); window.__mouseEvents = [];');
            assert.equal(await page.eval('window.__touch.visible'), true);
            assert.equal(await readPad(page), null, 'pad must be null in mouse mode');

            await page.shot('landscape-844x390-mouse');

            // Verify portrait mouse layout too
            await page.resize(390, 844);
            await page.shot('portrait-390x844-mouse');
            await page.resize(844, 390);

            // 1. One-finger move
            await page.touch('touchStart', [{ id: 1, x: 300, y: 200 }]);
            await page.touch('touchMove', [{ id: 1, x: 340, y: 225 }]);
            await page.touch('touchMove', [{ id: 1, x: 370, y: 210 }]);
            await page.touch('touchEnd', []);
            let evs = await page.eval('window.__mouseEvents.splice(0)');
            const moves = evs.filter((e) => e.type === 'move');
            assert.ok(moves.length >= 2, 'expected move events');
            assert.equal(moves[0].isPointerEvent && moves[0].isMouseEvent, true, 'real PointerEvent/MouseEvent');
            const totalDx = moves.reduce((s, e) => s + e.dx, 0);
            const totalDy = moves.reduce((s, e) => s + e.dy, 0);
            assert.ok(totalDx >= 60 && totalDy >= 5, `expected dx~70 dy~10, got dx=${totalDx} dy=${totalDy}`);

            // 2. Single tap -> left click
            await page.touch('touchStart', [{ id: 2, x: 400, y: 200 }]);
            await sleep(40);
            await page.touch('touchEnd', []);
            evs = await page.eval('window.__mouseEvents.splice(0)');
            assert.deepEqual(evs.map((e) => [e.type, e.button]), [['down', 0], ['up', 0]], 'single tap -> left click');

            // 3. Double tap and hold -> drag
            await sleep(360);
            await page.touch('touchStart', [{ id: 3, x: 420, y: 210 }]);
            await sleep(40);
            await page.touch('touchEnd', []);
            await sleep(70);
            await page.touch('touchStart', [{ id: 4, x: 422, y: 210 }]);
            await page.touch('touchMove', [{ id: 4, x: 482, y: 240 }]);
            await page.touch('touchEnd', []);
            evs = await page.eval('window.__mouseEvents.splice(0)');
            // First tap emits down/up(0); second touch emits down(0), move(buttons=1), up(0)
            const dragMove = evs.find((e) => e.type === 'move');
            assert.ok(dragMove && dragMove.buttons === 1 && dragMove.dx > 20, `expected drag move with buttons=1, got ${JSON.stringify(evs)}`);
            assert.deepEqual(evs.slice(-1).map((e) => [e.type, e.button]), [['up', 0]], 'drag ends with up(0)');

            // 4. Two-finger tap -> right click
            await sleep(360);
            await page.touch('touchStart', [
                { id: 5, x: 400, y: 200 },
                { id: 6, x: 460, y: 200 },
            ]);
            await sleep(50);
            await page.touch('touchEnd', []);
            evs = await page.eval('window.__mouseEvents.splice(0)');
            assert.deepEqual(evs.map((e) => [e.type, e.button]), [['down', 2], ['up', 2]], 'two-finger tap -> right click');

            // 5. Two-finger drag -> scroll (wheel)
            await page.touch('touchStart', [
                { id: 7, x: 400, y: 240 },
                { id: 8, x: 460, y: 240 },
            ]);
            await page.touch('touchMove', [
                { id: 7, x: 400, y: 200 },
                { id: 8, x: 460, y: 200 },
            ]);
            await page.touch('touchMove', [
                { id: 7, x: 400, y: 160 },
                { id: 8, x: 460, y: 160 },
            ]);
            await page.touch('touchEnd', []);
            evs = await page.eval('window.__mouseEvents.splice(0)');
            const wheels = evs.filter((e) => e.type === 'wheel');
            assert.ok(wheels.length >= 1, `expected wheel events, got ${JSON.stringify(evs)}`);
            assert.equal(wheels[0].isWheelEvent, true, 'real WheelEvent');
            assert.ok(wheels.reduce((s, e) => s + e.dy, 0) > 20, 'swiping up scrolls down (positive deltaY)');

            assert.deepEqual(await page.eval('window.__leaked'), []);
            assert.deepEqual(page.errors, []);
        } finally {
            await page.close();
        }
    },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
    try {
        await fn();
        console.log(`ok    ${name}`);
    } catch (error) {
        failed += 1;
        console.log(`FAIL  ${name}\n      ${error.stack}`);
    }
}

browser.kill();
server.close();
await sleep(400);
rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
process.exit(failed ? 1 : 0);
