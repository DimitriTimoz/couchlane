/*
 * The web client. This file connects the login, the lobby (lobby.js) and the stream (stage.js).
 *
 * The desktop client opens this page as a bare player, without the login and the lobby,
 * which the desktop client already has. The page closes when the stream ends.
 *
 * A guest comes with a link and gets the stream alone too. Nothing here may then ask the
 * control API: it refuses guests, and its port may not even be open to them.
 */

import { describePads } from './gamepads.js';
import * as lobby from './lobby.js';
import { drawPads, openMoment } from './moment.js';
import { $, screen } from './page.js';
import { api, guest, login, moment, picture, playerOnly, remember, whenExpired } from './server.js';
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
        if (error.certificate) $('loginError').append(' ', error.certificate, ', then try again.');
    } finally {
        submit.disabled = false;
    }
});

function openLobby(message) {
    screen('lobby');
    lobby.open(message);
}

/** The page works without it too, for example where only the port of the stream is open. */
async function drawGame() {
    const { name } = await api('GET', '/api/invited');
    if (!name) return;
    $('invitedName').textContent = name;
    const url = await picture('/api/invited/picture');
    $('invitedPicture').src = url;
    $('invitedPicture').hidden = false;
}

/** A guest waits here before and after the stream. */
function invited(message = '') {
    screen('invited');
    $('invitedError').textContent = message;
    showGuestPads();
    $('join').focus();
}
function showGuestPads() {
    $('guestPads').textContent = describePads();
    drawPads();
}

/** The bare player gives control back to the desktop client. */
function finished(message) {
    if (!message) window.close();
    screen('over');
    $('overText').textContent = message || 'You can close this window and return to Couchlane.';
    $('overRetry').hidden = !message;
}

whenExpired(logout);
whenEnded((message, kind) => {
    if (moment) openMoment(kind === 'login' ? 'This moment has ended.' : message || '');
    else if (guest) invited(kind === 'login' ? 'This invitation has ended. Ask for a new link.' : message || '');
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

if (moment) openMoment();
else if (guest) {
    invited();
    drawGame().catch(() => {});
}
else if (playerOnly) {
    if (login.token) connect();
    else finished('This window must be opened from the Couchlane application.');
} else if (login?.token) openLobby();
else screen('login');
