/*
 * What the stream sees of the controllers. Kyber's module reads navigator.getGamepads(),
 * so replacing it is enough to swap the Nintendo buttons, to add the controls on the
 * screen, and to keep the menu of this page from also driving the game.
 *
 * The Guide button does two things: a short press belongs to the game, for example to the
 * overlay of Steam, and holding it opens the menu. The game only learns about it once it
 * is known which one it was.
 */

const read = navigator.getGamepads?.bind(navigator) ?? (() => []);
const RELEASED = shadow(globalThis.GamepadButton, { pressed: false, touched: false, value: 0 });
const PRESSED = shadow(globalThis.GamepadButton, { pressed: true, touched: true, value: 1 });
const SWAPPED = { 0: 1, 1: 0, 2: 3, 3: 2 };
const GUIDE = 16;
const HOLD = 450;
const TAP = 90;

export const options = { muted: false, nintendo: false, touch: null };
const guide = { since: 0, held: false, tapUntil: 0 };

/** An object that passes as a native one, with other values. */
function shadow(type, values) {
    const properties = Object.fromEntries(Object.entries(values).map(([k, value]) => [k, { value, enumerable: true }]));
    return Object.create(type ? type.prototype : Object.prototype, properties);
}

function present(pad, index) {
    if (!pad) return pad;
    const buttons = pad.buttons.map((button, i) => {
        if (options.muted) return RELEASED;
        if (i === GUIDE) return performance.now() < guide.tapUntil ? PRESSED : RELEASED;
        return options.nintendo ? pad.buttons[SWAPPED[i] ?? i] : button;
    });
    return shadow(globalThis.Gamepad, {
        id: pad.id, index, connected: pad.connected, mapping: pad.mapping,
        timestamp: performance.now(), buttons, axes: options.muted ? pad.axes.map(() => 0) : pad.axes,
        vibrationActuator: pad.vibrationActuator, hapticActuators: pad.hapticActuators,
    });
}

function all() {
    const pads = Array.from(read());
    const touch = options.touch?.pad;
    if (touch) {
        const free = pads.findIndex((pad) => !pad);
        pads[free < 0 ? pads.length : free] = touch;
    }
    return pads;
}

if (navigator.getGamepads) navigator.getGamepads = () => all().map(present);

/** The real state, for the menu of this page. */
export const connected = () => all().filter((pad) => pad?.connected);

/** Called on each frame. Returns true once when the Guide button was held. */
export function guideHeld(now) {
    const down = connected().some((pad) => pad.buttons[GUIDE]?.pressed);
    if (down && !guide.since) guide.since = now;
    if (down && !guide.held && now - guide.since > HOLD) {
        guide.held = true;
        return true;
    }
    if (!down && guide.since) {
        if (!guide.held && !options.muted) guide.tapUntil = now + TAP;
        guide.since = 0;
        guide.held = false;
    }
    return false;
}
