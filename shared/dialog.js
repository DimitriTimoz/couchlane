/* A confirmation or a one-line question. Resolves to true, the typed text, or null when cancelled. */
(function () {
    'use strict';

    window.couchlaneAsk = function ({ title, text = '', action = 'OK', danger = false, input = null, empty = false }) {
        return new Promise((resolve) => {
            const dialog = document.createElement('dialog');
            dialog.className = 'k-dialog';
            const form = document.createElement('form');
            form.method = 'dialog';
            const heading = document.createElement('h2');
            heading.textContent = title;
            const message = document.createElement('p');
            message.textContent = text;
            form.append(heading, message);
            let field = null;
            if (input !== null) {
                field = document.createElement('input');
                field.className = 'k-input';
                field.value = input;
                field.required = !empty;
                field.setAttribute('aria-label', title);
                form.append(field);
            }
            const buttons = document.createElement('div');
            buttons.className = 'k-dialog-buttons';
            const cancel = document.createElement('button');
            cancel.type = 'button';
            cancel.className = 'k-btn';
            cancel.textContent = 'Cancel';
            cancel.addEventListener('click', () => dialog.close());
            const accept = document.createElement('button');
            accept.className = `k-btn ${danger ? 'danger' : 'primary'}`;
            accept.value = 'yes';
            accept.textContent = action;
            buttons.append(cancel, accept);
            form.append(buttons);
            dialog.append(form);
            dialog.addEventListener('close', () => {
                const accepted = dialog.returnValue === 'yes';
                dialog.remove();
                resolve(accepted ? (field ? field.value.trim() : true) : null);
            });
            document.body.append(dialog);
            dialog.showModal();
            (field || (danger ? cancel : accept)).focus();
        });
    };
})();
