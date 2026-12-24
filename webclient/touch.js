/*
 * On-screen touch controls for Kyber Gaming.
 *
 * Exposes a standard-mapping virtual Gamepad object (merged into navigator.getGamepads
 * by the host client) and a multi-touch trackpad mode delivering synthetic pointer,
 * mouse and wheel events through onMouse().
 */

const SVG_NS = 'http://www.w3.org/2000/svg';
const PAD_ID = 'Kyber touch controls (STANDARD GAMEPAD)';
const DEADZONE = 0.12;
const L3_TAP_WINDOW_MS = 320;
const L3_TAP_HOLD_MAX_MS = 280;
const L3_TAP_MAX_DIST = 28;
const L3_DOUBLE_DIST = 56;
const MOUSE_TAP_MAX_MS = 260;
const MOUSE_TAP_SLOP = 10;
const MOUSE_DOUBLE_MS = 320;
const MOUSE_DOUBLE_DIST = 44;
const MOUSE_TWO_FINGER_MS = 340;
const MOUSE_TWO_FINGER_SLOP = 16;

const DEFAULT_OPTIONS = {
    opacity: 0.72,
    scale: 1,
    haptics: true,
};

/** Default normalized positions (0..1 inside the safe-area box) per orientation. */
const DEFAULT_LAYOUT = {
    landscape: {
        lt: { x: 0.075, y: 0.11, scale: 1 },
        lb: { x: 0.17, y: 0.11, scale: 1 },
        rb: { x: 0.83, y: 0.11, scale: 1 },
        rt: { x: 0.925, y: 0.11, scale: 1 },
        menu: { x: 0.43, y: 0.08, scale: 1 },
        guide: { x: 0.50, y: 0.08, scale: 1 },
        keyboard: { x: 0.57, y: 0.08, scale: 1 },
        lstick: { x: 0.115, y: 0.54, scale: 1 },
        dpad: { x: 0.245, y: 0.785, scale: 1 },
        abxy: { x: 0.885, y: 0.54, scale: 1 },
        rstick: { x: 0.755, y: 0.785, scale: 1 },
        select: { x: 0.385, y: 0.905, scale: 1 },
        start: { x: 0.615, y: 0.905, scale: 1 },
    },
    portrait: {
        menu: { x: 0.33, y: 0.365, scale: 1 },
        guide: { x: 0.50, y: 0.365, scale: 1 },
        keyboard: { x: 0.67, y: 0.365, scale: 1 },
        lt: { x: 0.125, y: 0.445, scale: 1 },
        lb: { x: 0.325, y: 0.445, scale: 1 },
        rb: { x: 0.675, y: 0.445, scale: 1 },
        rt: { x: 0.875, y: 0.445, scale: 1 },
        dpad: { x: 0.24, y: 0.595, scale: 1 },
        abxy: { x: 0.76, y: 0.595, scale: 1 },
        lstick: { x: 0.25, y: 0.79, scale: 1 },
        rstick: { x: 0.75, y: 0.79, scale: 1 },
        select: { x: 0.36, y: 0.92, scale: 1 },
        start: { x: 0.64, y: 0.92, scale: 1 },
    },
};

const CONTROL_LABELS = {
    lt: 'LT trigger',
    lb: 'LB bumper',
    rb: 'RB bumper',
    rt: 'RT trigger',
    lstick: 'Left stick',
    rstick: 'Right stick',
    dpad: 'D-pad',
    abxy: 'Face buttons',
    select: 'Select',
    start: 'Start',
    guide: 'Guide',
    menu: 'Menu',
    keyboard: 'Keyboard',
};

const FACE_DEFS = [
    { id: 'a', index: 0, dx: 0, dy: 1 },
    { id: 'b', index: 1, dx: 1, dy: 0 },
    { id: 'x', index: 2, dx: -1, dy: 0 },
    { id: 'y', index: 3, dx: 0, dy: -1 },
];

const ADJACENT_FACES = new Set(['0-1', '1-3', '2-3', '0-2']);

const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
const round4 = (value) => Math.round(value * 10000) / 10000;

function shadow(type, values) {
    const props = {};
    for (const [key, value] of Object.entries(values)) {
        props[key] = { value, enumerable: true, writable: true, configurable: true };
    }
    return Object.create(type ? type.prototype : Object.prototype, props);
}

function createVirtualPad() {
    const buttons = Array.from({ length: 17 }, () => shadow(globalThis.GamepadButton, {
        pressed: false,
        touched: false,
        value: 0,
    }));
    const axes = [0, 0, 0, 0];
    return shadow(globalThis.Gamepad, {
        id: PAD_ID,
        index: 0,
        connected: true,
        mapping: 'standard',
        timestamp: performance.now(),
        axes,
        buttons,
        vibrationActuator: null,
        hapticActuators: [],
    });
}

function svgEl(tag, attrs = {}, children = []) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) {
        node.setAttribute(key, String(value));
    }
    for (const child of children) node.appendChild(child);
    return node;
}

function glyphSvg(name) {
    const stroke = { class: 'touch-glyph', viewBox: '0 0 24 24', 'stroke-width': 2.1 };
    switch (name) {
    case 'a':
        return svgEl('svg', stroke, [
            svgEl('path', { d: 'M6.5 18.5L12 5.5l5.5 13M8.4 14.2h7.2' }),
        ]);
    case 'b':
        return svgEl('svg', stroke, [
            svgEl('path', { d: 'M7.5 5.5h5.1a3.2 3.2 0 0 1 0 6.4H7.5V5.5zm0 6.4h5.7a3.3 3.3 0 0 1 0 6.6H7.5v-6.6z' }),
        ]);
    case 'x':
        return svgEl('svg', stroke, [
            svgEl('path', { d: 'M6.8 5.8l10.4 12.4M17.2 5.8L6.8 18.2' }),
        ]);
    case 'y':
        return svgEl('svg', stroke, [
            svgEl('path', { d: 'M6.5 5.8L12 12.6l5.5-6.8M12 12.6v5.9' }),
        ]);
    case 'lt':
        return svgEl('svg', { ...stroke, viewBox: '0 0 36 24', 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M9 6.5v11h6.2M19.5 6.5h8.2M23.6 6.5v11' }),
        ]);
    case 'lb':
        return svgEl('svg', { ...stroke, viewBox: '0 0 36 24', 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M9 6.5v11h6.2M19.5 6.5h4.3a2.7 2.7 0 0 1 0 5.4h-4.3V6.5zm0 5.4h4.9a2.8 2.8 0 0 1 0 5.6h-4.9v-5.6z' }),
        ]);
    case 'rt':
        return svgEl('svg', { ...stroke, viewBox: '0 0 36 24', 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M8.5 17.5v-11h4.2a2.95 2.95 0 0 1 0 5.9H8.5m4.2 0l3.1 5.1M19.8 6.5h8.2M23.9 6.5v11' }),
        ]);
    case 'rb':
        return svgEl('svg', { ...stroke, viewBox: '0 0 36 24', 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M8.5 17.5v-11h4.2a2.95 2.95 0 0 1 0 5.9H8.5m4.2 0l3.1 5.1M19.8 6.5h4.3a2.7 2.7 0 0 1 0 5.4h-4.3V6.5zm0 5.4h4.9a2.8 2.8 0 0 1 0 5.6h-4.9v-5.6z' }),
        ]);
    case 'select':
        return svgEl('svg', { ...stroke, 'stroke-width': 1.9 }, [
            svgEl('rect', { x: 4, y: 7, width: 9, height: 9, rx: 1.8 }),
            svgEl('path', { d: 'M9 7V5.8A1.8 1.8 0 0 1 10.8 4h7.4A1.8 1.8 0 0 1 20 5.8v7.4a1.8 1.8 0 0 1-1.8 1.8H17' }),
        ]);
    case 'start':
        return svgEl('svg', { ...stroke, 'stroke-width': 2 }, [
            svgEl('path', { d: 'M5 7h14M5 12h14M5 17h14' }),
        ]);
    case 'guide':
        return svgEl('svg', { ...stroke, 'stroke-width': 1.9 }, [
            svgEl('circle', { cx: 12, cy: 12, r: 7.5 }),
            svgEl('path', { d: 'M12 7.5l3.8 4.5L12 16.5 8.2 12z' }),
        ]);
    case 'menu':
        return svgEl('svg', { ...stroke, 'stroke-width': 1.9 }, [
            svgEl('path', { d: 'M4.5 7.5h15M4.5 16.5h15' }),
            svgEl('circle', { cx: 9.5, cy: 7.5, r: 2.2, fill: '#07090d' }),
            svgEl('circle', { cx: 14.5, cy: 16.5, r: 2.2, fill: '#07090d' }),
        ]);
    case 'keyboard':
        return svgEl('svg', { ...stroke, 'stroke-width': 1.8 }, [
            svgEl('rect', { x: 2.5, y: 5.5, width: 19, height: 13, rx: 2.5 }),
            svgEl('path', { d: 'M6 9.5h1.5M10 9.5h1.5M14 9.5h1.5M18 9.5h0.1M6.5 13h1.5M10.5 13h1.5M14.5 13h3M8 15.8h8' }),
        ]);
    case 'minus':
        return svgEl('svg', { ...stroke, width: 18, height: 18, 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M5.5 12h13' }),
        ]);
    case 'plus':
        return svgEl('svg', { ...stroke, width: 18, height: 18, 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M12 5.5v13M5.5 12h13' }),
        ]);
    case 'stick-l':
        return svgEl('svg', { ...stroke, viewBox: '0 0 24 24', 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M8.5 6.5v11h7' }),
        ]);
    case 'stick-r':
        return svgEl('svg', { ...stroke, viewBox: '0 0 24 24', 'stroke-width': 2.2 }, [
            svgEl('path', { d: 'M8 17.5v-11h4.6a3 3 0 0 1 0 6H8m4.6 0l3.2 5' }),
        ]);
    case 'stick-l3':
        return svgEl('svg', { ...stroke, viewBox: '0 0 32 24', 'stroke-width': 2.1 }, [
            svgEl('path', { d: 'M6 6.5v11h6.2M17.2 8.2a2.8 2.5 0 0 1 5.4.8c0 1.4-1.1 2.4-2.8 2.6 1.9.2 3.1 1.3 3.1 2.9 0 1.9-1.6 3.1-3.6 3.1a3.4 3.4 0 0 1-2.6-1' }),
        ]);
    case 'stick-r3':
        return svgEl('svg', { ...stroke, viewBox: '0 0 32 24', 'stroke-width': 2.1 }, [
            svgEl('path', { d: 'M5.5 17.5v-11h4a2.8 2.8 0 0 1 0 5.6h-4m4 0l2.8 5.4M17.5 8.2a2.8 2.5 0 0 1 5.4.8c0 1.4-1.1 2.4-2.8 2.6 1.9.2 3.1 1.3 3.1 2.9 0 1.9-1.6 3.1-3.6 3.1a3.4 3.4 0 0 1-2.6-1' }),
        ]);
    default:
        return svgEl('svg', stroke);
    }
}

