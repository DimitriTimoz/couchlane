/* Invite a friend to the running game: a link, and who has come. */

import { attempt, button, el, toast } from './page.js';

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
    // Computers have a share sheet too, but a copied link is what one wants there.
    const share = navigator.share && matchMedia('(pointer: coarse)').matches;
    const copy = button(share ? 'Send the link' : 'Copy the link', async () => {
        try {
            if (share) await navigator.share({ url: link.value });
            else {
                await navigator.clipboard.writeText(link.value);
                toast('The link is copied');
            }
        } catch (error) {
            // Closing the share sheet is no failure.
            if (error.name === 'AbortError') return;
            link.focus();
            link.select();
            toast('Copy the link by hand');
        }
    }, 'k-btn primary');
    const dialog = el('dialog', { class: 'k-dialog invite' },
        el('h2', { text: 'Play together' }),
        el('p', { text: 'Whoever opens this link sees your screen on the server. Their controller works while a game is in front, and they can do nothing else.' }),
        link, news,
        el('p', { text: 'The link lasts 12 hours. It uses the address you are connected to, so your friend must be able to reach that address too.' }),
        el('div', { class: 'k-dialog-buttons' },
            button('End the invitation', async () => { if (await change(false)) { dialog.close(); toast('The invitation has ended'); } }, 'k-btn danger'),
            copy, button('Done', () => dialog.close())));
    draw();
    const timer = setInterval(async () => {
        invitation = await host.api('GET', '/api/guests').catch(() => invitation);
        if (invitation.active) draw();
        else dialog.close();
    }, 3000);
    dialog.addEventListener('close', () => { clearInterval(timer); dialog.remove(); });
    document.body.append(dialog);
    dialog.showModal();
    copy.focus();
}
