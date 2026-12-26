/* The page of a friend who was sent a moment: they see it, and play on from there. */

import { describePads } from './gamepads.js';
import { $, screen } from './page.js';
import { login, shared, sharedPicture } from './server.js';
import { connect } from './stage.js';

const READY_SECONDS = 60;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let info = null;

export function drawPads() { $('momentPads').textContent = describePads(); }

/** Start the moment on the server, and wait until its picture is there. */
async function begin() {
    login.token = (await shared('POST', '/play')).token;
    for (const end = Date.now() + READY_SECONDS * 1000; Date.now() < end; await wait(400)) {
        if ((await shared('GET', '')).ready) return;
    }
    throw new Error('The game takes too long to start.');
}

async function load() {
    info = await shared('GET', '');
    document.title = `${info.name}, a moment on Couchlane`;
    $('momentName').textContent = info.name;
    $('momentMessage').textContent = info.message;
    $('momentPlay').disabled = !info.installed;
    if (!info.installed) $('momentError').textContent = 'The game of this moment is not on the server anymore.';
    const video = $('momentVideo');
    if (info.picture) sharedPicture('/file?kind=picture').then((url) => { video.poster = url; }).catch(() => {});
    $('momentSound').hidden = !info.video;
    if (info.video) video.src = info.video;
}

/** ``message`` tells why the last stream ended. */
export async function openMoment(message = '') {
    screen('moment');
    drawPads();
    $('momentError').textContent = message;
    $('momentPlay').textContent = info ? 'Play again from here' : 'Play from here';
    try {
        // The address of the video only works for some minutes.
        await load();
        $('momentVideo').play().catch(() => {});
        $('momentPlay').focus();
    } catch (error) {
        $('momentPlay').disabled = true;
        $('momentError').textContent = error.message;
        if (error.certificate) $('momentError').append(' ', error.certificate, ', then load this page again.');
    }
}

$('momentPlay').addEventListener('click', () => {
    $('momentVideo').pause();
    connect({ name: info.name }, begin);
});
$('momentSound').addEventListener('click', () => {
    const video = $('momentVideo');
    video.muted = !video.muted;
    $('momentSound').textContent = video.muted ? 'Sound on' : 'Sound off';
});
