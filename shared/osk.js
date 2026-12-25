/*
 * On-screen keyboard for controllers, remotes and touch screens. A real keyboard works too.
 * couchlaneType({ title, action, value }) resolves to the text, or null when it is closed.
 */
(function () {
    'use strict';

    const LETTERS = ['1234567890', 'qwertyuiop', 'asdfghjkl\'', 'zxcvbnm,.-'];
    const SYMBOLS = ['1234567890', '!@#$%^&*()', '_=+[]{}\\|/', '~`<>:;"?\u20ac\u00a3'];
    const ACCENTS = ['\u00e0\u00e2\u00e4\u00e6\u00e7\u00e9\u00e8\u00ea\u00eb\u00ee', '\u00ef\u00f4\u00f6\u0153\u00f9\u00fb\u00fc\u00ff\u00f1\u00e1',
        '\u00ed\u00f3\u00fa\u00bf\u00a1\u00df\u00e5\u00f8\u00e3\u00f5', '\u00ab\u00bb\u00b0\u00a7\u00b5\u00b2\u00b3\u00d7\u00f7\u00b7'];
    const PAGES = [['ABC', LETTERS], ['&123', SYMBOLS], ['\u00e9\u00e8', ACCENTS]];

    function key(label, className, onPress) {
        const node = document.createElement('button');
        node.type = 'button';
        node.className = `osk-key ${className}`;
        node.textContent = label;
        // Taking the focus would close the native keyboard and lose the cursor.
        node.addEventListener('pointerdown', (event) => event.preventDefault());
        node.addEventListener('click', onPress);
        return node;
    }

    window.couchlaneType = function ({ title, action = 'Done', value = '', password = false }) {
        return new Promise((resolve) => {
            const dialog = document.createElement('dialog');
            dialog.className = 'osk';
            const heading = document.createElement('h2');
            heading.textContent = title;
            const field = document.createElement('input');
            field.className = 'k-input osk-field';
            field.type = password ? 'password' : 'text';
            field.value = value;
            field.autocomplete = 'off';
            field.spellcheck = false;
            field.setAttribute('aria-label', title);
            // Phones have a better keyboard of their own only when the field is tapped.
            field.inputMode = 'text';
            const grid = document.createElement('div');
            grid.className = 'osk-keys';
            let page = 0;
            let upper = false;
            let result = null;

            const insert = (text) => {
                const [from, to] = [field.selectionStart ?? field.value.length, field.selectionEnd ?? field.value.length];
                field.setRangeText(text, from, to, 'end');
            };
            const erase = () => {
                const [from, to] = [field.selectionStart ?? field.value.length, field.selectionEnd ?? field.value.length];
                if (from !== to) field.setRangeText('', from, to, 'end');
                else if (from) field.setRangeText('', from - 1, from, 'end');
            };
            const accept = () => { result = field.value; dialog.close(); };
            const draw = () => {
                const at = [...grid.querySelectorAll('button')].indexOf(document.activeElement);
                grid.replaceChildren(...PAGES[page][1].flatMap((row) => [...row]).map((c) => {
                    const shown = upper ? c.toUpperCase() : c;
                    return key(shown, '', () => {
                        insert(shown);
                        if (upper === 'once') { upper = false; draw(); }
                    });
                }),
                key('Shift', `wide${upper ? ' on' : ''}`, () => { upper = upper === 'once' ? 'lock' : upper ? false : 'once'; draw(); }),
                key(PAGES[(page + 1) % PAGES.length][0], '', () => { page = (page + 1) % PAGES.length; draw(); }),
                key('Space', 'space', () => insert(' ')),
                key('Delete', 'wide', erase),
                key(action, 'wide accept', accept));
                if (at >= 0) grid.querySelectorAll('button')[at]?.focus();
            };
            draw();
            const hints = document.createElement('p');
            hints.className = 'osk-hints';
            hints.textContent = 'X deletes, Y adds a space, Start confirms, B closes';
            dialog.append(heading, field, grid, hints);
            dialog.addEventListener('keydown', (event) => {
                if (event.key === 'Enter' && document.activeElement === field) { event.preventDefault(); accept(); }
                // Letters typed on a real keyboard go to the field, wherever the focus is.
                else if (document.activeElement !== field && event.key.length === 1 && event.key !== ' ' && !event.ctrlKey && !event.metaKey) {
                    event.preventDefault();
                    insert(event.key);
                    // Enter then confirms, instead of pressing the key that had the focus.
                    field.focus();
                } else if (document.activeElement !== field && event.key === 'Backspace') erase();
            });
            /** Shortcuts of the controller, called by the page that reads it. */
            dialog.command = (name) => {
                if (name === 'close') erase();
                else if (name === 'options') insert(' ');
                else if (name === 'start') accept();
                else if (name === 'previous' || name === 'next') { page = (page + (name === 'next' ? 1 : PAGES.length - 1)) % PAGES.length; draw(); }
                else return false;
                return true;
            };
            dialog.addEventListener('close', () => { dialog.remove(); resolve(result); });
            document.body.append(dialog);
            dialog.showModal();
            grid.children[15].focus();
        });
    };
})();
