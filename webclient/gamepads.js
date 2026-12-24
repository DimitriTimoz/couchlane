/*
 * What the stream sees of the controllers. Kyber's module reads navigator.getGamepads(),
 * so replacing it is enough to swap the Nintendo buttons, and to keep the menu of this
 * page from also driving the game.
 */

const read = navigator.getGamepads?.bind(navigator) ?? (() => []);
const RELEASED = shadow(globalThis.GamepadButton, { pressed: false, touched: false, value: 0 });
const SWAPPED = { 0: 1, 1: 0, 2: 3, 3: 2 };

export const options = { muted: false, nintendo: false };

/** An object that passes as a native one, with other values. */
function shadow(type, values) {
    const properties = Object.fromEntries(Object.entries(values).map(([k, value]) => [k, { value, enumerable: true }]));
    return Object.create(type ? type.prototype : Object.prototype, properties);
}

function present(pad) {
    if (!pad || (!options.muted && !options.nintendo)) return pad;
    const buttons = options.muted ? pad.buttons.map(() => RELEASED)
        : pad.buttons.map((button, i) => pad.buttons[SWAPPED[i] ?? i]);
    return shadow(globalThis.Gamepad, {
        id: pad.id, index: pad.index, connected: pad.connected, mapping: pad.mapping,
        timestamp: performance.now(), buttons, axes: options.muted ? pad.axes.map(() => 0) : pad.axes,
        vibrationActuator: pad.vibrationActuator, hapticActuators: pad.hapticActuators,
    });
}

if (navigator.getGamepads) navigator.getGamepads = () => Array.from(read(), present);

/** The real state, for the menu of this page. */
export const connected = () => Array.from(read()).filter((pad) => pad?.connected);
