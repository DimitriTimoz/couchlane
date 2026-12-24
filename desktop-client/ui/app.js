/* The interface of the desktop client. Everything about the network is done in Rust. */
(function () {
    'use strict';

    const { invoke } = window.__TAURI__.core;
    const $ = (id) => document.getElementById(id);
    let data = { servers: [], settings: {}, native: false };
    let playing = null;

    const messageOf = (error) => (typeof error === 'string' ? error : error?.message || 'Something went wrong.');

    function say(text, isError = false) {
        $('status').textContent = text;
        $('status').classList.toggle('k-error', isError);
    }

    function make(tag, className, text) {
        const node = document.createElement(tag);
        node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function button(label, onClick, extra = '') {
        const node = make('button', `k-btn ${extra}`, label);
        node.type = 'button';
        node.addEventListener('click', onClick);
        return node;
    }

    // --- Certificates -----------------------------------------------------------

    /** Run a call. When the certificate is unknown, ask about it and try once more. */
    async function call(server, command, args = {}) {
        try {
            return await invoke(command, { id: server.id, ...args });
        } catch (error) {
            if (error?.kind !== 'untrusted') throw error;
            if (!await trust(server, error)) throw 'The certificate was not accepted.';
            return invoke(command, { id: server.id, ...args });
        }
    }

    async function trust(server, { certificate, changed }) {
        const accepted = await window.kyberAsk({
            title: changed ? 'The certificate has changed' : `Is this ${server.name}?`,
            text: (changed
                ? 'This happens when the server was reinstalled or its certificate renewed. Otherwise, someone may be intercepting the connection. '
                : 'This server uses its own certificate, which is normal at home. To be sure, compare it with the output of "kyber-gaming doctor" on the server. ')
                + `Fingerprint: ${certificate.fingerprint}`,
            action: changed ? 'Trust the new certificate' : 'Trust this server', danger: changed,
        });
        if (!accepted) return false;
        await invoke('trust_certificate', { id: server.id, fingerprint: certificate.fingerprint, publicKey: certificate.public_key });
        return true;
    }

    // --- Servers --------------------------------------------------------------------

    async function refresh() {
        data = await invoke('overview');
        $('version').textContent = `Version ${data.version}`;
        $('servers').replaceChildren(...data.servers.map(card));
        if (!data.servers.length) {
            $('servers').append(make('div', 'empty', 'No server yet. Add the address of your Kyber Gaming server, or pick one found on this network.'));
        }
        scan();
    }

    function card(server) {
        const node = make('div', 'server');
        const text = make('div', 'server-text');
        const detail = make('div', 'server-detail', server.address);
        text.append(make('div', 'server-name', server.name), detail);
        const play = button('Play', () => start(server), 'primary');
        play.disabled = Boolean(playing);
        node.append(text, button('ROMs', () => openLibrary(server)), button('Edit', () => editServer(server)), play);
        invoke('ping', { id: server.id }).then((ms) => {
            detail.textContent = `${server.address}, ${ms.toFixed(0)} ms`;
            detail.classList.add('online');
        }).catch((error) => {
            detail.textContent = `${server.address}, ${error?.kind === 'untrusted' ? (error.changed ? 'certificate changed' : 'online, not verified yet') : 'offline'}`;
        });
        return node;
    }

    async function start(server) {
        if (playing) return;
        if (!server.has_password) {
            editServer(server, 'Enter the password of this server.');
            return;
        }
        playing = server.id;
        for (const node of document.querySelectorAll('.server .primary')) node.disabled = true;
        say(`Opening ${server.name}`);
        try {
            await call(server, 'play');
            say('');
        } catch (error) {
            if (error?.kind === 'login') editServer(server, messageOf(error));
            say(messageOf(error), true);
        } finally {
            playing = null;
            refresh();
        }
    }

    let editing = null;
    function editServer(server, error = '') {
        editing = server?.id ?? null;
        $('serverHeading').textContent = editing ? server.name : 'Add a server';
        $('address').value = server?.address ?? '';
        $('name').value = server?.name ?? '';
        $('user').value = server?.user ?? 'gamer';
        $('password').value = '';
        $('password').placeholder = server?.has_password ? 'Saved' : 'Shown in the log of the server at its first start';
        $('serverError').textContent = error;
        $('serverDelete').hidden = !editing;
        $('serverDialog').showModal();
        (server?.address ? $('password') : $('address')).focus();
    }

    $('serverForm').addEventListener('submit', async (event) => {
        event.preventDefault();
        try {
            await invoke('save_server', {
                id: editing, name: $('name').value, address: $('address').value,
                user: $('user').value, password: $('password').value,
            });
            $('serverDialog').close();
            say('');
            refresh();
        } catch (error) {
            $('serverError').textContent = messageOf(error);
        }
    });

    $('serverDelete').addEventListener('click', async () => {
        const id = editing;
        $('serverDialog').close();
        const server = data.servers.find((s) => s.id === id);
        if (!await window.kyberAsk({
            title: `Remove ${server.name}?`, text: 'Only this entry is removed. Nothing changes on the server.', action: 'Remove', danger: true,
        })) return;
        await invoke('delete_server', { id }).catch((error) => say(messageOf(error), true));
        refresh();
    });

    async function scan() {
        const found = await invoke('scan').catch(() => []);
        const known = new Set(data.servers.map((server) => server.address));
        const fresh = found.filter((server) => !known.has(server.address));
        $('nearby').hidden = !fresh.length;
        $('found').replaceChildren(...fresh.map((server) => {
            const node = make('div', 'server');
            const text = make('div', 'server-text');
            text.append(make('div', 'server-name', server.name), make('div', 'server-detail', server.address));
            node.append(text, button('Add', () => editServer(server)));
            return node;
        }));
    }

    // --- Settings -----------------------------------------------------------------------

    $('openSettings').addEventListener('click', () => {
        const fields = $('settingsForm').elements;
        for (const [name, value] of Object.entries(data.settings)) {
            const field = fields[name];
            if (!field) continue;
            if (![...field.options].some((option) => option.value === String(value))) field.add(new Option(value, value));
            field.value = String(value);
        }
        $('playerField').hidden = !data.native;
        $('noNative').hidden = data.native;
        $('settingsDialog').showModal();
    });

    $('settingsForm').addEventListener('submit', async (event) => {
        event.preventDefault();
        const settings = { ...data.settings, ...Object.fromEntries(new FormData($('settingsForm'))) };
        try {
            await invoke('save_settings', { settings });
            data.settings = (await invoke('overview')).settings;
            $('settingsDialog').close();
        } catch (error) {
            say(messageOf(error), true);
        }
    });

    // --- ROM library -----------------------------------------------------------------------

    let library = null;
    function openLibrary(server) {
        if (!server.has_password) {
            editServer(server, 'Enter the password of this server.');
            return;
        }
        // Keep an upload in progress when the same library is opened again.
        if (library?.server === server.id && library.manager.upload) {
            show('libraryView');
            return;
        }
        if (library?.manager.upload) {
            say('Wait for the upload to the other server to finish.', true);
            return;
        }
        const fail = (error) => {
            const failure = new Error(messageOf(error));
            failure.refused = error?.kind !== 'unreachable';
            throw failure;
        };
        const manager = new window.RomManager($('roms'), {
            api: (method, path, body = null) => call(server, 'api', { method, path, body }).catch(fail),
            sendChunk: async (query, blob, signal) => {
                const bytes = await blob.arrayBuffer();
                if (signal.aborted) throw new Error('Upload cancelled');
                return invoke('send_chunk', bytes, {
                    headers: { server: server.id, query: new URLSearchParams(query).toString() },
                }).catch(fail);
            },
            download: (path, name) => call(server, 'download', { path, name }).catch(fail),
        });
        library = { server: server.id, manager };
        $('libraryTitle').textContent = `ROM library, ${server.name}`;
        show('libraryView');
        manager.open();
    }

    function show(view) {
        $('home').hidden = view !== 'home';
        $('libraryView').hidden = view !== 'libraryView';
    }

    $('libraryBack').addEventListener('click', () => { show('home'); refresh(); });
    $('addServer').addEventListener('click', () => editServer(null));
    $('serverCancel').addEventListener('click', () => $('serverDialog').close());
    $('settingsCancel').addEventListener('click', () => $('settingsDialog').close());
    refresh().catch((error) => say(messageOf(error), true));
})();
