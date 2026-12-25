/*
 * The interface of the desktop client: the list of servers, and the lobby of the chosen one,
 * which is the same as in the web client. Everything about the network is done in Rust.
 */

import { createLobby } from './shared/lobby.js';
import { $, button, el, toast } from './shared/page.js';

const { invoke, Channel } = window.__TAURI__.core;
let data = { servers: [], settings: {}, native: false };
let playing = false;

const messageOf = (error) => (typeof error === 'string' ? error : error?.message || 'Something went wrong.');

function say(text, isError = false) {
    $('status').textContent = text;
    $('status').classList.toggle('k-error', isError);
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

/** Several requests can find the same unknown certificate: the user is asked once. */
const questions = new Map();
function trust(server, failure) {
    const key = `${server.id} ${failure.certificate.fingerprint}`;
    if (!questions.has(key)) {
        questions.set(key, askTrust(server, failure).then((accepted) => {
            if (!accepted) questions.delete(key);
            return accepted;
        }));
    }
    return questions.get(key);
}

async function askTrust(server, { certificate, changed }) {
    const accepted = await window.couchlaneAsk({
        title: changed ? 'The certificate has changed' : `Is this ${server.name}?`,
        text: (changed
            ? 'This happens when the server was reinstalled or its certificate renewed. Otherwise, someone may be intercepting the connection. '
            : 'This server uses its own certificate, which is normal at home. To be sure, compare it with the output of "couchlane doctor" on the server. ')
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
        $('servers').append(el('div', { class: 'none', text: 'No server yet. Add the address of your Couchlane server, or pick one found on this network.' }));
    }
    scan();
}

function card(server) {
    const detail = el('div', { class: 'card-detail', text: server.address });
    const wake = button('Wake up', () => wakeUp(server, detail, wake));
    wake.hidden = true;
    ping(server, detail).then((online) => { wake.hidden = online || !server.can_wake; });
    return el('div', { class: 'card' },
        el('button', { type: 'button', class: 'card-open', onclick: () => openServer(server) }, el('div', { class: 'card-name', text: server.name }), detail),
        wake, button('Edit', () => editServer(server)), button('Open', () => openServer(server), 'k-btn primary'));
}

async function ping(server, detail) {
    let text;
    let online = true;
    try {
        text = `${(await invoke('ping', { id: server.id })).toFixed(0)} ms`;
    } catch (error) {
        online = error?.kind === 'untrusted';
        text = online ? (error.changed ? 'certificate changed' : 'online, not verified yet') : 'offline';
    }
    detail.textContent = `${server.address}, ${text}`;
    detail.classList.toggle('online', online);
    return online;
}

async function wakeUp(server, detail, node) {
    node.disabled = true;
    try {
        await invoke('wake', { id: server.id });
        detail.textContent = `${server.address}, waking up`;
        for (let i = 0; i < 40 && detail.isConnected; i += 1) {
            if (await invoke('ping', { id: server.id }).then(() => true, (error) => error?.kind === 'untrusted')) {
                openServer(server);
                return;
            }
            await new Promise((done) => setTimeout(done, 3000));
        }
        if (detail.isConnected) say(`${server.name} did not wake up. Turn on Wake-on-LAN in its BIOS and its system.`, true);
    } catch (error) {
        say(messageOf(error), true);
    }
    node.disabled = false;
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
    if (!await window.couchlaneAsk({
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
    $('found').replaceChildren(...fresh.map((server) => el('div', { class: 'card' },
        el('div', { class: 'card-open' }, el('div', { class: 'card-name', text: server.name }), el('div', { class: 'card-detail', text: server.address })),
        button('Add', () => editServer(server)))));
}

// --- Settings -----------------------------------------------------------------------

let tuned = null;
/** The settings of one server, or the common ones. */
function editSettings(id = null) {
    const server = tuned = data.servers.find((s) => s.id === id) ?? null;
    const fields = $('settingsForm').elements;
    $('ownField').hidden = !server;
    $('ownLabel').textContent = `Only for ${server?.name}`;
    $('own').checked = Boolean(server?.settings);
    for (const [name, value] of Object.entries(server?.settings ?? data.settings)) {
        const field = fields[name];
        if (!field) continue;
        if (![...field.options].some((option) => option.value === String(value))) field.add(new Option(value, value));
        field.value = String(value);
    }
    $('playerField').hidden = !data.native;
    $('noNative').hidden = data.native;
    $('settingsDialog').showModal();
}

$('settingsForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const settings = { ...(tuned?.settings ?? data.settings), ...Object.fromEntries(new FormData($('settingsForm'))) };
    try {
        await invoke('save_settings', { settings, id: tuned?.id ?? null, own: Boolean(tuned) && $('own').checked });
        data = await invoke('overview');
        $('settingsDialog').close();
    } catch (error) {
        toast(messageOf(error));
    }
});

// --- The chosen server -----------------------------------------------------------------

let current = null;

function openServer(server) {
    if (!server.has_password) {
        editServer(server, 'Enter the password of this server.');
        return;
    }
    if (current?.lobby.uploading() && current.server.id !== server.id) {
        say(`Wait for the upload to ${current.server.name} to finish.`, true);
        return;
    }
    // Kept while a file is being uploaded. Otherwise the login or the address may have changed.
    if (!current?.lobby.uploading()) current = { server, lobby: lobbyOf(server) };
    localStorage.setItem('kyber-server', server.id);
    say('');
    $('homeView').hidden = true;
    $('lobby').hidden = false;
    current.lobby.open();
}

function leave() {
    current?.lobby.close();
    $('lobby').hidden = true;
    $('homeView').hidden = false;
    refresh();
}

function lobbyOf(server) {
    const fail = (error) => {
        const failure = new Error(messageOf(error));
        failure.refused = error?.kind !== 'unreachable';
        if (error?.kind === 'login') {
            failure.handled = true;
            if (!$('lobby').hidden) {
                leave();
                editServer(server, failure.message);
            }
        }
        throw failure;
    };
    const pictures = new Map();
    const picture = (path) => {
        if (!pictures.has(path)) {
            const loading = invoke('picture', { id: server.id, path }).then((bytes) => URL.createObjectURL(new Blob([bytes])));
            loading.catch(() => pictures.delete(path));
            pictures.set(path, loading);
        }
        return pictures.get(path);
    };
    const download = (path, name) => call(server, 'download', { path, name }).catch(fail);
    const lobby = createLobby($('lobby'), {
        api: (method, path, body = null) => call(server, 'api', { method, path, body }).catch(fail),
        picture,
        sendChunk: async (query, blob, signal) => {
            const bytes = await blob.arrayBuffer();
            if (signal.aborted) throw new Error('Upload cancelled');
            return invoke('send_chunk', bytes, {
                headers: { server: server.id, query: new URLSearchParams(query).toString() },
            }).catch(fail);
        },
        downloadFile: (path, name) => download(`/api/roms/download?${new URLSearchParams({ path })}`, name),
        download: (item) => download(item.file, item.fileName),
        momentLink: (key) => `https://${server.address}/webclient/#moment=${key}`,
        guestLink: (token) => `https://${server.address}/webclient/#guest=${token}`,
        connect: (item, before) => start(server, item, before),
        onSystem: (info) => {
            if (info.network_card) invoke('remember_card', { id: server.id, address: info.network_card }).catch(() => {});
            follow(server, info.version);
        },
    });
    const header = $('lobby').querySelector('header');
    header.prepend(button('Servers', leave));
    header.append(button('Picture', () => editSettings(server.id)));
    return lobby;
}

// --- Updates ---------------------------------------------------------------------------

const TRIED = 'kyber-update';
const checked = new Set();
let updating = false;

/** Install the version of the server, so that both always work together. */
async function follow(server, version) {
    if (updating || !version || version === data.version || checked.has(version)) return;
    checked.add(version);
    const advice = await invoke('advice', { version }).catch(() => 'nothing');
    if (advice === 'server_is_old') {
        toast(`${server.name} runs version ${version}. Update it to use everything in this application.`);
        return;
    }
    if (advice !== 'update') {
        // The release may not be complete yet.
        setTimeout(() => checked.delete(version), 10 * 60 * 1000);
        return;
    }
    if (localStorage.getItem(TRIED) === version) {
        toast(`Version ${version} could not be installed by itself. Download it from the releases of Couchlane.`);
        return;
    }
    // Nothing is interrupted: it is done the next time this server opens.
    if (updating || playing || current?.lobby.uploading() || document.querySelector('dialog[open]')) {
        checked.delete(version);
        return;
    }
    updating = true;
    localStorage.setItem(TRIED, version);
    $('updateText').textContent = `${server.name} runs version ${version}.`;
    $('updateBar').removeAttribute('value');
    $('updating').hidden = false;
    const progress = new Channel();
    progress.onmessage = (percent) => { $('updateBar').value = percent; };
    try {
        await invoke('update', { version, progress });
    } catch (error) {
        // This one can be tried again. Only an update that changed nothing cannot.
        localStorage.removeItem(TRIED);
        toast(`The update failed: ${messageOf(error)}`);
    } finally {
        updating = false;
        $('updating').hidden = true;
    }
}

const warned = new Set();
/** Some wired controllers belong to the first application that finds them. Returns whether to go on. */
async function controllerIsFree(server) {
    const blocked = await invoke('controller_blocked', { id: server.id }).catch(() => null);
    if (!blocked || warned.has(blocked.owner)) return true;
    // Whoever plays with a keyboard is not asked again.
    warned.add(blocked.owner);
    const title = `${blocked.owner} is using your controller`;
    if (!blocked.helper) {
        return Boolean(await window.couchlaneAsk({
            title, action: 'Play without it',
            text: `Only one application can use this controller at a time. To play with it, unplug it, quit ${blocked.owner} completely, and plug it in again.`,
        }));
    }
    if (await window.couchlaneAsk({
        title, action: 'Take it back',
        text: 'Couchlane can keep your controller for itself while you play, whatever else is open. This installs a small helper, and your Mac asks for your password this one time.',
    })) {
        try {
            await invoke('install_controller_helper');
        } catch (error) {
            toast(messageOf(error));
        }
    }
    return true;
}

/** Open the stream. The answer comes when the player is closed. */
async function start(server, item, before) {
    if (playing || updating) return;
    playing = true;
    if (!await controllerIsFree(server)) {
        playing = false;
        return;
    }
    $('openingTitle').textContent = `Opening ${item?.name || server.name}`;
    $('opening').hidden = false;
    let message = '';
    try {
        await before?.();
        await call(server, 'play');
    } catch (error) {
        if (error.handled) return;
        message = messageOf(error);
    } finally {
        playing = false;
        $('opening').hidden = true;
    }
    if (!$('lobby').hidden) current.lobby.open(message);
}

$('openSettings').addEventListener('click', () => editSettings());
$('addServer').addEventListener('click', () => editServer(null));
$('serverCancel').addEventListener('click', () => $('serverDialog').close());
$('settingsCancel').addEventListener('click', () => $('settingsDialog').close());

// Straight to the games of the only server or the one used last, unless the user has already done something.
refresh().then(async () => {
    const last = data.servers.length === 1 ? data.servers[0] : data.servers.find((server) => server.id === localStorage.getItem('kyber-server'));
    const online = last?.has_password && await invoke('ping', { id: last.id }).then(() => true, () => false);
    if (online && !$('homeView').hidden && !document.querySelector('dialog[open]')) openServer(last);
}).catch((error) => say(messageOf(error), true));
