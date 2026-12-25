/*
 * Adding games that come from no store, and changing them. Used by the hub, the web client and
 * the desktop client.
 *
 * The page provides: api, button(label, action, ...), toast(text), list (the class of a column
 * of buttons), close(), changed(), ask({ title, action, value, empty }) -> text or null,
 * browse(), canBrowse, and maybe focus(root) for controllers and sendChunk to upload files.
 */

const node = (tag, className, text) => {
    const made = document.createElement(tag);
    if (className) made.className = className;
    if (text !== undefined) made.textContent = text;
    return made;
};

function size(value) {
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
    return `${value.toFixed(value < 10 && i > 2 ? 1 : 0)} ${units[i]}`;
}

/** ``windows:Program Files/Game/game.exe`` as it is shown. */
const shown = (reference) => reference.replace(/^[a-z]+:/, '');

export function createAdded(root, page) {
    const { api, button, toast } = page;
    let timer;
    let screen = 0;
    let control = null;
    let drawn = '';
    let before = new Map();

    const attempt = async (task) => {
        try {
            return await task() ?? true;
        } catch (error) {
            toast(error.message === 'Not found' ? 'Update the server to add games.' : error.message);
            return null;
        }
    };

    /** Ask for something that takes a while. Its end is announced, even when it comes at once. */
    const begin = async (path, body) => {
        const job = await attempt(() => api('POST', path, body));
        if (job) before.set(job.id, false);
        return job;
    };

    const column = (...children) => {
        const list = node('div', page.list);
        list.append(...children.filter(Boolean));
        return list;
    };

    /** Replace the panel, and keep the focus where it was when it is the same screen. */
    function draw(...children) {
        const at = [...root.querySelectorAll('button')].indexOf(document.activeElement);
        const scroll = root.scrollTop;
        root.replaceChildren(...children.filter(Boolean));
        const buttons = root.querySelectorAll('button');
        if (at >= 0) buttons[Math.min(at, buttons.length - 1)]?.focus();
        root.scrollTop = scroll;
    }

    function leave() {
        clearTimeout(timer);
        screen += 1;
        drawn = '';
        return screen;
    }

    // --- Adding ------------------------------------------------------------------------

    function open() {
        const own = leave();
        draw(node('h2', '', 'Add a game'), node('p', '', 'Reading the downloads'));
        refresh(own, true);
    }

    async function refresh(own, first = false) {
        const data = await api('GET', '/api/added').catch((error) => ({ error: error.message }));
        if (own !== screen) return;
        if (data.error) {
            if (first) draw(node('h2', '', 'Add a game'), node('p', '', data.error), column(button('Done', page.close)));
        } else {
            for (const job of data.jobs) {
                if (job.done && !job.error && before.get(job.id) === false) {
                    toast(job.action === 'install' ? `${job.name} is in your library` : `${job.name} was downloaded`);
                    page.changed();
                }
            }
            before = new Map(data.jobs.map((job) => [job.id, job.done]));
            show(data, first);
        }
        const active = data.jobs?.some((job) => !job.done) || data.downloads?.some((file) => file.partial);
        timer = setTimeout(() => refresh(own), active ? 1000 : 4000);
    }

    function show(data, first) {
        const signature = JSON.stringify([data.downloads.map((f) => [f.name, f.partial, f.partial ? 0 : f.size]),
            data.jobs.map((j) => [j.id, j.error, j.done]), Boolean(control)]);
        if (signature === drawn) {
            for (const job of data.jobs) progress(job.id, job.step, job.progress);
            for (const file of data.downloads) if (file.partial) progress(`file:${file.name}`, `Downloading in the browser, ${size(file.size)}`, 0);
            return;
        }
        drawn = signature;
        const jobs = data.jobs.filter((job) => job.error || !job.done);
        const busy = data.downloads.filter((file) => file.partial);
        const files = data.downloads.filter((file) => file.installable);
        draw(
            node('h2', '', 'Add a game'),
            node('p', '', 'For games that are in no store: an archive, an installer for Windows, or a program for Linux.'),
            column(
                page.canBrowse && button('Find it with the browser', page.browse, { class: 'k-btn primary' }),
                button('Download from a link', link),
                page.sendChunk && !control && button('Upload a file from this device', upload),
                button('Use a folder that is on the server', openFolders)),
            (jobs.length || busy.length || control) && node('h3', '', 'In progress'),
            control && row('upload', control.name, control.text || 'Uploading', control.value || 0, () => control.abort()),
            ...jobs.map((job) => row(job.id, job.name, job.error || job.step, job.error ? null : job.progress,
                () => attempt(() => api('POST', '/api/added/cancel', { id: job.id })).then(again), job.error)),
            ...busy.map((file) => row(`file:${file.name}`, file.title, `Downloading in the browser, ${size(file.size)}`, 0)),
            files.length > 0 && node('h3', '', 'Ready to install'),
            ...files.map((file) => {
                const line = node('div', 'added-row');
                const text = node('div', 'added-text');
                text.append(node('b', '', file.name), node('span', '', size(file.size)));
                const actions = node('div', 'added-actions');
                actions.append(button('Install', () => install(file), { class: 'k-btn primary' }), button('Delete', () => removeFile(file)));
                line.append(text, actions);
                return line;
            }),
            column(button('Done', page.close)));
        if (first) page.focus?.(root);
    }

    const again = () => { const own = leave(); return refresh(own); };

    function row(id, name, text, value, cancel, error) {
        const line = node('div', 'added-row');
        line.dataset.job = id;
        const box = node('div', 'added-text');
        box.append(node('b', '', name), node('span', error ? 'k-error' : '', text));
        if (value !== null && !error) {
            const bar = node('progress');
            bar.max = 100;
            if (value) bar.value = value;
            box.append(bar);
        }
        line.append(box);
        if (cancel) line.append(button(error ? 'Dismiss' : 'Cancel', cancel));
        return line;
    }

    function progress(id, text, value) {
        const line = root.querySelector(`[data-job="${CSS.escape(id)}"]`);
        if (!line) return;
        line.querySelector('span').textContent = text;
        const bar = line.querySelector('progress');
        if (bar && value) bar.value = value;
    }

    async function link() {
        const url = await page.ask({ title: 'Link to the file of the game', action: 'Download', value: '' });
        if (url && await begin('/api/added/download', { url })) again();
    }

    async function install(file) {
        const games = (await attempt(() => api('GET', '/api/library')))?.games.filter((g) => g.store === 'own') || [];
        const name = await page.ask({ title: 'Name of the game', action: 'Install', value: file.title });
        if (!name) return;
        const known = games.find((g) => g.name.toLowerCase() === name.toLowerCase());
        if (known && !await window.couchlaneAsk({
            title: `Update ${known.name}?`, action: 'Update',
            text: 'It is already in your library. Its files are replaced by the new ones, and the others stay, such as saves.',
        })) return;
        if (await begin('/api/added/install', known ? { file: file.name, update: known.id } : { file: file.name, name })) {
            page.changed();
            again();
        }
    }

    async function removeFile(file) {
        if (!await window.couchlaneAsk({ title: 'Delete this download?', text: `${file.name} will be deleted for good. Installed games stay.`, action: 'Delete', danger: true })) return;
        await attempt(() => api('POST', '/api/added/delete-download', { name: file.name }));
        again();
    }

    async function openFolders() {
        const own = leave();
        draw(node('h2', '', 'Folders on the server'), node('p', '', 'Looking for games'), column(button('Back', open)));
        const data = await attempt(() => api('GET', '/api/added/folders'));
        if (own !== screen) return;
        const found = data?.folders || [];
        draw(node('h2', '', 'Folders on the server'),
            node('p', '', found.length ? 'The files stay where they are.' : 'There is no other folder with a game. Put one next to the others in the games folder of the server.'),
            column(...found.map((folder) => button(folder.name, async () => {
                const name = await page.ask({ title: 'Name of the game', action: 'Add', value: folder.title });
                if (name && await begin('/api/added/adopt', { folder: folder.name, name })) open();
            })), button('Back', open)));
        page.focus?.(root);
    }

    /** Let the user choose a file of this device. */
    const choose = (accept) => new Promise((resolve) => {
        const picker = node('input');
        picker.type = 'file';
        if (accept) picker.accept = accept;
        picker.addEventListener('change', () => resolve(picker.files[0]));
        picker.addEventListener('cancel', () => resolve(null));
        picker.click();
    });

    const sendFile = (file, signal, sent, update) => Object.assign(Object.create(window.RomManager.prototype), {
        transport: { api, sendChunk: page.sendChunk },
    }).sendFile(file, '@downloads', signal, sent, update);

    async function sendCover(id, file) {
        const { filename } = await sendFile(file, new AbortController().signal, { sent: 0 }, () => {});
        await api('POST', '/api/added/cover', { id, file: filename });
    }

    async function upload() {
        const file = await choose();
        if (!file || control) return;
        control = Object.assign(new AbortController(), { name: file.name });
        const own = control;
        again();
        const sent = { sent: 0 };
        const started = performance.now();
        try {
            await sendFile(file, own.signal, sent, () => {
                const speed = sent.sent / Math.max(0.5, (performance.now() - started) / 1000);
                own.value = 100 * sent.sent / file.size;
                own.text = `Uploading, ${size(sent.sent)} of ${size(file.size)}, ${size(speed)}/s`;
                progress('upload', own.text, own.value);
            });
            toast(`${file.name} was uploaded`);
        } catch (error) {
            toast(own.signal.aborted ? 'Upload cancelled' : error.message);
        } finally {
            control = null;
            if (root.isConnected && drawn) again();
        }
    }

    // --- Changing ------------------------------------------------------------------------

    async function manage(game) {
        const own = leave();
        draw(node('h2', '', game.name), node('p', '', 'Looking at its files'));
        const data = await attempt(() => api('GET', `/api/added/game?id=${encodeURIComponent(game.id)}`));
        if (own !== screen) return;
        if (!data) { page.close(); return; }
        const change = async (values) => {
            const done = await attempt(() => api('POST', '/api/added/change', { id: game.id, ...values }));
            if (done) page.changed();
            return done;
        };
        const redo = (name = data.name) => manage({ ...game, name });
        const programs = data.programs.filter((p) => !p.installer);
        const setups = data.programs.filter((p) => p.installer);
        const choice = (program) => {
            const made = button(shown(program.path), async () => { if (await change({ program: program.path })) redo(); }, { class: 'k-btn member' });
            made.classList.add('member');
            made.setAttribute('aria-pressed', String(program.path === data.program && !data.setup));
            return made;
        };
        const likely = programs.filter((p) => p.likely || p.path === data.program).slice(0, 8);
        const others = programs.filter((p) => !likely.includes(p));
        const more = others.length > 0 && button(`Show ${others.length} more`, () => { more.replaceWith(...others.map(choice)); });
        draw(node('h2', '', data.name),
            data.setup ? node('p', '', `Play opens its installer: ${shown(data.setup)}`) : node('p', '', data.folder ? `Its files are in the folder ${data.folder}.` : 'The program that Play starts:'),
            column(...likely.map(choice), more,
                data.setup && button('It is already installed, forget the installer', async () => { if (await change({ setup: '' })) redo(); })),
            node('h3', '', 'More'),
            column(
                button(data.arguments ? `Options: ${data.arguments}` : 'Start it with options', async () => {
                    const text = await page.ask({ title: 'Options for the program, such as -windowed', action: 'Save', value: data.arguments, empty: true });
                    if (text !== null && await change({ arguments: text })) redo();
                }),
                ...setups.filter((p) => p.path !== data.setup).slice(0, 5).map((p) => button(`Run the installer ${shown(p.path)}`, async () => { if (await change({ setup: p.path })) redo(); })),
                button('Rename', async () => {
                    const name = await page.ask({ title: 'Name of the game', action: 'Rename', value: data.name });
                    if (name && await change({ name })) redo(name);
                }),
                page.sendChunk && button('Choose a cover', async () => {
                    const file = await choose('image/png,image/jpeg,image/webp');
                    if (file && await attempt(() => sendCover(game.id, file))) { toast('The cover was changed'); page.changed(); }
                }),
                button('Remove from the library', async () => {
                    if (!await window.couchlaneAsk({
                        title: `Remove ${data.name}?`, action: 'Remove', danger: true,
                        text: data.folder ? `The files in ${data.folder} stay on the server. What it saved in its own Windows is deleted.`
                            : 'The game is deleted from the server, with the saves that are in its folder.',
                    })) return;
                    if (await attempt(() => api('POST', '/api/added/remove', { id: game.id }))) { page.changed(); page.close(); }
                }, { class: 'k-btn danger' }),
                button('Done', page.close)));
        if (!root.contains(document.activeElement)) page.focus?.(root);
    }

    return { open, manage, stop: leave, uploading: () => Boolean(control) };
}