function buildDpadSvg() {
    // Sculpted cross with smooth inner fillets and a subtle circular slide dish.
    const crossPath = [
        'M45 12 Q45 7 50 7 L70 7 Q75 7 75 12 L75 39 Q75 45 81 45 L108 45 Q113 45 113 50',
        'L113 70 Q113 75 108 75 L81 75 Q75 75 75 81 L75 108 Q75 113 70 113 L50 113',
        'Q45 113 45 108 L45 81 Q45 75 39 75 L12 75 Q7 75 7 70 L7 50 Q7 45 12 45',
        'L39 45 Q45 45 45 39 Z',
    ].join(' ');
    const arms = {
        12: {
            hl: 'M48 9.5 L72 9.5 Q73 9.5 73 11 L73 43 L47 43 L47 11 Q47 9.5 48 9.5 Z',
            arrow: 'M53 28 L60 20 L67 28',
        },
        13: {
            hl: 'M47 77 L73 77 L73 109 Q73 110.5 72 110.5 L48 110.5 Q47 110.5 47 109 Z',
            arrow: 'M53 92 L60 100 L67 92',
        },
        14: {
            hl: 'M9.5 48 Q9.5 47 11 47 L43 47 L43 73 L11 73 Q9.5 73 9.5 72 Z',
            arrow: 'M28 53 L20 60 L28 67',
        },
        15: {
            hl: 'M77 47 L109 47 Q110.5 47 110.5 48 L110.5 72 Q110.5 73 109 73 L77 73 Z',
            arrow: 'M92 53 L100 60 L92 67',
        },
    };
    const highlights = {};
    const children = [
        svgEl('circle', { class: 'touch-dpad-dish', cx: 60, cy: 60, r: 56 }),
        svgEl('path', { class: 'touch-dpad-body', d: crossPath }),
        svgEl('circle', { class: 'touch-dpad-center', cx: 60, cy: 60, r: 8.5 }),
    ];
    for (const [btnIndex, def] of Object.entries(arms)) {
        const hl = svgEl('path', { class: 'touch-dpad-arm-hl', d: def.hl });
        const baseArrow = svgEl('path', { class: 'touch-dpad-arrow', d: def.arrow });
        const activeArrow = svgEl('path', { class: 'touch-dpad-arrow-hl', d: def.arrow });
        highlights[btnIndex] = [hl, activeArrow];
        children.push(hl, baseArrow, activeArrow);
    }
    return { svg: svgEl('svg', { class: 'touch-dpad-svg', viewBox: '0 0 120 120' }, children), highlights };
}

function buildStickRingSvg() {
    return svgEl('svg', { class: 'touch-stick-ring-svg', viewBox: '0 0 100 100' }, [
        svgEl('circle', { class: 'touch-stick-track', cx: 50, cy: 50, r: 46 }),
        svgEl('circle', { class: 'touch-stick-inner-guide', cx: 50, cy: 50, r: 30 }),
        svgEl('circle', { class: 'touch-stick-ring-active', cx: 50, cy: 50, r: 46 }),
        svgEl('path', { class: 'touch-stick-ticks', d: 'M50 8v5M50 87v5M8 50h5M87 50h5' }),
    ]);
}

function cloneDefaultLayout() {
    const copy = {};
    for (const orient of ['landscape', 'portrait']) {
        copy[orient] = {};
        for (const [id, entry] of Object.entries(DEFAULT_LAYOUT[orient])) {
            copy[orient][id] = { ...entry };
        }
    }
    return copy;
}

function mergeLayout(base, incoming) {
    const merged = cloneDefaultLayout();
    for (const source of [base, incoming]) {
        if (!source || typeof source !== 'object') continue;
        for (const orient of ['landscape', 'portrait']) {
            const entries = source[orient];
            if (!entries || typeof entries !== 'object') continue;
            for (const [id, entry] of Object.entries(entries)) {
                if (!merged[orient][id] || !entry || typeof entry !== 'object') continue;
                const next = { ...merged[orient][id] };
                if (Number.isFinite(entry.x)) next.x = clamp(entry.x, 0.03, 0.97);
                if (Number.isFinite(entry.y)) next.y = clamp(entry.y, 0.03, 0.97);
                if (Number.isFinite(entry.scale)) next.scale = clamp(entry.scale, 0.6, 1.6);
                merged[orient][id] = next;
            }
        }
    }
    return merged;
}

function buildMousePayload(type, { dx = 0, dy = 0, button = 0, buttons = 0, clientX = 0, clientY = 0 }) {
    if (type === 'wheel') {
        const wheelEvent = new WheelEvent('wheel', {
            bubbles: true,
            cancelable: true,
            deltaX: dx,
            deltaY: dy,
            deltaMode: 0,
            clientX,
            clientY,
        });
        return { type, dx, dy, button: 0, buttons, event: wheelEvent, events: [wheelEvent] };
    }
    const pointerTypeName = type === 'move' ? 'pointermove' : type === 'down' ? 'pointerdown' : 'pointerup';
    const mouseTypeName = type === 'move' ? 'mousemove' : type === 'down' ? 'mousedown' : 'mouseup';
    const init = {
        bubbles: true,
        cancelable: true,
        button: type === 'move' ? -1 : button,
        buttons,
        clientX,
        clientY,
        movementX: dx,
        movementY: dy,
    };
    const pointerEvent = typeof PointerEvent === 'function'
        ? new PointerEvent(pointerTypeName, { ...init, pointerType: 'mouse', isPrimary: true })
        : new MouseEvent(mouseTypeName, init);
    const mouseEvent = new MouseEvent(mouseTypeName, { ...init, button: type === 'move' ? 0 : button });
    return {
        type,
        dx,
        dy,
        button: type === 'move' ? 0 : button,
        buttons,
        event: pointerEvent,
        mouseEvent,
        events: [pointerEvent, mouseEvent],
    };
}

