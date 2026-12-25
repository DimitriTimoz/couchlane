/*
 * The web client. This file connects the login, the lobby (lobby.js) and the stream (stage.js).
 *
 * The desktop client opens this page as a bare player, without the login and the lobby,
 * which the desktop client already has. The page closes when the stream ends.
 *
 * A guest comes with a link and gets the stream alone too. Nothing here may then ask the
 * control API: it refuses guests, and its port may not even be open to them.
 */

import { connected } from './gamepads.js';
import * as lobby from './lobby.js';
import { $, screen } from './page.js';
import { api, apiBase, guest, login, playerOnly, remember, whenExpired } from './server.js';
import { connect, playing, whenEnded } from './stage.js';

function logout(message = '') {
    if (playerOnly) {
        finished(message || 'The session has ended.');
        return;
    }
    remember(null);
    // The stream keeps its own login, and ends by itself when that one expires.
    if (playing()) return;
    $('loginError').textContent = message;
    screen('login');
    $('user').focus();
}

$('loginForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const submit = event.submitter || $('loginForm').querySelector('.primary');
    submit.disabled = true;
    $('loginError').textContent = '';
    try {
        const keep = $('remember').checked;
        const answer = await api('POST', '/api/auth/login', {
            user: $('user').value.trim(), password: $('password').value, remember: keep,
        });
        $('password').value = '';
        remember(answer, keep);
        openLobby();
    } catch (error) {
        $('loginError').textContent = error.message;
        if (error.code === 0 && location.protocol === 'https:') {
            // Browsers accept a self-signed certificate for one port at a time.
            const link = document.createElement('a');
            link.href = `${apiBase}/api/health`;
            link.target = '_blank';
            link.rel = 'noopener';
            link.textContent = 'Open it once to accept its certificate';
            $('loginError').append(' ', link, ', then try again.');
        }
    } finally {
        submit.disabled = false;
    }
});

function openLobby(message) {
    screen('lobby');
    lobby.open(message);
}

/** A guest waits here before and after the stream. */
function invited(message = '') {
    screen('invited');
    $('invitedError').textContent = message;
    showGuestPads();
    $('join').focus();
}
function showGuestPads() {
    const found = connected().length > 0;
    $('guestPads').textContent = found ? 'Your controller is ready.'
        : matchMedia('(pointer: coarse)').matches ? 'A controller appears on the screen, or connect your own.'
            : 'Connect a controller and press one of its buttons.';
}

/** The bare player gives control back to the desktop client. */
function finished(message) {
    if (!message) window.close();
    screen('over');
    $('overText').textContent = message || 'You can close this window and return to Kyber Gaming.';
    $('overRetry').hidden = !message;
}

whenExpired(logout);
whenEnded((message, kind) => {
    if (guest) invited(kind === 'login' ? 'This invitation has ended. Ask for a new link.' : message || '');
    else if (playerOnly) finished(message);
    else if (kind === 'login' || !login) logout(message || '');
    else openLobby(message || '');
});
$('overRetry').addEventListener('click', () => connect());
for (const type of ['gamepadconnected', 'gamepaddisconnected']) {
    window.addEventListener(type, lobby.showPads);
    window.addEventListener(type, showGuestPads);
}
$('join').addEventListener('click', () => connect());
lobby.setup(connect);
$('logout').addEventListener('click', () => logout());

if (guest) invited();
else if (playerOnly) {
    if (login.token) connect();
    else finished('This window must be opened from the Kyber Gaming application.');
} else if (login?.token) openLobby();
else screen('login');
