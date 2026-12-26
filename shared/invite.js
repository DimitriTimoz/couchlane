/* Invite a friend to the running game: a link, and who has come. */

import { attempt, button, el, toast } from './page.js';
import { linkButton } from './share.js';

/** ``host`` has api(method, path, body) and guestLink(token) -> address for the friend. */
export async function showInvitation(host) {
    let invitation;
    const change = (active) => attempt(async () => { invitation = await host.api('POST', '/api/guests', { active }); });
    if (!await change(true)) return;

    const link = el('input', { class: 'k-input', readonly: true, 'aria-label': 'Link for your friend', value: host.guestLink(invitation.token) });
    const news = el('p', { role: 'status' });
    const draw = () => {
        news.textContent = !invitation.playing ? 'Nobody has joined yet.'
            : invitation.playing === 1 ? 'One friend is here.' : `${invitation.playing} friends are here.`;
    };
    const copy = linkButton(link);
    const dialog = el('dialog', { class: 'k-dialog invite' },
        el('h2', { text: 'Play together' }),
        el('p', { text: 'Whoever opens this link sees your screen on the server. Their controller works while a game is in front, and they can do nothing else.' }),
        link, news,
        el('p', { text: 'Your friend has 30 minutes to open the link, and it then lasts until 12 hours after its creation. It uses the address you are connected to, so your friend must be able to reach that address too.' }),
        el('div', { class: 'k-dialog-buttons' },
            button('End the invitation', async () => { if (await change(false)) { dialog.close(); toast('The invitation has ended'); } }, 'k-btn danger'),
            copy, button('Done', () => dialog.close())));
    draw();
    const timer = setInterval(async () => {
        invitation = await host.api('GET', '/api/guests').catch(() => invitation);
        if (invitation.active) draw();
        else { dialog.close(); toast('The invitation has ended'); }
    }, 3000);
    dialog.addEventListener('close', () => { clearInterval(timer); dialog.remove(); });
    document.body.append(dialog);
    dialog.showModal();
    copy.focus();
}