function swallowEvent(event) {
    event.stopPropagation();
    if (event.cancelable) event.preventDefault();
}

export class TouchControls {
    constructor(container, { onMenu, onKeyboard, onMouse, storage } = {}) {
        if (!container) throw new Error('TouchControls requires a container element.');
        this._container = container;
        this._onMenu = onMenu || null;
        this._onKeyboard = onKeyboard || null;
        this._onMouse = onMouse || null;
        this._storage = storage || null;

        this._visible = false;
        this._mode = null; // 'gamepad' | 'mouse'
        this._editing = false;
        this._selectedId = null;
        this._orientation = 'landscape';

        this._pad = createVirtualPad();
        this._options = { ...DEFAULT_OPTIONS };
        this._layout = cloneDefaultLayout();
        this._loadStorage();

        // Runtime input ownership state (cleared completely on releaseAll).
        this._buttonOwners = new Map(); // buttonIndex -> Set<string token>
        this._discretePointers = new Map(); // pointerId -> { id, buttonIndex, action, el }
        this._abxyPointers = new Map(); // pointerId -> Set<buttonIndex>
        this._dpadPointers = new Map(); // pointerId -> Set<buttonIndex>
        this._sticks = {
            lstick: {
                axisX: 0, axisY: 1, clickButton: 10, pointerId: null,
                originX: 0, originY: 0, downTime: 0, maxDist: 0,
                clickHeld: false, lastTapUp: 0, lastTapX: 0, lastTapY: 0,
            },
            rstick: {
                axisX: 2, axisY: 3, clickButton: 11, pointerId: null,
                originX: 0, originY: 0, downTime: 0, maxDist: 0,
                clickHeld: false, lastTapUp: 0, lastTapX: 0, lastTapY: 0,
            },
        };

        // Edit mode gesture state.
        this._editPointers = new Map(); // pointerId -> { x, y }
        this._editDrag = null; // { id, pointerId, startX, startY, origX, origY }
        this._editPinch = null; // { id, p1, p2, startDist, startScale }

        // Mouse / trackpad mode gesture state.
        this._mouse = {
            pointers: new Map(), // pointerId -> { x, y, startX, startY, moved }
            mode: 'idle', // 'idle' | 'pending' | 'moving' | 'dragging' | 'two-pending' | 'scrolling'
            maxPointers: 0,
            startTime: 0,
            lastTapTime: 0,
            lastTapX: 0,
            lastTapY: 0,
            midX: 0,
            midY: 0,
            startMidX: 0,
            startMidY: 0,
            dragHeld: false,
            cursorX: 0,
            cursorY: 0,
        };
        this._trackpadUtilPointers = new Map(); // pointerId -> { action, el }

        // Cached layout geometry so pointermove never reads layout.
        this._safeRect = { left: 0, top: 0, width: 844, height: 390 };
        this._cache = {};

        this._controls = {};
        this._buildDom();
        this._bindGlobalEvents();
        this._applyVisualOptions();
        this._measure();
    }

    get visible() {
        return this._visible;
    }

    get pad() {
        if (!this._visible || this._mode !== 'gamepad') return null;
        return this._pad;
    }

    show(mode = 'gamepad') {
        const targetMode = mode === 'mouse' ? 'mouse' : 'gamepad';
        if (this._visible && this._mode !== targetMode) {
            this._releaseAll();
            if (this._editing && targetMode !== 'gamepad') this.edit(false);
        }
        this._mode = targetMode;
        this._visible = true;
        this._root.hidden = false;
        this._gamepadLayer.hidden = targetMode !== 'gamepad';
        this._mouseLayer.hidden = targetMode !== 'mouse';
        if (targetMode === 'gamepad') this._pad.timestamp = performance.now();
        this._measure();
    }

    hide() {
        this._releaseAll();
        if (this._editing) this.edit(false);
        this._visible = false;
        this._root.hidden = true;
    }

    setOptions(opts = {}) {
        if (!opts || typeof opts !== 'object') return;
        let layoutChanged = false;
        if (Number.isFinite(opts.opacity)) {
            this._options.opacity = clamp(opts.opacity, 0.15, 1);
        }
        if (Number.isFinite(opts.scale)) {
            this._options.scale = clamp(opts.scale, 0.6, 1.5);
            layoutChanged = true;
        }
        if (typeof opts.haptics === 'boolean') {
            this._options.haptics = opts.haptics;
        }
        if (opts.layout && typeof opts.layout === 'object') {
            this._layout = mergeLayout(this._layout, opts.layout);
            layoutChanged = true;
        }
        this._applyVisualOptions();
        if (layoutChanged) this._measure();
        this._saveStorage();
    }

    edit(on) {
        const next = Boolean(on);
        if (next === this._editing) return;
        this._releaseAll();
        if (next && (!this._visible || this._mode !== 'gamepad')) {
            this.show('gamepad');
        }
        this._editing = next;
        this._editPointers.clear();
        this._editDrag = null;
        this._editPinch = null;
        this._root.classList.toggle('touch-editing', next);
        this._editBar.hidden = !next;
        if (!next) {
            this._selectControl(null);
            this._saveStorage();
            this._measure();
        } else {
            this._updateEditBar();
            this._measure();
        }
    }

    destroy() {
        this._releaseAll();
        this._resizer?.disconnect();
        window.removeEventListener('blur', this._onWindowBlur);
        window.removeEventListener('pagehide', this._onWindowBlur);
        window.removeEventListener('resize', this._onResize);
        window.removeEventListener('orientationchange', this._onResize);
        document.removeEventListener('visibilitychange', this._onVisibilityChange);
        this._root.remove();
    }

    // --- Storage --------------------------------------------------------------

    _loadStorage() {
        if (!this._storage || typeof this._storage.get !== 'function') return;
        try {
            let raw = this._storage.get();
            if (typeof raw === 'string') raw = JSON.parse(raw);
            if (!raw || typeof raw !== 'object') return;
            if (Number.isFinite(raw.opacity)) this._options.opacity = clamp(raw.opacity, 0.15, 1);
            if (Number.isFinite(raw.scale)) this._options.scale = clamp(raw.scale, 0.6, 1.5);
            if (typeof raw.haptics === 'boolean') this._options.haptics = raw.haptics;
            if (raw.layout && typeof raw.layout === 'object') {
                this._layout = mergeLayout(null, raw.layout);
            }
        } catch {
            // Ignore corrupt persisted data and keep defaults.
        }
    }

    _saveStorage() {
        if (!this._storage || typeof this._storage.set !== 'function') return;
        try {
            const payload = {
                opacity: round4(this._options.opacity),
                scale: round4(this._options.scale),
                haptics: this._options.haptics,
                layout: {
                    landscape: {},
                    portrait: {},
                },
            };
            for (const orient of ['landscape', 'portrait']) {
                for (const [id, entry] of Object.entries(this._layout[orient])) {
                    payload.layout[orient][id] = {
                        x: round4(entry.x),
                        y: round4(entry.y),
                        scale: round4(entry.scale),
                    };
                }
            }
            this._storage.set(payload);
        } catch {
            // Storage may be unavailable in private browsing modes.
        }
    }

    _applyVisualOptions() {
        this._root.style.setProperty('--touch-opacity', String(this._options.opacity));
    }

    _vibrate(ms = 10) {
        if (!this._options.haptics) return;
        try {
            navigator.vibrate?.(ms);
        } catch {
            // Ignore browsers that block or do not implement vibration.
        }
    }

    // --- DOM Construction -----------------------------------------------------

