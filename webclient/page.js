/* Small helpers of the page. */

import { $ } from './shared/page.js';

export * from './shared/page.js';

export function screen(name) {
    for (const id of ['login', 'invited', 'lobby', 'stage', 'over']) $(id).hidden = id !== name;
}
