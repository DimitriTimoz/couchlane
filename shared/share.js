/* Share a moment: a link that a friend opens to watch it, and to play on from there. */

import { attempt, button, el, toast } from './page.js';

/** Give the link away: with the share sheet of a phone, or copied. */
export function linkButton(link) {
    // Computers have a share sheet too, but a copied link is what one wants there.
    const share = navigator.share && matchMedia('(pointer: coarse)').matches;
    return button(share ? 'Send the link' : 'Copy the link', async () => {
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
}

/** ``host`` has api(method, path, body) and momentLink(key). Resolves when the dialog closes. */
export async function shareMoment(host, item) {
    let answer;
    const send = (values) => attempt(async () => { answer = await host.api('POST', '/api/moments/share', { id: item.id, active: true, ...values }); });
    if (!await send({})) return;
    const link = el('input', { class: 'k-input', readonly: true, 'aria-label': 'Link for your friend', value: host.momentLink(answer.key) });
    const message = el('input', { class: 'k-input', maxlength: 200, placeholder: 'Can you do better?', value: item.message });
    message.addEventListener('change', () => send({ message: message.value }));
    await new Promise((resolve) => {
        const dialog = el('dialog', { class: 'k-dialog invite' },
            el('h2', { text: `Share this moment of ${item.title}` }),
            el('p', { text: 'Whoever opens the link sees it, and plays on from there in the browser. They need no account, and can do nothing else on your server. Your own progress stays as it is. Afterwards, the last minute of their try is here too.' }),
            el('label', { class: 'k-field' }, 'Your message', message),
            link,
            el('p', { text: 'It is played on this server for an hour at most, and only while nobody else plays. The link uses the address you are connected to, so your friend must be able to reach that address too.' }),
            el('div', { class: 'k-dialog-buttons' },
                button('Stop sharing', async () => { if (await send({ active: false })) { dialog.close(); toast('The link does not work anymore'); } }, 'k-btn danger'),
                linkButton(link), button('Done', () => dialog.close())));
        dialog.addEventListener('close', () => { dialog.remove(); resolve(); });
        document.body.append(dialog);
        dialog.showModal();
        dialog.querySelector('.primary').focus();
    });
}