    _buildDom() {
        this._root = document.createElement('div');
        this._root.className = 'touch-root touch-landscape';
        this._root.hidden = true;

        this._safe = document.createElement('div');
        this._safe.className = 'touch-safe';
        this._root.appendChild(this._safe);

        this._gamepadLayer = document.createElement('div');
        this._gamepadLayer.className = 'touch-layer touch-gamepad-layer';
        this._safe.appendChild(this._gamepadLayer);

        this._portraitDivider = document.createElement('div');
        this._portraitDivider.className = 'touch-portrait-divider';
        this._gamepadLayer.appendChild(this._portraitDivider);

        this._mouseLayer = document.createElement('div');
        this._mouseLayer.className = 'touch-layer touch-mouse-layer';
        this._mouseLayer.hidden = true;
        this._safe.appendChild(this._mouseLayer);

        this._buildGamepadControls();
        this._buildMouseLayer();
        this._buildEditToolbar();

        this._container.appendChild(this._root);
    }

    _buildGamepadControls() {
        // Triggers and bumpers
        this._addDiscreteControl('lt', { buttonIndex: 6, glyph: 'lt', kind: 'trigger', label: 'Left trigger' });
        this._addDiscreteControl('lb', { buttonIndex: 4, glyph: 'lb', kind: 'bumper', label: 'Left bumper' });
        this._addDiscreteControl('rb', { buttonIndex: 5, glyph: 'rb', kind: 'bumper', label: 'Right bumper' });
        this._addDiscreteControl('rt', { buttonIndex: 7, glyph: 'rt', kind: 'trigger', label: 'Right trigger' });

        // System & utility buttons
        this._addDiscreteControl('select', { buttonIndex: 8, glyph: 'select', kind: 'pill', label: 'Select' });
        this._addDiscreteControl('start', { buttonIndex: 9, glyph: 'start', kind: 'pill', label: 'Start' });
        this._addDiscreteControl('guide', { buttonIndex: 16, glyph: 'guide', kind: 'guide', label: 'Guide' });
        this._addDiscreteControl('menu', { action: 'menu', glyph: 'menu', kind: 'pill', label: 'Menu' });
        this._addDiscreteControl('keyboard', { action: 'keyboard', glyph: 'keyboard', kind: 'pill', label: 'Keyboard' });

        // Floating analog sticks
        this._addStickControl('lstick', 'L');
        this._addStickControl('rstick', 'R');

        // D-pad
        this._addDpadControl();

        // A B X Y face button cluster
        this._addAbxyControl();
    }

    _guardSurface(el) {
        for (const type of ['touchstart', 'touchmove', 'touchend', 'touchcancel', 'mousedown', 'mousemove', 'mouseup', 'click', 'dblclick', 'contextmenu', 'wheel']) {
            el.addEventListener(type, swallowEvent, { passive: false });
        }
    }

    _addDiscreteControl(id, { buttonIndex = null, action = null, glyph, kind, label }) {
        const el = document.createElement('div');
        el.className = `touch-ctrl touch-btn touch-${kind}`;
        el.dataset.touchControl = id;
        el.setAttribute('role', 'button');
        el.setAttribute('aria-label', label);

        const cap = document.createElement('div');
        cap.className = 'touch-cap';
        const glow = document.createElement('div');
        glow.className = 'touch-cap-glow';
        cap.appendChild(glow);
        cap.appendChild(glyphSvg(glyph));
        el.appendChild(cap);

        this._guardSurface(el);
        el.addEventListener('pointerdown', (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerDown(id, e); return; }
            try { el.setPointerCapture(e.pointerId); } catch {}
            this._discretePointers.set(e.pointerId, { id, buttonIndex, action, el });
            el.classList.add('touch-pressed');
            if (buttonIndex !== null) {
                this._setButtonOwner(buttonIndex, `d:${e.pointerId}`, true);
            }
            this._vibrate(10);
        });
        el.addEventListener('pointermove', (e) => {
            swallowEvent(e);
            if (this._editing) this._onEditPointerMove(e);
        });
        const endDiscrete = (e, cancelled) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerUp(e); return; }
            const entry = this._discretePointers.get(e.pointerId);
            if (!entry) return;
            this._discretePointers.delete(e.pointerId);
            const stillHeld = [...this._discretePointers.values()].some((item) => item.id === entry.id);
            if (!stillHeld) entry.el.classList.remove('touch-pressed');
            if (entry.buttonIndex !== null) {
                this._setButtonOwner(entry.buttonIndex, `d:${e.pointerId}`, false);
            }
            if (!cancelled && entry.action) {
                const cached = this._cache[entry.id];
                const within = !cached || (
                    Math.abs(e.clientX - cached.cx) <= cached.w * 0.85
                    && Math.abs(e.clientY - cached.cy) <= cached.h * 0.85
                );
                if (within) {
                    if (entry.action === 'menu') this._onMenu?.();
                    else if (entry.action === 'keyboard') this._onKeyboard?.();
                }
            }
        };
        el.addEventListener('pointerup', (e) => endDiscrete(e, false));
        el.addEventListener('pointercancel', (e) => endDiscrete(e, true));
        el.addEventListener('lostpointercapture', (e) => endDiscrete(e, true));

        this._gamepadLayer.appendChild(el);
        this._controls[id] = { id, kind, el };
    }

    _addStickControl(id, shortLabel) {
        const el = document.createElement('div');
        el.className = 'touch-ctrl touch-stick-zone';
        el.dataset.touchControl = id;
        el.setAttribute('role', 'slider');
        el.setAttribute('aria-label', id === 'lstick' ? 'Left stick' : 'Right stick');

        const anchor = document.createElement('div');
        anchor.className = 'touch-stick-anchor';
        const ring = document.createElement('div');
        ring.className = 'touch-stick-ring';
        ring.appendChild(buildStickRingSvg());

        const knob = document.createElement('div');
        knob.className = 'touch-stick-knob';
        const knobGlow = document.createElement('div');
        knobGlow.className = 'touch-stick-knob-glow';
        const label = document.createElement('span');
        label.className = 'touch-stick-label';
        const baseGlyph = glyphSvg(shortLabel === 'L' ? 'stick-l' : 'stick-r');
        baseGlyph.classList.add('touch-stick-glyph-base');
        const clickGlyph = glyphSvg(shortLabel === 'L' ? 'stick-l3' : 'stick-r3');
        clickGlyph.classList.add('touch-stick-glyph-click');
        label.append(baseGlyph, clickGlyph);
        knob.append(knobGlow, label);

        ring.appendChild(knob);
        anchor.appendChild(ring);
        el.appendChild(anchor);

        this._guardSurface(el);
        const state = this._sticks[id];

        el.addEventListener('pointerdown', (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerDown(id, e); return; }
            if (state.pointerId !== null) return;
            const cached = this._cache[id];
            if (!cached) return;
            try { el.setPointerCapture(e.pointerId); } catch {}
            const now = performance.now();
            state.pointerId = e.pointerId;
            state.originX = e.clientX;
            state.originY = e.clientY;
            state.downTime = now;
            state.maxDist = 0;

            // Double-tap and hold activates L3 / R3.
            if (now - state.lastTapUp <= L3_TAP_WINDOW_MS
                && Math.hypot(e.clientX - state.lastTapX, e.clientY - state.lastTapY) <= L3_DOUBLE_DIST) {
                state.clickHeld = true;
                state.lastTapUp = 0;
                el.classList.add('touch-l3');
                this._setButtonOwner(state.clickButton, `stick:${id}`, true);
                this._vibrate(14);
            } else {
                state.clickHeld = false;
                this._vibrate(6);
            }

            // Float the stick ring to where the thumb landed inside the zone.
            const offsetX = e.clientX - cached.cx;
            const offsetY = e.clientY - cached.cy;
            anchor.style.transform = `translate3d(${cached.restX + offsetX}px, ${cached.restY + offsetY}px, 0)`;
            knob.style.transform = 'translate3d(0px, 0px, 0)';
            el.classList.add('touch-active');
        });

        el.addEventListener('pointermove', (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerMove(e); return; }
            if (state.pointerId !== e.pointerId) return;
            const cached = this._cache[id];
            if (!cached) return;

            const dx = e.clientX - state.originX;
            const dy = e.clientY - state.originY;
            const dist = Math.hypot(dx, dy);
            if (dist > state.maxDist) state.maxDist = dist;

            const maxR = cached.maxRadius;
            const norm = maxR > 0 ? dist / maxR : 0;
            let ax = 0;
            let ay = 0;
            if (norm > DEADZONE && dist > 0) {
                const clamped = Math.min(norm, 1);
                const scaled = (clamped - DEADZONE) / (1 - DEADZONE);
                ax = (dx / dist) * scaled;
                ay = (dy / dist) * scaled;
            }
            this._setAxes(state.axisX, ax, state.axisY, ay);

            const vx = dist > maxR && dist > 0 ? (dx / dist) * maxR : dx;
            const vy = dist > maxR && dist > 0 ? (dy / dist) * maxR : dy;
            knob.style.transform = `translate3d(${vx}px, ${vy}px, 0)`;
        });

        const endStick = (e, cancelled) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerUp(e); return; }
            if (state.pointerId !== e.pointerId) return;
            const now = performance.now();
            if (!cancelled && !state.clickHeld
                && now - state.downTime <= L3_TAP_HOLD_MAX_MS
                && state.maxDist <= L3_TAP_MAX_DIST) {
                state.lastTapUp = now;
                state.lastTapX = e.clientX;
                state.lastTapY = e.clientY;
            }
            this._resetStick(id);
        };

        el.addEventListener('pointerup', (e) => endStick(e, false));
        el.addEventListener('pointercancel', (e) => endStick(e, true));
        el.addEventListener('lostpointercapture', (e) => endStick(e, true));

        this._gamepadLayer.appendChild(el);
        this._controls[id] = { id, kind: 'stick', el, anchor, ring, knob };
    }

    _resetStick(id) {
        const state = this._sticks[id];
        const ctrl = this._controls[id];
        const cached = this._cache[id];
        state.pointerId = null;
        if (state.clickHeld) {
            state.clickHeld = false;
            this._setButtonOwner(state.clickButton, `stick:${id}`, false);
        }
        this._setAxes(state.axisX, 0, state.axisY, 0);
        ctrl.el.classList.remove('touch-active', 'touch-l3');
        if (cached) {
            ctrl.anchor.style.transform = `translate3d(${cached.restX}px, ${cached.restY}px, 0)`;
        }
        ctrl.knob.style.transform = 'translate3d(0px, 0px, 0)';
    }

    _addDpadControl() {
        const el = document.createElement('div');
        el.className = 'touch-ctrl touch-dpad';
        el.dataset.touchControl = 'dpad';
        el.setAttribute('role', 'group');
        el.setAttribute('aria-label', 'D-pad');

        const { svg, highlights } = buildDpadSvg();
        el.appendChild(svg);
        this._guardSurface(el);

        const updatePointer = (e) => {
            const cached = this._cache.dpad;
            if (!cached) return;
            const dx = e.clientX - cached.cx;
            const dy = e.clientY - cached.cy;
            const dist = Math.hypot(dx, dy);
            const next = new Set();
            if (dist >= cached.radius * 0.16) {
                const deg = Math.atan2(dy, dx) * (180 / Math.PI);
                if (deg > -157.5 && deg < -22.5) next.add(12); // Up
                if (deg > 22.5 && deg < 157.5) next.add(13);   // Down
                if (deg > 112.5 || deg < -112.5) next.add(14); // Left
                if (deg > -67.5 && deg < 67.5) next.add(15);   // Right
            }
            const prev = this._dpadPointers.get(e.pointerId) || new Set();
            let newlyPressed = false;
            for (const b of [12, 13, 14, 15]) {
                const has = next.has(b);
                if (has && !prev.has(b)) newlyPressed = true;
                this._setButtonOwner(b, `dpad:${e.pointerId}`, has);
            }
            this._dpadPointers.set(e.pointerId, next);
            this._syncDpadVisuals();
            if (newlyPressed) this._vibrate(8);
        };

        el.addEventListener('pointerdown', (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerDown('dpad', e); return; }
            try { el.setPointerCapture(e.pointerId); } catch {}
            updatePointer(e);
        });
        el.addEventListener('pointermove', (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerMove(e); return; }
            if (!this._dpadPointers.has(e.pointerId)) return;
            updatePointer(e);
        });
        const endDpad = (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerUp(e); return; }
            if (!this._dpadPointers.has(e.pointerId)) return;
            this._dpadPointers.delete(e.pointerId);
            for (const b of [12, 13, 14, 15]) {
                this._setButtonOwner(b, `dpad:${e.pointerId}`, false);
            }
            this._syncDpadVisuals();
        };
        el.addEventListener('pointerup', endDpad);
        el.addEventListener('pointercancel', endDpad);
        el.addEventListener('lostpointercapture', endDpad);

        this._gamepadLayer.appendChild(el);
        this._controls.dpad = { id: 'dpad', kind: 'dpad', el, highlights };
    }

    _syncDpadVisuals() {
        const { highlights } = this._controls.dpad;
        for (const b of [12, 13, 14, 15]) {
            const pressed = this._pad.buttons[b].pressed;
            for (const node of highlights[b]) {
                node.classList.toggle('touch-pressed', pressed);
            }
        }
    }

    _addAbxyControl() {
        const el = document.createElement('div');
        el.className = 'touch-ctrl touch-abxy';
        el.dataset.touchControl = 'abxy';
        el.setAttribute('role', 'group');
        el.setAttribute('aria-label', 'Face buttons');

        const buttons = {};
        for (const def of FACE_DEFS) {
            const btn = document.createElement('div');
            btn.className = `touch-face-btn touch-face-${def.id}`;
            btn.dataset.touchButton = String(def.index);
            const glow = document.createElement('div');
            glow.className = 'touch-face-glow';
            btn.appendChild(glow);
            btn.appendChild(glyphSvg(def.id, 20));
            el.appendChild(btn);
            buttons[def.index] = btn;
        }
        this._guardSurface(el);

        const hitTest = (x, y) => {
            const cached = this._cache.abxy;
            if (!cached) return new Set();
            const scored = cached.buttons.map((b) => ({
                index: b.index,
                r: b.r,
                dist: Math.hypot(x - b.cx, y - b.cy),
            })).sort((a, b) => a.dist - b.dist);

            const active = new Set();
            const [first, second] = scored;
            if (first.dist <= first.r * 1.25) {
                active.add(first.index);
            }
            // Allow a single thumb resting between two adjacent face buttons to press both.
            const pairKey = first.index < second.index
                ? `${first.index}-${second.index}`
                : `${second.index}-${first.index}`;
            if (ADJACENT_FACES.has(pairKey)
                && first.dist <= first.r * 1.52
                && second.dist <= second.r * 1.52
                && Math.abs(first.dist - second.dist) <= first.r * 0.42) {
                active.add(first.index);
                active.add(second.index);
            }
            return active;
        };

        const updatePointer = (e) => {
            const next = hitTest(e.clientX, e.clientY);
            const prev = this._abxyPointers.get(e.pointerId) || new Set();
            let newlyPressed = false;
            for (const b of [0, 1, 2, 3]) {
                const has = next.has(b);
                if (has && !prev.has(b)) newlyPressed = true;
                this._setButtonOwner(b, `abxy:${e.pointerId}`, has);
            }
            this._abxyPointers.set(e.pointerId, next);
            this._syncAbxyVisuals();
            if (newlyPressed) this._vibrate(10);
        };

        el.addEventListener('pointerdown', (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerDown('abxy', e); return; }
            try { el.setPointerCapture(e.pointerId); } catch {}
            updatePointer(e);
        });
        el.addEventListener('pointermove', (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerMove(e); return; }
            if (!this._abxyPointers.has(e.pointerId)) return;
            updatePointer(e);
        });
        const endAbxy = (e) => {
            swallowEvent(e);
            if (this._editing) { this._onEditPointerUp(e); return; }
            if (!this._abxyPointers.has(e.pointerId)) return;
            this._abxyPointers.delete(e.pointerId);
            for (const b of [0, 1, 2, 3]) {
                this._setButtonOwner(b, `abxy:${e.pointerId}`, false);
            }
            this._syncAbxyVisuals();
        };
        el.addEventListener('pointerup', endAbxy);
        el.addEventListener('pointercancel', endAbxy);
        el.addEventListener('lostpointercapture', endAbxy);

        this._gamepadLayer.appendChild(el);
        this._controls.abxy = { id: 'abxy', kind: 'abxy', el, buttons };
    }

    _syncAbxyVisuals() {
        const { buttons } = this._controls.abxy;
        for (const b of [0, 1, 2, 3]) {
            buttons[b].classList.toggle('touch-pressed', this._pad.buttons[b].pressed);
        }
    }

    // --- Mouse / Trackpad Surface --------------------------------------------

    _buildMouseLayer() {
        const pad = document.createElement('div');
        pad.className = 'touch-trackpad';
        pad.setAttribute('aria-label', 'Touch trackpad');

        const corners = document.createElement('div');
        corners.className = 'touch-trackpad-corners';
        for (const pos of ['tl', 'tr', 'bl', 'br']) {
            const c = document.createElement('span');
            c.className = `touch-trackpad-corner touch-trackpad-corner-${pos}`;
            corners.appendChild(c);
        }
        pad.appendChild(corners);

        const hint = document.createElement('div');
        hint.className = 'touch-trackpad-hint';
        hint.textContent = 'Drag move  ·  Tap click  ·  2-finger right click / scroll';
        pad.appendChild(hint);

        this._ripple = document.createElement('div');
        this._ripple.className = 'touch-ripple';
        pad.appendChild(this._ripple);

        // Minimal top utility bar so Menu & Keyboard stay reachable in mouse mode.
        const bar = document.createElement('div');
        bar.className = 'touch-trackpad-bar';
        this._guardSurface(bar);

        const makeUtil = (action, glyph, label) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'touch-trackpad-util';
            btn.setAttribute('aria-label', label);
            const cap = document.createElement('div');
            cap.className = 'touch-cap';
            const glow = document.createElement('div');
            glow.className = 'touch-cap-glow';
            cap.append(glow, glyphSvg(glyph));
            btn.appendChild(cap);
            this._guardSurface(btn);
            btn.addEventListener('pointerdown', (e) => {
                swallowEvent(e);
                try { btn.setPointerCapture(e.pointerId); } catch {}
                this._trackpadUtilPointers.set(e.pointerId, { action, el: btn });
                btn.classList.add('touch-pressed');
                this._vibrate(10);
            });
            const endUtil = (e, cancelled) => {
                swallowEvent(e);
                const item = this._trackpadUtilPointers.get(e.pointerId);
                if (!item) return;
                this._trackpadUtilPointers.delete(e.pointerId);
                item.el.classList.remove('touch-pressed');
                if (!cancelled) {
                    if (item.action === 'menu') this._onMenu?.();
                    else if (item.action === 'keyboard') this._onKeyboard?.();
                }
            };
            btn.addEventListener('pointerup', (e) => endUtil(e, false));
            btn.addEventListener('pointercancel', (e) => endUtil(e, true));
            btn.addEventListener('lostpointercapture', (e) => endUtil(e, true));
            return btn;
        };

        const chip = document.createElement('div');
        chip.className = 'touch-trackpad-chip';
        const dot = document.createElement('span');
        dot.className = 'touch-trackpad-dot';
        const chipText = document.createElement('span');
        chipText.textContent = 'Trackpad';
        chip.append(dot, chipText);

        bar.append(
            makeUtil('menu', 'menu', 'Menu'),
            chip,
            makeUtil('keyboard', 'keyboard', 'Keyboard'),
        );
        pad.appendChild(bar);

        this._guardSurface(pad);
        pad.addEventListener('pointerdown', (e) => this._onMousePointerDown(e));
        pad.addEventListener('pointermove', (e) => this._onMousePointerMove(e));
        pad.addEventListener('pointerup', (e) => this._onMousePointerUp(e, false));
        pad.addEventListener('pointercancel', (e) => this._onMousePointerUp(e, true));
        pad.addEventListener('lostpointercapture', (e) => this._onMousePointerUp(e, true));

        this._trackpad = pad;
        this._mouseLayer.appendChild(pad);
    }

    _emitMouse(type, details) {
        if (!this._onMouse) return;
        const payload = buildMousePayload(type, {
            ...details,
            clientX: this._mouse.cursorX,
            clientY: this._mouse.cursorY,
        });
        this._onMouse(payload);
    }

    _showRipple(clientX, clientY) {
        const x = clientX - this._safeRect.left;
        const y = clientY - this._safeRect.top;
        this._ripple.style.transform = `translate3d(${x}px, ${y}px, 0)`;
        this._ripple.classList.add('touch-visible');
    }

    _hideRipple() {
        this._ripple.classList.remove('touch-visible');
    }

    _onMousePointerDown(e) {
        swallowEvent(e);
        if (this._mode !== 'mouse') return;
        try { this._trackpad.setPointerCapture(e.pointerId); } catch {}
        const m = this._mouse;
        const now = performance.now();
        m.pointers.set(e.pointerId, {
            x: e.clientX,
            y: e.clientY,
            startX: e.clientX,
            startY: e.clientY,
            moved: 0,
        });
        m.cursorX = e.clientX;
        m.cursorY = e.clientY;
        const count = m.pointers.size;
        if (count > m.maxPointers) m.maxPointers = count;

        this._showRipple(e.clientX, e.clientY);

        if (count === 1) {
            m.startTime = now;
            if (now - m.lastTapTime <= MOUSE_DOUBLE_MS
                && Math.hypot(e.clientX - m.lastTapX, e.clientY - m.lastTapY) <= MOUSE_DOUBLE_DIST) {
                // Double tap and hold starts left-button drag immediately.
                m.mode = 'dragging';
                m.dragHeld = true;
                m.lastTapTime = 0;
                this._emitMouse('down', { button: 0, buttons: 1 });
                this._vibrate(12);
            } else {
                m.mode = 'pending';
            }
        } else if (count === 2) {
            if (m.dragHeld) {
                m.dragHeld = false;
                this._emitMouse('up', { button: 0, buttons: 0 });
            }
            const [p1, p2] = [...m.pointers.values()];
            m.midX = m.startMidX = (p1.x + p2.x) / 2;
            m.midY = m.startMidY = (p1.y + p2.y) / 2;
            m.mode = 'two-pending';
        }
    }

    _onMousePointerMove(e) {
        swallowEvent(e);
        const m = this._mouse;
        const p = m.pointers.get(e.pointerId);
        if (!p) return;

        const dx = e.clientX - p.x;
        const dy = e.clientY - p.y;
        p.x = e.clientX;
        p.y = e.clientY;
        const distFromStart = Math.hypot(p.x - p.startX, p.y - p.startY);
        if (distFromStart > p.moved) p.moved = distFromStart;
        m.cursorX = e.clientX;
        m.cursorY = e.clientY;

        if (m.pointers.size >= 2) {
            const [p1, p2] = [...m.pointers.values()];
            const nextMidX = (p1.x + p2.x) / 2;
            const nextMidY = (p1.y + p2.y) / 2;
            const mdx = nextMidX - m.midX;
            const mdy = nextMidY - m.midY;
            m.midX = nextMidX;
            m.midY = nextMidY;
            this._showRipple(nextMidX, nextMidY);

            if (m.mode === 'two-pending'
                && Math.hypot(nextMidX - m.startMidX, nextMidY - m.startMidY) > 6) {
                m.mode = 'scrolling';
            }
            if (m.mode === 'scrolling' && (mdx !== 0 || mdy !== 0)) {
                this._emitMouse('wheel', { dx: -mdx, dy: -mdy, buttons: 0 });
            }
            return;
        }

        this._showRipple(e.clientX, e.clientY);

        if (m.mode === 'pending' && distFromStart > MOUSE_TAP_SLOP) {
            m.mode = 'moving';
        }
        if ((m.mode === 'moving' || m.mode === 'dragging') && (dx !== 0 || dy !== 0)) {
            this._emitMouse('move', { dx, dy, buttons: m.dragHeld ? 1 : 0 });
        }
    }

    _onMousePointerUp(e, cancelled) {
        swallowEvent(e);
        const m = this._mouse;
        const p = m.pointers.get(e.pointerId);
        if (!p) return;
        m.pointers.delete(e.pointerId);

        const now = performance.now();

        if (m.pointers.size === 0) {
            this._hideRipple();
            if (m.dragHeld) {
                m.dragHeld = false;
                this._emitMouse('up', { button: 0, buttons: 0 });
            } else if (!cancelled) {
                if (m.maxPointers === 1
                    && m.mode === 'pending'
                    && p.moved <= MOUSE_TAP_SLOP
                    && now - m.startTime <= MOUSE_TAP_MAX_MS) {
                    // Single tap -> left click.
                    m.lastTapTime = now;
                    m.lastTapX = e.clientX;
                    m.lastTapY = e.clientY;
                    this._emitMouse('down', { button: 0, buttons: 1 });
                    this._emitMouse('up', { button: 0, buttons: 0 });
                    this._vibrate(8);
                } else if (m.maxPointers === 2
                    && m.mode === 'two-pending'
                    && p.moved <= MOUSE_TWO_FINGER_SLOP
                    && now - m.startTime <= MOUSE_TWO_FINGER_MS) {
                    // Two-finger tap -> right click.
                    m.lastTapTime = 0;
                    this._emitMouse('down', { button: 2, buttons: 2 });
                    this._emitMouse('up', { button: 2, buttons: 0 });
                    this._vibrate(10);
                }
            }
            m.mode = 'idle';
            m.maxPointers = 0;
        }
    }

    // --- Edit Mode Toolbar & Gestures ----------------------------------------

    _buildEditToolbar() {
        const bar = document.createElement('div');
        bar.className = 'touch-edit-bar';
        bar.hidden = true;
        bar.setAttribute('role', 'toolbar');
        bar.setAttribute('aria-label', 'Edit touch controls');

        const info = document.createElement('div');
        info.className = 'touch-edit-info';
        this._editTitle = document.createElement('span');
        this._editTitle.className = 'touch-edit-title';
        this._editSub = document.createElement('span');
        this._editSub.className = 'touch-edit-sub';
        info.append(this._editTitle, this._editSub);

        const makeBtn = (className, label, content, handler) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = `touch-edit-btn ${className}`.trim();
            btn.setAttribute('aria-label', label);
            if (typeof content === 'string') btn.textContent = content;
            else btn.appendChild(content);
            this._guardSurface(btn);
            btn.addEventListener('pointerdown', (e) => {
                swallowEvent(e);
                handler();
            });
            return btn;
        };

        this._editMinus = makeBtn('touch-edit-step', 'Decrease size', glyphSvg('minus'), () => this._stepSelectedScale(-0.1));
        this._editPlus = makeBtn('touch-edit-step', 'Increase size', glyphSvg('plus'), () => this._stepSelectedScale(0.1));
        const sep = document.createElement('span');
        sep.className = 'touch-edit-sep';
        this._editReset = makeBtn('touch-edit-reset', 'Reset layout', 'Reset', () => this._resetOrientationLayout());
        this._editDone = makeBtn('touch-edit-primary touch-edit-done', 'Done editing', 'Done', () => this.edit(false));

        bar.append(info, this._editMinus, this._editPlus, sep, this._editReset, this._editDone);
        this._guardSurface(bar);
        this._safe.appendChild(bar);
        this._editBar = bar;

        // Allow pinching anywhere on the overlay while editing a selected control.
        this._guardSurface(this._root);
        this._root.addEventListener('pointerdown', (e) => {
            if (!this._editing) return;
            if (e.target !== this._root && e.target !== this._safe) return;
            swallowEvent(e);
            this._onEditPointerDown(this._selectedId, e);
        });
        this._root.addEventListener('pointermove', (e) => {
            if (!this._editing) return;
            swallowEvent(e);
            this._onEditPointerMove(e);
        });
        const endRootEdit = (e) => {
            if (!this._editing) return;
            swallowEvent(e);
            this._onEditPointerUp(e);
        };
        this._root.addEventListener('pointerup', endRootEdit);
        this._root.addEventListener('pointercancel', endRootEdit);
        this._root.addEventListener('lostpointercapture', endRootEdit);
    }

    _selectControl(id) {
        if (this._selectedId && this._controls[this._selectedId]) {
            this._controls[this._selectedId].el.classList.remove('touch-selected');
        }
        this._selectedId = id;
        if (id && this._controls[id]) {
            this._controls[id].el.classList.add('touch-selected');
        }
        this._updateEditBar();
    }

    _updateEditBar() {
        const id = this._selectedId;
        if (id) {
            const entry = this._layout[this._orientation][id];
            this._editTitle.textContent = CONTROL_LABELS[id] || id;
            this._editSub.textContent = `${Math.round((entry?.scale ?? 1) * 100)}%`;
        } else {
            this._editTitle.textContent = 'All controls';
            this._editSub.textContent = `${Math.round(this._options.scale * 100)}%`;
        }
    }

    _stepSelectedScale(delta) {
        if (this._selectedId) {
            const entry = this._layout[this._orientation][this._selectedId];
            entry.scale = round4(clamp((entry.scale ?? 1) + delta, 0.6, 1.6));
        } else {
            this._options.scale = round4(clamp(this._options.scale + delta, 0.6, 1.5));
        }
        this._updateEditBar();
        this._measure();
        this._saveStorage();
        this._vibrate(8);
    }

    _resetOrientationLayout() {
        const defaults = DEFAULT_LAYOUT[this._orientation];
        for (const [id, entry] of Object.entries(defaults)) {
            this._layout[this._orientation][id] = { ...entry };
        }
        this._options.scale = DEFAULT_OPTIONS.scale;
        this._updateEditBar();
        this._measure();
        this._saveStorage();
        this._vibrate(12);
    }

    _onEditPointerDown(id, e) {
        if (id) this._selectControl(id);
        this._editPointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
        const target = e.currentTarget;
        try { target?.setPointerCapture?.(e.pointerId); } catch {}

        if (this._editPointers.size === 1 && id) {
            const entry = this._layout[this._orientation][id];
            this._editDrag = {
                id,
                pointerId: e.pointerId,
                startX: e.clientX,
                startY: e.clientY,
                origX: entry.x,
                origY: entry.y,
            };
            this._editPinch = null;
        } else if (this._editPointers.size === 2) {
            const targetId = id || this._selectedId;
            if (!targetId) return;
            const entries = [...this._editPointers.entries()];
            const [p1, a] = entries[0];
            const [p2, b] = entries[1];
            const startDist = Math.hypot(b.x - a.x, b.y - a.y);
            const entry = this._layout[this._orientation][targetId];
            this._editDrag = null;
            this._editPinch = {
                id: targetId,
                p1,
                p2,
                startDist: Math.max(startDist, 20),
                startScale: entry.scale ?? 1,
            };
        }
    }

    _onEditPointerMove(e) {
        const pt = this._editPointers.get(e.pointerId);
        if (!pt) return;
        pt.x = e.clientX;
        pt.y = e.clientY;

        if (this._editPinch) {
            const a = this._editPointers.get(this._editPinch.p1);
            const b = this._editPointers.get(this._editPinch.p2);
            if (!a || !b) return;
            const dist = Math.hypot(b.x - a.x, b.y - a.y);
            const entry = this._layout[this._orientation][this._editPinch.id];
            entry.scale = round4(clamp(this._editPinch.startScale * (dist / this._editPinch.startDist), 0.6, 1.6));
            this._applyControlGeometry(this._editPinch.id);
            this._updateEditBar();
            return;
        }

        if (this._editDrag && this._editDrag.pointerId === e.pointerId) {
            const { id, startX, startY, origX, origY } = this._editDrag;
            const { width, height } = this._safeRect;
            if (width <= 0 || height <= 0) return;
            const cached = this._cache[id];
            const padX = cached ? Math.min(0.45, (cached.w / 2 + 4) / width) : 0.05;
            const padY = cached ? Math.min(0.45, (cached.h / 2 + 4) / height) : 0.05;
            const entry = this._layout[this._orientation][id];
            entry.x = round4(clamp(origX + (e.clientX - startX) / width, padX, 1 - padX));
            entry.y = round4(clamp(origY + (e.clientY - startY) / height, padY, 1 - padY));
            this._applyControlGeometry(id);
        }
    }

    _onEditPointerUp(e) {
        if (!this._editPointers.has(e.pointerId)) return;
        this._editPointers.delete(e.pointerId);
        const changed = Boolean(this._editDrag || this._editPinch);
        if (this._editDrag && this._editDrag.pointerId === e.pointerId) {
            this._editDrag = null;
        }
        if (this._editPinch && (this._editPinch.p1 === e.pointerId || this._editPinch.p2 === e.pointerId)) {
            this._editPinch = null;
        }
        if (changed) this._saveStorage();
    }

    // --- Gamepad State & Release ---------------------------------------------

    _setButtonOwner(buttonIndex, token, pressed) {
        let owners = this._buttonOwners.get(buttonIndex);
        if (!owners) {
            owners = new Set();
            this._buttonOwners.set(buttonIndex, owners);
        }
        if (pressed) owners.add(token);
        else owners.delete(token);

        const active = owners.size > 0;
        const btn = this._pad.buttons[buttonIndex];
        if (btn.pressed !== active) {
            btn.pressed = active;
            btn.touched = active;
            btn.value = active ? 1 : 0;
            this._pad.timestamp = performance.now();
        }
    }

    _setAxes(ix, x, iy, y) {
        const rx = Math.abs(x) < 1e-4 ? 0 : x;
        const ry = Math.abs(y) < 1e-4 ? 0 : y;
        if (this._pad.axes[ix] !== rx || this._pad.axes[iy] !== ry) {
            this._pad.axes[ix] = rx;
            this._pad.axes[iy] = ry;
            this._pad.timestamp = performance.now();
        }
    }

    _releaseAll() {
        // Release discrete buttons
        for (const entry of this._discretePointers.values()) {
            entry.el.classList.remove('touch-pressed');
        }
        this._discretePointers.clear();

        // Release ABXY & D-pad
        this._abxyPointers.clear();
        this._dpadPointers.clear();

        // Release sticks
        for (const id of ['lstick', 'rstick']) {
            if (this._controls[id]) this._resetStick(id);
        }

        // Clear every button and axis on the virtual Gamepad
        this._buttonOwners.clear();
        for (let i = 0; i < this._pad.buttons.length; i += 1) {
            const btn = this._pad.buttons[i];
            btn.pressed = false;
            btn.touched = false;
            btn.value = 0;
        }
        for (let i = 0; i < this._pad.axes.length; i += 1) {
            this._pad.axes[i] = 0;
        }
        this._pad.timestamp = performance.now();

        if (this._controls.dpad) this._syncDpadVisuals();
        if (this._controls.abxy) this._syncAbxyVisuals();

        // Release trackpad utility buttons
        for (const item of this._trackpadUtilPointers.values()) {
            item.el.classList.remove('touch-pressed');
        }
        this._trackpadUtilPointers.clear();

        // Release active mouse drag & trackpad pointers
        if (this._mouse.dragHeld) {
            this._mouse.dragHeld = false;
            this._emitMouse('up', { button: 0, buttons: 0 });
        }
        this._mouse.pointers.clear();
        this._mouse.mode = 'idle';
        this._mouse.maxPointers = 0;
        this._hideRipple();

        // Release edit gesture pointers
        this._editPointers.clear();
        this._editDrag = null;
        this._editPinch = null;
    }

    // --- Layout Measurement & Caching ----------------------------------------

    _bindGlobalEvents() {
        this._onWindowBlur = () => this._releaseAll();
        this._onVisibilityChange = () => {
            if (document.hidden) this._releaseAll();
        };
        this._onResize = () => this._measure();

        window.addEventListener('blur', this._onWindowBlur);
        window.addEventListener('pagehide', this._onWindowBlur);
        window.addEventListener('resize', this._onResize);
        window.addEventListener('orientationchange', this._onResize);
        document.addEventListener('visibilitychange', this._onVisibilityChange);

        if (typeof ResizeObserver === 'function') {
            this._resizer = new ResizeObserver(() => this._measure());
            this._resizer.observe(this._container);
            this._resizer.observe(this._safe);
        }
    }

    _measure() {
        const rect = this._safe.getBoundingClientRect();
        const width = rect.width || this._container.clientWidth || window.innerWidth;
        const height = rect.height || this._container.clientHeight || window.innerHeight;
        this._safeRect = { left: rect.left, top: rect.top, width, height };

        const orientation = width >= height ? 'landscape' : 'portrait';
        this._orientation = orientation;
        this._root.classList.toggle('touch-landscape', orientation === 'landscape');
        this._root.classList.toggle('touch-portrait', orientation === 'portrait');

        for (const id of Object.keys(this._controls)) {
            this._applyControlGeometry(id);
        }
        if (this._editing) this._updateEditBar();
    }

    _refUnit() {
        const shortSide = Math.min(this._safeRect.width, this._safeRect.height);
        return Math.min(520, Math.min(shortSide, 390) + Math.max(0, shortSide - 390) * 0.25);
    }

    _applyControlGeometry(id) {
        const ctrl = this._controls[id];
        if (!ctrl) return;
        const entry = this._layout[this._orientation][id] || DEFAULT_LAYOUT[this._orientation][id];
        const totalScale = this._options.scale * (entry.scale ?? 1);
        const ref = this._refUnit();
        const { left, top, width, height } = this._safeRect;

        let w = 44;
        let h = 44;

        if (ctrl.kind === 'trigger' || ctrl.kind === 'bumper') {
            w = Math.max(44, Math.round(ref * 0.175 * totalScale));
            h = Math.max(44, Math.round(ref * 0.115 * totalScale));
        } else if (ctrl.kind === 'pill' || ctrl.kind === 'guide') {
            w = Math.max(44, Math.round(ref * 0.125 * totalScale));
            h = Math.max(44, Math.round(ref * 0.115 * totalScale));
        } else if (ctrl.kind === 'dpad') {
            const diam = Math.max(108, Math.round(ref * 0.31 * totalScale));
            w = diam;
            h = diam;
        } else if (ctrl.kind === 'abxy') {
            const btnD = Math.max(44, Math.round(ref * 0.125 * totalScale));
            const offset = Math.round(btnD * 0.88);
            const cluster = btnD + offset * 2;
            w = cluster;
            h = cluster;
            const center = cluster / 2;
            const subButtons = [];
            const cx = left + entry.x * width;
            const cy = top + entry.y * height;
            for (const def of FACE_DEFS) {
                const bx = center + def.dx * offset - btnD / 2;
                const by = center + def.dy * offset - btnD / 2;
                const btnEl = ctrl.buttons[def.index];
                btnEl.style.width = `${btnD}px`;
                btnEl.style.height = `${btnD}px`;
                const posTransform = `translate3d(${bx}px, ${by}px, 0)`;
                btnEl.style.setProperty('--touch-face-pos', posTransform);
                btnEl.style.transform = posTransform;
                subButtons.push({
                    index: def.index,
                    cx: cx + def.dx * offset,
                    cy: cy + def.dy * offset,
                    r: btnD / 2,
                });
            }
            this._cache[id] = { cx, cy, w, h, buttons: subButtons };
        } else if (ctrl.kind === 'stick') {
            const ringD = Math.max(92, Math.round(ref * 0.265 * totalScale));
            const zoneD = Math.round(ringD * 1.38);
            const knobD = Math.max(44, Math.round(ringD * 0.45));
            w = zoneD;
            h = zoneD;
            const rest = Math.round((zoneD - ringD) / 2);
            ctrl.anchor.style.width = `${ringD}px`;
            ctrl.anchor.style.height = `${ringD}px`;
            ctrl.knob.style.width = `${knobD}px`;
            ctrl.knob.style.height = `${knobD}px`;
            const state = this._sticks[id];
            if (state.pointerId === null) {
                ctrl.anchor.style.transform = `translate3d(${rest}px, ${rest}px, 0)`;
            }
            const cx = left + entry.x * width;
            const cy = top + entry.y * height;
            this._cache[id] = {
                cx,
                cy,
                w,
                h,
                restX: rest,
                restY: rest,
                maxRadius: Math.round((ringD - knobD * 0.65) / 2),
            };
        }

        const localX = Math.round(entry.x * width - w / 2);
        const localY = Math.round(entry.y * height - h / 2);
        ctrl.el.style.width = `${w}px`;
        ctrl.el.style.height = `${h}px`;
        ctrl.el.style.transform = `translate3d(${localX}px, ${localY}px, 0)`;

        if (ctrl.kind !== 'abxy' && ctrl.kind !== 'stick') {
            const cx = left + entry.x * width;
            const cy = top + entry.y * height;
            this._cache[id] = { cx, cy, w, h, radius: Math.min(w, h) / 2 };
        }
    }
}
