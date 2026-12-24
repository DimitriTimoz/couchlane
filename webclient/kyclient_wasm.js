/**
 * @enum {0 | 1 | 2}
 */
export const AudioResumeState = Object.freeze({
    Absent: 0, "0": "Absent",
    Running: 1, "1": "Running",
    Suspended: 2, "2": "Suspended",
});

export class AuthCredentials {
    static __wrap(ptr) {
        const obj = Object.create(AuthCredentials.prototype);
        obj.__wbg_ptr = ptr;
        AuthCredentialsFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        AuthCredentialsFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_authcredentials_free(ptr, 0);
    }
    /**
     * @param {string} username
     * @param {string} password
     * @returns {AuthCredentials}
     */
    static basic(username, password) {
        const ptr0 = passStringToWasm0(username, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        const ptr1 = passStringToWasm0(password, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len1 = WASM_VECTOR_LEN;
        const ret = wasm.authcredentials_basic(ptr0, len0, ptr1, len1);
        return AuthCredentials.__wrap(ret);
    }
    /**
     * @param {string} token
     * @returns {AuthCredentials}
     */
    static jwt(token) {
        const ptr0 = passStringToWasm0(token, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        const ret = wasm.authcredentials_jwt(ptr0, len0);
        return AuthCredentials.__wrap(ret);
    }
    /**
     * @param {string} token
     * @returns {AuthCredentials}
     */
    static oidc(token) {
        const ptr0 = passStringToWasm0(token, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        const ret = wasm.authcredentials_oidc(ptr0, len0);
        return AuthCredentials.__wrap(ret);
    }
}
if (Symbol.dispose) AuthCredentials.prototype[Symbol.dispose] = AuthCredentials.prototype.free;

export class CanvasResizedEvent {
    static __wrap(ptr) {
        const obj = Object.create(CanvasResizedEvent.prototype);
        obj.__wbg_ptr = ptr;
        CanvasResizedEventFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        CanvasResizedEventFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_canvasresizedevent_free(ptr, 0);
    }
    /**
     * @returns {number}
     */
    get height() {
        const ret = wasm.__wbg_get_canvasresizedevent_height(this.__wbg_ptr);
        return ret;
    }
    /**
     * @returns {number}
     */
    get width() {
        const ret = wasm.__wbg_get_canvasresizedevent_width(this.__wbg_ptr);
        return ret;
    }
    /**
     * @param {number} arg0
     */
    set height(arg0) {
        wasm.__wbg_set_canvasresizedevent_height(this.__wbg_ptr, arg0);
    }
    /**
     * @param {number} arg0
     */
    set width(arg0) {
        wasm.__wbg_set_canvasresizedevent_width(this.__wbg_ptr, arg0);
    }
}
if (Symbol.dispose) CanvasResizedEvent.prototype[Symbol.dispose] = CanvasResizedEvent.prototype.free;

export class Client {
    static __wrap(ptr) {
        const obj = Object.create(Client.prototype);
        obj.__wbg_ptr = ptr;
        ClientFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        ClientFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_client_free(ptr, 0);
    }
    /**
     * @returns {Promise<void>}
     */
    audio_resume() {
        const ret = wasm.client_audio_resume(this.__wbg_ptr);
        return ret;
    }
    /**
     * @param {boolean} mute
     * @returns {Promise<void>}
     */
    audio_set_mute(mute) {
        const ret = wasm.client_audio_set_mute(this.__wbg_ptr, mute);
        return ret;
    }
    /**
     * @param {number} volume
     * @returns {Promise<void>}
     */
    audio_set_volume(volume) {
        const ret = wasm.client_audio_set_volume(this.__wbg_ptr, volume);
        return ret;
    }
    /**
     * @returns {Promise<AudioResumeState>}
     */
    audio_try_resume() {
        const ret = wasm.client_audio_try_resume(this.__wbg_ptr);
        return ret;
    }
    connect() {
        const ret = wasm.client_connect(this.__wbg_ptr);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }
    /**
     * @returns {Connector}
     */
    connector() {
        const ret = wasm.client_connector(this.__wbg_ptr);
        if (ret[2]) {
            throw takeFromExternrefTable0(ret[1]);
        }
        return Connector.__wrap(ret[0]);
    }
    disconnect() {
        const ret = wasm.client_disconnect(this.__wbg_ptr);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }
    /**
     * @param {boolean} stop_session
     * @returns {Promise<void>}
     */
    disconnect_and_stop(stop_session) {
        const ptr = this.__destroy_into_raw();
        const ret = wasm.client_disconnect_and_stop(ptr, stop_session);
        return ret;
    }
    /**
     * @returns {Promise<void>}
     */
    flush_logs() {
        const ret = wasm.client_flush_logs(this.__wbg_ptr);
        return ret;
    }
    /**
     * @returns {ClientState}
     */
    get_state() {
        const ret = wasm.client_get_state(this.__wbg_ptr);
        return ClientState.__wrap(ret);
    }
    /**
     * Create a new Client
     *
     * # Arguments
     *
     * * `host` - The server hostname or IP address to connect to.
     * * `port` - The server port to connect to.
     * * `credentials` - Authentication credentials used to authenticate with the server.
     * * `observer` - A callback function invoked when client events occur, with two arguments
     *   (name, event)
     * * `metrics` - Whether to enable metrics collection.
     * * `metrics_mode_str` - The metrics reporting mode. Accepted values are `"live"`, `"json"`,
     *   or `"both"`.
     * * `live_metrics_callback` - A callback invoked with a live metrics snapshot on each frame,
     *   required when `metrics` is `true`. The callback receives an object with the following
     *   properties:
     *   `"pts"`, `"acquired"`, `"encoding"`, `"encoded"`, `"sent"`, `"received"`, `"decoding"`,
     *   `"decoded"`, `"skipped"`, `"prepared"`, `"displayed"`.
     *   All timestamps are in microseconds (µs). The server timestamps are already compensated
     *   to match the client clock.
     * @param {string} host
     * @param {number} port
     * @param {AuthCredentials} credentials
     * @param {Function} observer
     * @param {boolean} metrics
     * @param {string} metrics_mode_str
     * @param {Function | null | undefined} live_metrics_callback
     * @param {boolean} auto_reconnection
     * @returns {Promise<Client>}
     */
    static new(host, port, credentials, observer, metrics, metrics_mode_str, live_metrics_callback, auto_reconnection) {
        const ptr0 = passStringToWasm0(host, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        _assertClass(credentials, AuthCredentials);
        var ptr1 = credentials.__destroy_into_raw();
        const ptr2 = passStringToWasm0(metrics_mode_str, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len2 = WASM_VECTOR_LEN;
        const ret = wasm.client_new(ptr0, len0, port, ptr1, observer, metrics, ptr2, len2, isLikeNone(live_metrics_callback) ? 0 : addToExternrefTable0(live_metrics_callback), auto_reconnection);
        return ret;
    }
    send_ctrl_alt_del() {
        const ret = wasm.client_send_ctrl_alt_del(this.__wbg_ptr);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }
    /**
     * @param {number} bitrate
     * @returns {Promise<void>}
     */
    set_bitrate(bitrate) {
        const ret = wasm.client_set_bitrate(this.__wbg_ptr, bitrate);
        return ret;
    }
    /**
     * @param {string} dataplane
     * @returns {Promise<void>}
     */
    start_data_plane(dataplane) {
        const ptr0 = passStringToWasm0(dataplane, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        const ret = wasm.client_start_data_plane(this.__wbg_ptr, ptr0, len0);
        return ret;
    }
    /**
     * @param {string} canvas
     * @param {StreamingConfig} config
     * @returns {Promise<void>}
     */
    start_streaming(canvas, config) {
        const ptr0 = passStringToWasm0(canvas, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        _assertClass(config, StreamingConfig);
        var ptr1 = config.__destroy_into_raw();
        const ret = wasm.client_start_streaming(this.__wbg_ptr, ptr0, len0, ptr1);
        return ret;
    }
    /**
     * @returns {Promise<void>}
     */
    stop() {
        const ptr = this.__destroy_into_raw();
        const ret = wasm.client_stop(ptr);
        return ret;
    }
    /**
     * @returns {Promise<void>}
     */
    stop_streaming() {
        const ret = wasm.client_stop_streaming(this.__wbg_ptr);
        return ret;
    }
    /**
     * @param {AuthCredentials} credentials
     */
    update_credentials(credentials) {
        _assertClass(credentials, AuthCredentials);
        var ptr0 = credentials.__destroy_into_raw();
        const ret = wasm.client_update_credentials(this.__wbg_ptr, ptr0);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }
}
if (Symbol.dispose) Client.prototype[Symbol.dispose] = Client.prototype.free;

export class ClientState {
    static __wrap(ptr) {
        const obj = Object.create(ClientState.prototype);
        obj.__wbg_ptr = ptr;
        ClientStateFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        ClientStateFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_clientstate_free(ptr, 0);
    }
    /**
     * @returns {number | undefined}
     */
    get bitrate() {
        const ret = wasm.__wbg_get_clientstate_bitrate(this.__wbg_ptr);
        return ret === Number.MAX_SAFE_INTEGER ? undefined : ret;
    }
    /**
     * @returns {boolean | undefined}
     */
    get mute() {
        const ret = wasm.__wbg_get_clientstate_mute(this.__wbg_ptr);
        return ret === 0xFFFFFF ? undefined : ret !== 0;
    }
    /**
     * @returns {number | undefined}
     */
    get volume() {
        const ret = wasm.__wbg_get_clientstate_volume(this.__wbg_ptr);
        return ret === Number.MAX_SAFE_INTEGER ? undefined : ret;
    }
    /**
     * @param {number | null} [arg0]
     */
    set bitrate(arg0) {
        wasm.__wbg_set_clientstate_bitrate(this.__wbg_ptr, isLikeNone(arg0) ? Number.MAX_SAFE_INTEGER : (arg0) >>> 0);
    }
    /**
     * @param {boolean | null} [arg0]
     */
    set mute(arg0) {
        wasm.__wbg_set_clientstate_mute(this.__wbg_ptr, isLikeNone(arg0) ? 0xFFFFFF : arg0 ? 1 : 0);
    }
    /**
     * @param {number | null} [arg0]
     */
    set volume(arg0) {
        wasm.__wbg_set_clientstate_volume(this.__wbg_ptr, isLikeNone(arg0) ? Number.MAX_SAFE_INTEGER : Math.fround(arg0));
    }
}
if (Symbol.dispose) ClientState.prototype[Symbol.dispose] = ClientState.prototype.free;

export class ClientStopped {
    static __wrap(ptr) {
        const obj = Object.create(ClientStopped.prototype);
        obj.__wbg_ptr = ptr;
        ClientStoppedFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        ClientStoppedFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_clientstopped_free(ptr, 0);
    }
    /**
     * @returns {string}
     */
    reason() {
        let deferred1_0;
        let deferred1_1;
        try {
            const ret = wasm.clientstopped_reason(this.__wbg_ptr);
            deferred1_0 = ret[0];
            deferred1_1 = ret[1];
            return getStringFromWasm0(ret[0], ret[1]);
        } finally {
            wasm.__wbindgen_free(deferred1_0, deferred1_1, 1);
        }
    }
}
if (Symbol.dispose) ClientStopped.prototype[Symbol.dispose] = ClientStopped.prototype.free;

export class Connector {
    static __wrap(ptr) {
        const obj = Object.create(Connector.prototype);
        obj.__wbg_ptr = ptr;
        ConnectorFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        ConnectorFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_connector_free(ptr, 0);
    }
    /**
     * @param {string} name
     * @returns {Promise<Stream>}
     */
    connect(name) {
        const ptr0 = passStringToWasm0(name, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        const ret = wasm.connector_connect(this.__wbg_ptr, ptr0, len0);
        return ret;
    }
    /**
     * @param {string} name
     * @returns {Promise<void>}
     */
    register(name) {
        const ptr0 = passStringToWasm0(name, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        const ret = wasm.connector_register(this.__wbg_ptr, ptr0, len0);
        return ret;
    }
    /**
     * @returns {Promise<string[]>}
     */
    streams() {
        const ret = wasm.connector_streams(this.__wbg_ptr);
        return ret;
    }
    /**
     * @param {string} name
     * @returns {Promise<void>}
     */
    unregister(name) {
        const ptr0 = passStringToWasm0(name, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        const ret = wasm.connector_unregister(this.__wbg_ptr, ptr0, len0);
        return ret;
    }
    update_streams() {
        const ret = wasm.connector_update_streams(this.__wbg_ptr);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }
}
if (Symbol.dispose) Connector.prototype[Symbol.dispose] = Connector.prototype.free;

export class DisplayListUpdatedEvent {
    static __wrap(ptr) {
        const obj = Object.create(DisplayListUpdatedEvent.prototype);
        obj.__wbg_ptr = ptr;
        DisplayListUpdatedEventFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        DisplayListUpdatedEventFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_displaylistupdatedevent_free(ptr, 0);
    }
    /**
     * @returns {Array<any>}
     */
    get displays() {
        const ret = wasm.displaylistupdatedevent_displays(this.__wbg_ptr);
        return ret;
    }
}
if (Symbol.dispose) DisplayListUpdatedEvent.prototype[Symbol.dispose] = DisplayListUpdatedEvent.prototype.free;

/**
 * Entry for the gamepad blocklist.
 *
 * Use `new(product, vendor)` to block a specific device.
 * Use `vendor_only(vendor)` to block all devices from a vendor.
 */
export class GamepadBlocklistEntry {
    static __wrap(ptr) {
        const obj = Object.create(GamepadBlocklistEntry.prototype);
        obj.__wbg_ptr = ptr;
        GamepadBlocklistEntryFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    static __unwrap(jsValue) {
        if (!(jsValue instanceof GamepadBlocklistEntry)) {
            return 0;
        }
        return jsValue.__destroy_into_raw();
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        GamepadBlocklistEntryFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_gamepadblocklistentry_free(ptr, 0);
    }
    /**
     * Block a specific gamepad by product and vendor ID.
     * Example: `new GamepadBlocklistEntry(0x0b0e, 0x0420)`
     * @param {number} vendor
     * @param {number} product
     */
    constructor(vendor, product) {
        const ret = wasm.gamepadblocklistentry_new(vendor, product);
        this.__wbg_ptr = ret;
        GamepadBlocklistEntryFinalization.register(this, this.__wbg_ptr, this);
        return this;
    }
    /**
     * Block all gamepads from a specific vendor.
     * Example: `GamepadBlocklistEntry.vendor_only(0x0b0e)`
     * @param {number} vendor
     * @returns {GamepadBlocklistEntry}
     */
    static vendor_only(vendor) {
        const ret = wasm.gamepadblocklistentry_vendor_only(vendor);
        return GamepadBlocklistEntry.__wrap(ret);
    }
}
if (Symbol.dispose) GamepadBlocklistEntry.prototype[Symbol.dispose] = GamepadBlocklistEntry.prototype.free;

export class ReadyStream {
    static __wrap(ptr) {
        const obj = Object.create(ReadyStream.prototype);
        obj.__wbg_ptr = ptr;
        ReadyStreamFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        ReadyStreamFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_readystream_free(ptr, 0);
    }
    /**
     * @returns {ReadableStream}
     */
    get readable() {
        const ret = wasm.__wbg_get_readystream_readable(this.__wbg_ptr);
        return ret;
    }
    /**
     * @returns {WritableStream}
     */
    get writable() {
        const ret = wasm.__wbg_get_readystream_writable(this.__wbg_ptr);
        return ret;
    }
    /**
     * @param {ReadableStream} arg0
     */
    set readable(arg0) {
        wasm.__wbg_set_readystream_readable(this.__wbg_ptr, arg0);
    }
    /**
     * @param {WritableStream} arg0
     */
    set writable(arg0) {
        wasm.__wbg_set_readystream_writable(this.__wbg_ptr, arg0);
    }
}
if (Symbol.dispose) ReadyStream.prototype[Symbol.dispose] = ReadyStream.prototype.free;

export class Stream {
    static __wrap(ptr) {
        const obj = Object.create(Stream.prototype);
        obj.__wbg_ptr = ptr;
        StreamFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        StreamFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_stream_free(ptr, 0);
    }
    /**
     * @returns {Promise<ReadyStream>}
     */
    ready() {
        const ret = wasm.stream_ready(this.__wbg_ptr);
        return ret;
    }
}
if (Symbol.dispose) Stream.prototype[Symbol.dispose] = Stream.prototype.free;

export class StreamingConfig {
    static __wrap(ptr) {
        const obj = Object.create(StreamingConfig.prototype);
        obj.__wbg_ptr = ptr;
        StreamingConfigFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        StreamingConfigFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_streamingconfig_free(ptr, 0);
    }
    /**
     * @returns {number | undefined}
     */
    get audio_buffer() {
        const ret = wasm.__wbg_get_streamingconfig_audio_buffer(this.__wbg_ptr);
        return ret === Number.MAX_SAFE_INTEGER ? undefined : ret;
    }
    /**
     * @returns {boolean}
     */
    get audio() {
        const ret = wasm.__wbg_get_streamingconfig_audio(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {number}
     */
    get bitrate() {
        const ret = wasm.__wbg_get_streamingconfig_bitrate(this.__wbg_ptr);
        return ret >>> 0;
    }
    /**
     * @returns {boolean}
     */
    get clipboard() {
        const ret = wasm.__wbg_get_streamingconfig_clipboard(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {number}
     */
    get display_index() {
        const ret = wasm.__wbg_get_streamingconfig_display_index(this.__wbg_ptr);
        return ret >>> 0;
    }
    /**
     * @returns {boolean | undefined}
     */
    get gamepad_force_xbox360() {
        const ret = wasm.__wbg_get_streamingconfig_gamepad_force_xbox360(this.__wbg_ptr);
        return ret === 0xFFFFFF ? undefined : ret !== 0;
    }
    /**
     * @returns {boolean}
     */
    get inputs() {
        const ret = wasm.__wbg_get_streamingconfig_inputs(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {boolean | undefined}
     */
    get intra_refresh() {
        const ret = wasm.__wbg_get_streamingconfig_intra_refresh(this.__wbg_ptr);
        return ret === 0xFFFFFF ? undefined : ret !== 0;
    }
    /**
     * @returns {boolean}
     */
    get notify_video_frame_decoded() {
        const ret = wasm.__wbg_get_streamingconfig_notify_video_frame_decoded(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {boolean}
     */
    get software_decode() {
        const ret = wasm.__wbg_get_streamingconfig_software_decode(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {number}
     */
    get video_buffer() {
        const ret = wasm.__wbg_get_streamingconfig_video_buffer(this.__wbg_ptr);
        return ret >>> 0;
    }
    /**
     * @returns {boolean}
     */
    get yuv444() {
        const ret = wasm.__wbg_get_streamingconfig_yuv444(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @param {number | null} [arg0]
     */
    set audio_buffer(arg0) {
        wasm.__wbg_set_streamingconfig_audio_buffer(this.__wbg_ptr, isLikeNone(arg0) ? Number.MAX_SAFE_INTEGER : (arg0) >>> 0);
    }
    /**
     * @param {boolean} arg0
     */
    set audio(arg0) {
        wasm.__wbg_set_streamingconfig_audio(this.__wbg_ptr, arg0);
    }
    /**
     * @param {number} arg0
     */
    set bitrate(arg0) {
        wasm.__wbg_set_streamingconfig_bitrate(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean} arg0
     */
    set clipboard(arg0) {
        wasm.__wbg_set_streamingconfig_clipboard(this.__wbg_ptr, arg0);
    }
    /**
     * @param {number} arg0
     */
    set display_index(arg0) {
        wasm.__wbg_set_streamingconfig_display_index(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean | null} [arg0]
     */
    set gamepad_force_xbox360(arg0) {
        wasm.__wbg_set_streamingconfig_gamepad_force_xbox360(this.__wbg_ptr, isLikeNone(arg0) ? 0xFFFFFF : arg0 ? 1 : 0);
    }
    /**
     * @param {boolean} arg0
     */
    set inputs(arg0) {
        wasm.__wbg_set_streamingconfig_inputs(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean | null} [arg0]
     */
    set intra_refresh(arg0) {
        wasm.__wbg_set_streamingconfig_intra_refresh(this.__wbg_ptr, isLikeNone(arg0) ? 0xFFFFFF : arg0 ? 1 : 0);
    }
    /**
     * @param {boolean} arg0
     */
    set notify_video_frame_decoded(arg0) {
        wasm.__wbg_set_streamingconfig_notify_video_frame_decoded(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean} arg0
     */
    set software_decode(arg0) {
        wasm.__wbg_set_streamingconfig_software_decode(this.__wbg_ptr, arg0);
    }
    /**
     * @param {number} arg0
     */
    set video_buffer(arg0) {
        wasm.__wbg_set_streamingconfig_video_buffer(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean} arg0
     */
    set yuv444(arg0) {
        wasm.__wbg_set_streamingconfig_yuv444(this.__wbg_ptr, arg0);
    }
    /**
     * @returns {StreamingConfig}
     */
    clone() {
        const ret = wasm.streamingconfig_clone(this.__wbg_ptr);
        return StreamingConfig.__wrap(ret);
    }
}
if (Symbol.dispose) StreamingConfig.prototype[Symbol.dispose] = StreamingConfig.prototype.free;

export class StreamingConfigBuilder {
    static __wrap(ptr) {
        const obj = Object.create(StreamingConfigBuilder.prototype);
        obj.__wbg_ptr = ptr;
        StreamingConfigBuilderFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        StreamingConfigBuilderFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_streamingconfigbuilder_free(ptr, 0);
    }
    /**
     * @returns {number | undefined}
     */
    get audio_buffer() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_audio_buffer(this.__wbg_ptr);
        return ret === Number.MAX_SAFE_INTEGER ? undefined : ret;
    }
    /**
     * @returns {boolean}
     */
    get audio() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_audio(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {number}
     */
    get bitrate() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_bitrate(this.__wbg_ptr);
        return ret >>> 0;
    }
    /**
     * @returns {boolean}
     */
    get clipboard() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_clipboard(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {number}
     */
    get display_index() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_display_index(this.__wbg_ptr);
        return ret >>> 0;
    }
    /**
     * @returns {boolean | undefined}
     */
    get gamepad_force_xbox360() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_gamepad_force_xbox360(this.__wbg_ptr);
        return ret === 0xFFFFFF ? undefined : ret !== 0;
    }
    /**
     * @returns {boolean}
     */
    get inputs() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_inputs(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {boolean | undefined}
     */
    get intra_refresh() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_intra_refresh(this.__wbg_ptr);
        return ret === 0xFFFFFF ? undefined : ret !== 0;
    }
    /**
     * @returns {boolean}
     */
    get notify_video_frame_decoded() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_notify_video_frame_decoded(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {boolean}
     */
    get software_decode() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_software_decode(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @returns {number}
     */
    get video_buffer() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_video_buffer(this.__wbg_ptr);
        return ret >>> 0;
    }
    /**
     * @returns {boolean}
     */
    get yuv444() {
        const ret = wasm.__wbg_get_streamingconfigbuilder_yuv444(this.__wbg_ptr);
        return ret !== 0;
    }
    /**
     * @param {number | null} [arg0]
     */
    set audio_buffer(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_audio_buffer(this.__wbg_ptr, isLikeNone(arg0) ? Number.MAX_SAFE_INTEGER : (arg0) >>> 0);
    }
    /**
     * @param {boolean} arg0
     */
    set audio(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_audio(this.__wbg_ptr, arg0);
    }
    /**
     * @param {number} arg0
     */
    set bitrate(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_bitrate(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean} arg0
     */
    set clipboard(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_clipboard(this.__wbg_ptr, arg0);
    }
    /**
     * @param {number} arg0
     */
    set display_index(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_display_index(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean | null} [arg0]
     */
    set gamepad_force_xbox360(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_gamepad_force_xbox360(this.__wbg_ptr, isLikeNone(arg0) ? 0xFFFFFF : arg0 ? 1 : 0);
    }
    /**
     * @param {boolean} arg0
     */
    set inputs(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_inputs(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean | null} [arg0]
     */
    set intra_refresh(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_intra_refresh(this.__wbg_ptr, isLikeNone(arg0) ? 0xFFFFFF : arg0 ? 1 : 0);
    }
    /**
     * @param {boolean} arg0
     */
    set notify_video_frame_decoded(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_notify_video_frame_decoded(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean} arg0
     */
    set software_decode(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_software_decode(this.__wbg_ptr, arg0);
    }
    /**
     * @param {number} arg0
     */
    set video_buffer(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_video_buffer(this.__wbg_ptr, arg0);
    }
    /**
     * @param {boolean} arg0
     */
    set yuv444(arg0) {
        wasm.__wbg_set_streamingconfigbuilder_yuv444(this.__wbg_ptr, arg0);
    }
    /**
     * @returns {StreamingConfig}
     */
    build() {
        const ret = wasm.streamingconfigbuilder_build(this.__wbg_ptr);
        if (ret[2]) {
            throw takeFromExternrefTable0(ret[1]);
        }
        return StreamingConfig.__wrap(ret[0]);
    }
    /**
     * @returns {StreamingConfigBuilder}
     */
    clone() {
        const ret = wasm.streamingconfigbuilder_clone(this.__wbg_ptr);
        return StreamingConfigBuilder.__wrap(ret);
    }
    constructor() {
        const ret = wasm.streamingconfigbuilder_new();
        this.__wbg_ptr = ret;
        StreamingConfigBuilderFinalization.register(this, this.__wbg_ptr, this);
        return this;
    }
    /**
     * @param {string} value
     */
    set codec(value) {
        const ptr0 = passStringToWasm0(value, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        wasm.streamingconfigbuilder_set_codec(this.__wbg_ptr, ptr0, len0);
    }
    /**
     * Set gamepad blocklist from JavaScript array of GamepadBlocklistEntry.
     *
     * Examples:
     * - Block specific device: `new GamepadBlocklistEntry(0x0420, 0x0b0e)`
     * - Block all from vendor: `GamepadBlocklistEntry.vendor_only(0x0b0e)`
     * @param {GamepadBlocklistEntry[]} blocklist
     */
    set_gamepad_blocklist(blocklist) {
        const ptr0 = passArrayJsValueToWasm0(blocklist, wasm.__wbindgen_malloc);
        const len0 = WASM_VECTOR_LEN;
        const ret = wasm.streamingconfigbuilder_set_gamepad_blocklist(this.__wbg_ptr, ptr0, len0);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }
    /**
     * @param {string} value
     */
    set kymux_audio(value) {
        const ptr0 = passStringToWasm0(value, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        wasm.streamingconfigbuilder_set_kymux_audio(this.__wbg_ptr, ptr0, len0);
    }
    /**
     * @param {string} value
     */
    set kymux_video(value) {
        const ptr0 = passStringToWasm0(value, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        wasm.streamingconfigbuilder_set_kymux_video(this.__wbg_ptr, ptr0, len0);
    }
    /**
     * @param {string} value
     */
    set protocol(value) {
        const ptr0 = passStringToWasm0(value, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
        const len0 = WASM_VECTOR_LEN;
        wasm.streamingconfigbuilder_set_protocol(this.__wbg_ptr, ptr0, len0);
    }
}
if (Symbol.dispose) StreamingConfigBuilder.prototype[Symbol.dispose] = StreamingConfigBuilder.prototype.free;

export class VideoRendererWorkerCtx {
    static __wrap(ptr) {
        const obj = Object.create(VideoRendererWorkerCtx.prototype);
        obj.__wbg_ptr = ptr;
        VideoRendererWorkerCtxFinalization.register(obj, obj.__wbg_ptr, obj);
        return obj;
    }
    __destroy_into_raw() {
        const ptr = this.__wbg_ptr;
        this.__wbg_ptr = 0;
        VideoRendererWorkerCtxFinalization.unregister(this);
        return ptr;
    }
    free() {
        const ptr = this.__destroy_into_raw();
        wasm.__wbg_videorendererworkerctx_free(ptr, 0);
    }
    /**
     * @returns {VideoRendererWorkerCtx}
     */
    static new() {
        const ret = wasm.videorendererworkerctx_new();
        return VideoRendererWorkerCtx.__wrap(ret);
    }
    /**
     * @param {MessageEvent} event
     */
    on_message(event) {
        const ret = wasm.videorendererworkerctx_on_message(this.__wbg_ptr, event);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }
}
if (Symbol.dispose) VideoRendererWorkerCtx.prototype[Symbol.dispose] = VideoRendererWorkerCtx.prototype.free;

export function main() {
    wasm.main();
}

/**
 * @returns {Promise<Array<any>>}
 */
export function supportedVideoCodecs() {
    const ret = wasm.supportedVideoCodecs();
    return ret;
}
function __wbg_get_imports() {
    const import0 = {
        __proto__: null,
        __wbg_Error_30c8987f7c2ed4e2: function(arg0, arg1) {
            const ret = Error(getStringFromWasm0(arg0, arg1));
            return ret;
        },
        __wbg___wbindgen_boolean_get_5b446f51afd21013: function(arg0) {
            const v = arg0;
            const ret = typeof(v) === 'boolean' ? v : undefined;
            return isLikeNone(ret) ? 0xFFFFFF : ret ? 1 : 0;
        },
        __wbg___wbindgen_debug_string_4687d8d8c2017d52: function(arg0, arg1) {
            const ret = debugString(arg1);
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        },
        __wbg___wbindgen_is_function_1f9d30630b8b1d3d: function(arg0) {
            const ret = typeof(arg0) === 'function';
            return ret;
        },
        __wbg___wbindgen_is_string_90b56bc79aad6f6c: function(arg0) {
            const ret = typeof(arg0) === 'string';
            return ret;
        },
        __wbg___wbindgen_is_undefined_8865fb403f8fe9d8: function(arg0) {
            const ret = arg0 === undefined;
            return ret;
        },
        __wbg___wbindgen_number_get_2e0e7dee9f701a71: function(arg0, arg1) {
            const obj = arg1;
            const ret = typeof(obj) === 'number' ? obj : undefined;
            getDataViewMemory0().setFloat64(arg0 + 8 * 1, isLikeNone(ret) ? 0 : ret, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, !isLikeNone(ret), true);
        },
        __wbg___wbindgen_string_get_0380ccaa2f57f0d9: function(arg0, arg1) {
            const obj = arg1;
            const ret = typeof(obj) === 'string' ? obj : undefined;
            var ptr1 = isLikeNone(ret) ? 0 : passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            var len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        },
        __wbg___wbindgen_throw_41e9ee4f547fc59a: function(arg0, arg1) {
            throw new Error(getStringFromWasm0(arg0, arg1));
        },
        __wbg__wbg_cb_unref_dcc1a90847f04c41: function(arg0) {
            arg0._wbg_cb_unref();
        },
        __wbg_abort_334e7f918b7c5047: function(arg0, arg1) {
            arg0.abort(arg1);
        },
        __wbg_abort_d5fa4a667a578774: function(arg0) {
            const ret = arg0.abort();
            return ret;
        },
        __wbg_abort_f78b99d80248bacb: function(arg0) {
            arg0.abort();
        },
        __wbg_addEventListener_4d0db17c671ea324: function() { return handleError(function (arg0, arg1, arg2, arg3) {
            arg0.addEventListener(getStringFromWasm0(arg1, arg2), arg3);
        }, arguments); },
        __wbg_addEventListener_8d3235978b9c69a8: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4) {
            arg0.addEventListener(getStringFromWasm0(arg1, arg2), arg3, arg4);
        }, arguments); },
        __wbg_addModule_08bea7d5d12a51e9: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = arg0.addModule(getStringFromWasm0(arg1, arg2));
            return ret;
        }, arguments); },
        __wbg_add_0aa389af9a431566: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = Atomics.add(arg0, arg1 >>> 0, arg2);
            return ret;
        }, arguments); },
        __wbg_append_1938ed58fb5613b8: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4) {
            arg0.append(getStringFromWasm0(arg1, arg2), getStringFromWasm0(arg3, arg4));
        }, arguments); },
        __wbg_arrayBuffer_0fe6e1300abcf908: function(arg0) {
            const ret = arg0.arrayBuffer();
            return ret;
        },
        __wbg_arrayBuffer_f07be74819944ea2: function() { return handleError(function (arg0) {
            const ret = arg0.arrayBuffer();
            return ret;
        }, arguments); },
        __wbg_at_31a66e62eefd72ad: function(arg0, arg1) {
            const ret = arg0.at(arg1);
            return ret;
        },
        __wbg_audioWorklet_5c5f449b45f12b26: function() { return handleError(function (arg0) {
            const ret = arg0.audioWorklet;
            return ret;
        }, arguments); },
        __wbg_axes_1544d2030f316eff: function(arg0) {
            const ret = arg0.axes;
            return ret;
        },
        __wbg_binaryType_92b7527050e49770: function(arg0) {
            const ret = arg0.binaryType;
            return (__wbindgen_enum_BinaryType.indexOf(ret) + 1 || 3) - 1;
        },
        __wbg_button_1aa380c7ca420cd1: function(arg0) {
            const ret = arg0.button;
            return ret;
        },
        __wbg_buttons_d32d3eb4f6cb5c35: function(arg0) {
            const ret = arg0.buttons;
            return ret;
        },
        __wbg_byteLength_9f985b8373f1f3fe: function(arg0) {
            const ret = arg0.byteLength;
            return ret;
        },
        __wbg_call_1875a20c43a36133: function() { return handleError(function (arg0, arg1, arg2, arg3) {
            const ret = arg0.call(arg1, arg2, arg3);
            return ret;
        }, arguments); },
        __wbg_call_187d372bd5fdd4aa: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = arg0.call(arg1, arg2);
            return ret;
        }, arguments); },
        __wbg_call_6137034ef55c9d0f: function() { return handleError(function (arg0, arg1) {
            const ret = arg0.call(arg1);
            return ret;
        }, arguments); },
        __wbg_cancel_7c2a08c8db4c73f3: function(arg0) {
            const ret = arg0.cancel();
            return ret;
        },
        __wbg_canvasresizedevent_new: function(arg0) {
            const ret = CanvasResizedEvent.__wrap(arg0);
            return ret;
        },
        __wbg_clearTimeout_0292a031139e03eb: function() { return handleError(function (arg0, arg1) {
            arg0.clearTimeout(arg1);
        }, arguments); },
        __wbg_clearTimeout_333bba87532ab9d3: function(arg0) {
            const ret = clearTimeout(arg0);
            return ret;
        },
        __wbg_clearTimeout_c7bc4c3c7a7774af: function(arg0, arg1) {
            arg0.clearTimeout(arg1);
        },
        __wbg_clientX_667e5633f888238d: function(arg0) {
            const ret = arg0.clientX;
            return ret;
        },
        __wbg_clientY_2cdc00632f185e67: function(arg0) {
            const ret = arg0.clientY;
            return ret;
        },
        __wbg_client_new: function(arg0) {
            const ret = Client.__wrap(arg0);
            return ret;
        },
        __wbg_clientstopped_new: function(arg0) {
            const ret = ClientStopped.__wrap(arg0);
            return ret;
        },
        __wbg_clipboard_9bf6a11ffd0b00a8: function(arg0) {
            const ret = arg0.clipboard;
            return ret;
        },
        __wbg_close_1f2973155994f1fb: function(arg0) {
            arg0.close();
        },
        __wbg_close_33af1574639aad47: function() { return handleError(function (arg0) {
            arg0.close();
        }, arguments); },
        __wbg_close_4d4e83804e073061: function(arg0) {
            const ret = arg0.close();
            return ret;
        },
        __wbg_close_748f26698dabe269: function() { return handleError(function (arg0) {
            arg0.close();
        }, arguments); },
        __wbg_close_b1cda8227c0c144d: function() { return handleError(function (arg0) {
            arg0.close();
        }, arguments); },
        __wbg_close_b6877887ef4a8392: function(arg0, arg1) {
            arg0.close(arg1);
        },
        __wbg_close_d3ed56b5763be5ae: function() { return handleError(function (arg0) {
            arg0.close();
        }, arguments); },
        __wbg_close_d6be50a702eae8fc: function() { return handleError(function (arg0) {
            const ret = arg0.close();
            return ret;
        }, arguments); },
        __wbg_close_fd7fd8eaf125c9c1: function(arg0) {
            const ret = arg0.close();
            return ret;
        },
        __wbg_closed_924739df8e0d927d: function(arg0) {
            const ret = arg0.closed;
            return ret;
        },
        __wbg_closed_e307977fd47e69c4: function(arg0) {
            const ret = arg0.closed;
            return ret;
        },
        __wbg_closed_f34800eb0b390138: function(arg0) {
            const ret = arg0.closed;
            return ret;
        },
        __wbg_code_422d539f5d7bacbb: function(arg0, arg1) {
            const ret = arg1.code;
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        },
        __wbg_code_4cb6dbcfceec1eac: function(arg0) {
            const ret = arg0.code;
            return ret;
        },
        __wbg_codedHeight_5dffd4441b60cb00: function(arg0) {
            const ret = arg0.codedHeight;
            return ret;
        },
        __wbg_codedWidth_0d85ca13b2f43946: function(arg0) {
            const ret = arg0.codedWidth;
            return ret;
        },
        __wbg_compareExchange_6258848c34956d0d: function() { return handleError(function (arg0, arg1, arg2, arg3) {
            const ret = Atomics.compareExchange(arg0, arg1 >>> 0, arg2, arg3);
            return ret;
        }, arguments); },
        __wbg_configure_05da88c43c13964f: function() { return handleError(function (arg0, arg1) {
            arg0.configure(arg1);
        }, arguments); },
        __wbg_configure_1bc881198a692409: function() { return handleError(function (arg0, arg1) {
            arg0.configure(arg1);
        }, arguments); },
        __wbg_connect_30bfff6aec59fc83: function() { return handleError(function (arg0, arg1) {
            const ret = arg0.connect(arg1);
            return ret;
        }, arguments); },
        __wbg_copyTo_76b89a20416bd59b: function() { return handleError(function (arg0, arg1, arg2, arg3) {
            arg0.copyTo(getArrayU8FromWasm0(arg1, arg2), arg3);
        }, arguments); },
        __wbg_createBidirectionalStream_6ce45e7d3d15bafb: function(arg0) {
            const ret = arg0.createBidirectionalStream();
            return ret;
        },
        __wbg_createGain_b6551e1ad1609779: function() { return handleError(function (arg0) {
            const ret = arg0.createGain();
            return ret;
        }, arguments); },
        __wbg_createObjectURL_2f3b38279fe61801: function() { return handleError(function (arg0, arg1) {
            const ret = URL.createObjectURL(arg1);
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        }, arguments); },
        __wbg_createUnidirectionalStream_43c858478caaaf20: function(arg0) {
            const ret = arg0.createUnidirectionalStream();
            return ret;
        },
        __wbg_createWritable_7ed35ba182338bbb: function(arg0, arg1) {
            const ret = arg0.createWritable(arg1);
            return ret;
        },
        __wbg_createWritable_b127e5f5ceb19a0e: function(arg0) {
            const ret = arg0.createWritable();
            return ret;
        },
        __wbg_data_522f7abc70721269: function(arg0) {
            const ret = arg0.data;
            return ret;
        },
        __wbg_datagrams_1692c08d0915157f: function(arg0) {
            const ret = arg0.datagrams;
            return ret;
        },
        __wbg_debug_52bda05ddf50b736: function(arg0) {
            console.debug(arg0);
        },
        __wbg_decode_2cfd2336041d9436: function() { return handleError(function (arg0, arg1) {
            arg0.decode(arg1);
        }, arguments); },
        __wbg_decode_b38079ebec6f52e2: function() { return handleError(function (arg0, arg1) {
            arg0.decode(arg1);
        }, arguments); },
        __wbg_deleteProperty_698947935b859cd2: function() { return handleError(function (arg0, arg1) {
            const ret = Reflect.deleteProperty(arg0, arg1);
            return ret;
        }, arguments); },
        __wbg_deltaMode_6280d8266d5520f5: function(arg0) {
            const ret = arg0.deltaMode;
            return ret;
        },
        __wbg_deltaX_d330516e89f03877: function(arg0) {
            const ret = arg0.deltaX;
            return ret;
        },
        __wbg_deltaY_7abc8fc9878d0002: function(arg0) {
            const ret = arg0.deltaY;
            return ret;
        },
        __wbg_destination_05471d87031cba86: function(arg0) {
            const ret = arg0.destination;
            return ret;
        },
        __wbg_disconnect_513def74b1e0d5cc: function() { return handleError(function (arg0) {
            arg0.disconnect();
        }, arguments); },
        __wbg_displayHeight_903e670be87f29ab: function(arg0) {
            const ret = arg0.displayHeight;
            return ret;
        },
        __wbg_displayWidth_5da2bf55e335368a: function(arg0) {
            const ret = arg0.displayWidth;
            return ret;
        },
        __wbg_displaylistupdatedevent_new: function(arg0) {
            const ret = DisplayListUpdatedEvent.__wrap(arg0);
            return ret;
        },
        __wbg_document_9854e03c05fc8834: function(arg0) {
            const ret = arg0.document;
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_done_b41a1d26cdb37fb6: function(arg0) {
            const ret = arg0.done;
            return ret;
        },
        __wbg_drawImage_12e67009108e0a66: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4, arg5) {
            arg0.drawImage(arg1, arg2, arg3, arg4, arg5);
        }, arguments); },
        __wbg_enqueue_4a01c128f9a0de16: function() { return handleError(function (arg0, arg1) {
            arg0.enqueue(arg1);
        }, arguments); },
        __wbg_entries_b55ec7e0dc443355: function(arg0) {
            const ret = arg0.entries();
            return ret;
        },
        __wbg_error_757e9472f8410341: function(arg0, arg1) {
            let deferred0_0;
            let deferred0_1;
            try {
                deferred0_0 = arg0;
                deferred0_1 = arg1;
                console.error(getStringFromWasm0(arg0, arg1));
            } finally {
                wasm.__wbindgen_free(deferred0_0, deferred0_1, 1);
            }
        },
        __wbg_error_c9cf3fc2064683a9: function(arg0) {
            console.error(arg0);
        },
        __wbg_exchange_b61b1c58eb26b7d1: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = Atomics.exchange(arg0, arg1 >>> 0, arg2);
            return ret;
        }, arguments); },
        __wbg_exitPointerLock_062864cef95dbb47: function(arg0) {
            arg0.exitPointerLock();
        },
        __wbg_fetch_074561c3e313c86f: function(arg0) {
            const ret = fetch(arg0);
            return ret;
        },
        __wbg_fetch_efc64baf325b084d: function(arg0, arg1) {
            const ret = arg0.fetch(arg1);
            return ret;
        },
        __wbg_fill_775586ed37049ccf: function(arg0, arg1, arg2, arg3) {
            const ret = arg0.fill(arg1, arg2 >>> 0, arg3 >>> 0);
            return ret;
        },
        __wbg_format_b2a834627fb8f675: function(arg0) {
            const ret = arg0.format;
            return isLikeNone(ret) ? 9 : ((__wbindgen_enum_AudioSampleFormat.indexOf(ret) + 1 || 9) - 1);
        },
        __wbg_gain_29777386775059c0: function(arg0) {
            const ret = arg0.gain;
            return ret;
        },
        __wbg_gamepad_aeccb8774f8b7dc4: function(arg0) {
            const ret = arg0.gamepad;
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_gamepadblocklistentry_unwrap: function(arg0) {
            const ret = GamepadBlocklistEntry.__unwrap(arg0);
            return ret;
        },
        __wbg_getBoundingClientRect_57152b1a20f3de34: function(arg0) {
            const ret = arg0.getBoundingClientRect();
            return ret;
        },
        __wbg_getContext_e567868594d2e0c6: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = arg0.getContext(getStringFromWasm0(arg1, arg2));
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        }, arguments); },
        __wbg_getDirectory_8257f053b0d3e746: function(arg0) {
            const ret = arg0.getDirectory();
            return ret;
        },
        __wbg_getElementById_cc94972b404e4eaa: function(arg0, arg1, arg2) {
            const ret = arg0.getElementById(getStringFromWasm0(arg1, arg2));
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_getFileHandle_0357a6e30a3f80ba: function(arg0, arg1, arg2, arg3) {
            const ret = arg0.getFileHandle(getStringFromWasm0(arg1, arg2), arg3);
            return ret;
        },
        __wbg_getFile_75187c3eb15ebeee: function(arg0) {
            const ret = arg0.getFile();
            return ret;
        },
        __wbg_getGamepads_912bbd8a90a857f7: function() { return handleError(function (arg0) {
            const ret = arg0.getGamepads();
            return ret;
        }, arguments); },
        __wbg_getReader_e782bd33388a2c7b: function(arg0) {
            const ret = arg0.getReader();
            return ret;
        },
        __wbg_getType_c82e9e0e8872e4a6: function(arg0, arg1, arg2) {
            const ret = arg0.getType(getStringFromWasm0(arg1, arg2));
            return ret;
        },
        __wbg_getWriter_7994a8c7d4b75c01: function() { return handleError(function (arg0) {
            const ret = arg0.getWriter();
            return ret;
        }, arguments); },
        __wbg_get_31af05bd4842a84f: function() { return handleError(function (arg0, arg1) {
            const ret = Reflect.get(arg0, arg1);
            return ret;
        }, arguments); },
        __wbg_get_6c896e0571ddae51: function(arg0, arg1) {
            const ret = arg0[arg1 >>> 0];
            return ret;
        },
        __wbg_get_unchecked_288889d017702237: function(arg0, arg1) {
            const ret = arg0[arg1 >>> 0];
            return ret;
        },
        __wbg_has_5d6706e5209576c1: function() { return handleError(function (arg0, arg1) {
            const ret = Reflect.has(arg0, arg1);
            return ret;
        }, arguments); },
        __wbg_headers_eba93595f8944c2f: function(arg0) {
            const ret = arg0.headers;
            return ret;
        },
        __wbg_height_aa756cf29b6d629c: function(arg0) {
            const ret = arg0.height;
            return ret;
        },
        __wbg_height_fb13ed9fe991b5f4: function(arg0) {
            const ret = arg0.height;
            return ret;
        },
        __wbg_id_169e939bea0f272f: function(arg0, arg1) {
            const ret = arg1.id;
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        },
        __wbg_incomingBidirectionalStreams_9904dada845da055: function(arg0) {
            const ret = arg0.incomingBidirectionalStreams;
            return ret;
        },
        __wbg_incomingUnidirectionalStreams_dfc913391336bd95: function(arg0) {
            const ret = arg0.incomingUnidirectionalStreams;
            return ret;
        },
        __wbg_index_afaa8ef27ede443c: function(arg0) {
            const ret = arg0.index;
            return ret;
        },
        __wbg_info_26925f73a2eee895: function(arg0) {
            console.info(arg0);
        },
        __wbg_instanceof_ArrayBuffer_a99f175873e5d9b8: function(arg0) {
            let result;
            try {
                result = arg0 instanceof ArrayBuffer;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_Blob_7c6191a4cd5834d3: function(arg0) {
            let result;
            try {
                result = arg0 instanceof Blob;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_ClipboardItem_67dab646a8daaff2: function(arg0) {
            let result;
            try {
                result = arg0 instanceof ClipboardItem;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_DedicatedWorkerGlobalScope_15b0748d70779242: function(arg0) {
            let result;
            try {
                result = arg0 instanceof DedicatedWorkerGlobalScope;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_FileSystemDirectoryHandle_f9d9528a8c896a2b: function(arg0) {
            let result;
            try {
                result = arg0 instanceof FileSystemDirectoryHandle;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_FileSystemFileHandle_f5198fa86c4096bc: function(arg0) {
            let result;
            try {
                result = arg0 instanceof FileSystemFileHandle;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_FileSystemWritableFileStream_368c673c7ccb7824: function(arg0) {
            let result;
            try {
                result = arg0 instanceof FileSystemWritableFileStream;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_File_b5643aaf31866db3: function(arg0) {
            let result;
            try {
                result = arg0 instanceof File;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_GamepadButton_194af99e75be79f5: function(arg0) {
            let result;
            try {
                result = arg0 instanceof GamepadButton;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_Gamepad_379e1510b278c518: function(arg0) {
            let result;
            try {
                result = arg0 instanceof Gamepad;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_HtmlCanvasElement_0a30c11fbbf41841: function(arg0) {
            let result;
            try {
                result = arg0 instanceof HTMLCanvasElement;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_HtmlElement_32fb153a5a0e2349: function(arg0) {
            let result;
            try {
                result = arg0 instanceof HTMLElement;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_Object_67a83cdc00c5d141: function(arg0) {
            let result;
            try {
                result = arg0 instanceof Object;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_OffscreenCanvasRenderingContext2d_957f1a991324c9dc: function(arg0) {
            let result;
            try {
                result = arg0 instanceof OffscreenCanvasRenderingContext2D;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_OffscreenCanvas_f555a827ab5d2552: function(arg0) {
            let result;
            try {
                result = arg0 instanceof OffscreenCanvas;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_Promise_e1dc6893aa1ece28: function(arg0) {
            let result;
            try {
                result = arg0 instanceof Promise;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_ReadableStreamDefaultReader_15e3dd12c4ea16fd: function(arg0) {
            let result;
            try {
                result = arg0 instanceof ReadableStreamDefaultReader;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_ReadableStream_e2d77912575119ab: function(arg0) {
            let result;
            try {
                result = arg0 instanceof ReadableStream;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_Response_b8758567269c30b2: function(arg0) {
            let result;
            try {
                result = arg0 instanceof Response;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_Uint8Array_828cef2aaacafc31: function(arg0) {
            let result;
            try {
                result = arg0 instanceof Uint8Array;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_VideoFrame_06eda75a4daf430a: function(arg0) {
            let result;
            try {
                result = arg0 instanceof VideoFrame;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_WebTransportBidirectionalStream_c9ad5d71cf33e1e5: function(arg0) {
            let result;
            try {
                result = arg0 instanceof WebTransportBidirectionalStream;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_instanceof_Window_82d71df4eddf88bc: function(arg0) {
            let result;
            try {
                result = arg0 instanceof Window;
            } catch (_) {
                result = false;
            }
            const ret = result;
            return ret;
        },
        __wbg_isArray_e15a2ff68ffdbef2: function(arg0) {
            const ret = Array.isArray(arg0);
            return ret;
        },
        __wbg_isConfigSupported_85a311035e295012: function(arg0) {
            const ret = VideoDecoder.isConfigSupported(arg0);
            return ret;
        },
        __wbg_left_e0a244490fe2f293: function(arg0) {
            const ret = arg0.left;
            return ret;
        },
        __wbg_length_7f3c00c40364105e: function(arg0) {
            const ret = arg0.length;
            return ret;
        },
        __wbg_length_d4bdea10311bd9cf: function(arg0) {
            const ret = arg0.length;
            return ret;
        },
        __wbg_load_07055e23cc1692bf: function() { return handleError(function (arg0, arg1) {
            const ret = Atomics.load(arg0, arg1 >>> 0);
            return ret;
        }, arguments); },
        __wbg_location_9c46e8ada95d3174: function(arg0) {
            const ret = arg0.location;
            return ret;
        },
        __wbg_log_17c30ef363c61cf4: function(arg0) {
            console.log(arg0);
        },
        __wbg_maxDatagramSize_b620fa6abbd1ece9: function(arg0) {
            const ret = arg0.maxDatagramSize;
            return ret;
        },
        __wbg_movementX_b1d3c3973679d356: function(arg0) {
            const ret = arg0.movementX;
            return ret;
        },
        __wbg_movementY_ec06af437dd2f47b: function(arg0) {
            const ret = arg0.movementY;
            return ret;
        },
        __wbg_navigator_2156486643462a87: function(arg0) {
            const ret = arg0.navigator;
            return ret;
        },
        __wbg_new_1dbf7428bba60a42: function(arg0) {
            const ret = new Uint8Array(arg0);
            return ret;
        },
        __wbg_new_227d7c05414eb861: function() {
            const ret = new Error();
            return ret;
        },
        __wbg_new_250d7f9408a7a446: function() { return handleError(function (arg0) {
            const ret = new VideoDecoder(arg0);
            return ret;
        }, arguments); },
        __wbg_new_2e41357094e99294: function() { return handleError(function () {
            const ret = new AbortController();
            return ret;
        }, arguments); },
        __wbg_new_343a093a3c2ffb4e: function(arg0, arg1) {
            const ret = new Error(getStringFromWasm0(arg0, arg1));
            return ret;
        },
        __wbg_new_4059fb0406225e04: function() { return handleError(function (arg0, arg1) {
            const ret = new WebSocket(getStringFromWasm0(arg0, arg1));
            return ret;
        }, arguments); },
        __wbg_new_5502aad30c185fc8: function(arg0, arg1) {
            try {
                var state0 = {a: arg0, b: arg1};
                var cb0 = (arg0, arg1) => {
                    const a = state0.a;
                    state0.a = 0;
                    try {
                        return wasm_bindgen__convert__closures_____invoke__h3e109237a49a83ea(a, state0.b, arg0, arg1);
                    } finally {
                        state0.a = a;
                    }
                };
                const ret = new Promise(cb0);
                return ret;
            } finally {
                state0.a = 0;
            }
        },
        __wbg_new_5b5f1f48ef3dea2b: function() { return handleError(function (arg0) {
            const ret = new EncodedAudioChunk(arg0);
            return ret;
        }, arguments); },
        __wbg_new_617a8cdb8bb1130e: function() {
            const ret = new Object();
            return ret;
        },
        __wbg_new_83ca405eae412a62: function() { return handleError(function () {
            const ret = new Headers();
            return ret;
        }, arguments); },
        __wbg_new_a91a85837a5ee54a: function() { return handleError(function (arg0) {
            const ret = new AudioDecoder(arg0);
            return ret;
        }, arguments); },
        __wbg_new_bafc43b7f02a9754: function(arg0) {
            const ret = new SharedArrayBuffer(arg0 >>> 0);
            return ret;
        },
        __wbg_new_c800107a985d1494: function() { return handleError(function (arg0) {
            const ret = new EncodedVideoChunk(arg0);
            return ret;
        }, arguments); },
        __wbg_new_ee2291f50781bf1d: function() {
            const ret = new Array();
            return ret;
        },
        __wbg_new_from_slice_9a868026ffa4208a: function(arg0, arg1) {
            const ret = new Uint8Array(getArrayU8FromWasm0(arg0, arg1));
            return ret;
        },
        __wbg_new_typed_b01cb72a8af741a3: function(arg0, arg1) {
            try {
                var state0 = {a: arg0, b: arg1};
                var cb0 = (arg0, arg1) => {
                    const a = state0.a;
                    state0.a = 0;
                    try {
                        return wasm_bindgen__convert__closures_____invoke__h3e109237a49a83ea(a, state0.b, arg0, arg1);
                    } finally {
                        state0.a = a;
                    }
                };
                const ret = new Promise(cb0);
                return ret;
            } finally {
                state0.a = 0;
            }
        },
        __wbg_new_with_byte_offset_and_length_2f5d7fc2a828b74d: function(arg0, arg1, arg2) {
            const ret = new Uint8Array(arg0, arg1 >>> 0, arg2 >>> 0);
            return ret;
        },
        __wbg_new_with_byte_offset_and_length_b93e61c4e9440336: function(arg0, arg1, arg2) {
            const ret = new Int32Array(arg0, arg1 >>> 0, arg2 >>> 0);
            return ret;
        },
        __wbg_new_with_context_options_d6eac9ebf7bbea7b: function() { return handleError(function (arg0) {
            const ret = new lAudioContext(arg0);
            return ret;
        }, arguments); },
        __wbg_new_with_length_3da0ad195f6f63ba: function(arg0) {
            const ret = new Uint8Array(arg0 >>> 0);
            return ret;
        },
        __wbg_new_with_options_59bcd82a5cba5211: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = new WebTransport(getStringFromWasm0(arg0, arg1), arg2);
            return ret;
        }, arguments); },
        __wbg_new_with_options_71aab6b4fa03f46c: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = new Worker(getStringFromWasm0(arg0, arg1), arg2);
            return ret;
        }, arguments); },
        __wbg_new_with_options_d3a95ce2aefcbd1d: function() { return handleError(function (arg0, arg1, arg2, arg3) {
            const ret = new AudioWorkletNode(arg0, getStringFromWasm0(arg1, arg2), arg3);
            return ret;
        }, arguments); },
        __wbg_new_with_record_from_str_to_blob_promise_d8b08e210be436ad: function() { return handleError(function (arg0) {
            const ret = new ClipboardItem(arg0);
            return ret;
        }, arguments); },
        __wbg_new_with_str_and_init_4618dee4e950224f: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = new Request(getStringFromWasm0(arg0, arg1), arg2);
            return ret;
        }, arguments); },
        __wbg_new_with_str_sequence_and_options_e6f31745d4b2e5e4: function() { return handleError(function (arg0, arg1) {
            const ret = new Blob(arg0, arg1);
            return ret;
        }, arguments); },
        __wbg_new_with_u8_array_sequence_and_options_fccc08fe93f4b8fd: function() { return handleError(function (arg0, arg1) {
            const ret = new Blob(arg0, arg1);
            return ret;
        }, arguments); },
        __wbg_new_with_underlying_sink_13a806c135597ce5: function() { return handleError(function (arg0) {
            const ret = new WritableStream(arg0);
            return ret;
        }, arguments); },
        __wbg_new_with_underlying_source_57150dcd89a6ae2c: function() { return handleError(function (arg0) {
            const ret = new ReadableStream(arg0);
            return ret;
        }, arguments); },
        __wbg_next_f4aac29c42af995c: function() { return handleError(function (arg0) {
            const ret = arg0.next();
            return ret;
        }, arguments); },
        __wbg_now_a4509841493957f4: function(arg0) {
            const ret = arg0.now();
            return ret;
        },
        __wbg_numberOfChannels_854b636bd2976bec: function(arg0) {
            const ret = arg0.numberOfChannels;
            return ret;
        },
        __wbg_numberOfFrames_4626bc0a6120f20e: function(arg0) {
            const ret = arg0.numberOfFrames;
            return ret;
        },
        __wbg_of_d5dbecdc59e02e34: function(arg0) {
            const ret = Array.of(arg0);
            return ret;
        },
        __wbg_origin_96d72883773c6d82: function() { return handleError(function (arg0, arg1) {
            const ret = arg1.origin;
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        }, arguments); },
        __wbg_ownKeys_7f46b96dc7311fe8: function() { return handleError(function (arg0) {
            const ret = Reflect.ownKeys(arg0);
            return ret;
        }, arguments); },
        __wbg_pathname_2722e395309e4ee1: function() { return handleError(function (arg0, arg1) {
            const ret = arg1.pathname;
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        }, arguments); },
        __wbg_performance_671bb771b2de22fd: function(arg0) {
            const ret = arg0.performance;
            return ret;
        },
        __wbg_pointerLockElement_0697431b2d350d8c: function(arg0) {
            const ret = arg0.pointerLockElement;
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_postMessage_4d10fecc13a4ee77: function() { return handleError(function (arg0, arg1, arg2) {
            arg0.postMessage(arg1, arg2);
        }, arguments); },
        __wbg_postMessage_7dd4fec24fe9919c: function() { return handleError(function (arg0, arg1) {
            arg0.postMessage(arg1);
        }, arguments); },
        __wbg_pressed_e774166b0a6c08fc: function(arg0) {
            const ret = arg0.pressed;
            return ret;
        },
        __wbg_preventDefault_af59afb0f0a02e20: function(arg0) {
            arg0.preventDefault();
        },
        __wbg_prototypesetcall_bc27214492979395: function(arg0, arg1, arg2) {
            Uint8Array.prototype.set.call(getArrayU8FromWasm0(arg0, arg1), arg2);
        },
        __wbg_push_2baf45db356cf468: function(arg0, arg1) {
            const ret = arg0.push(arg1);
            return ret;
        },
        __wbg_queueMicrotask_9833f9a49df95a49: function(arg0) {
            const ret = arg0.queueMicrotask;
            return ret;
        },
        __wbg_queueMicrotask_a72f977e97f23c5f: function(arg0) {
            queueMicrotask(arg0);
        },
        __wbg_read_2a943774344c9728: function(arg0) {
            const ret = arg0.read();
            return ret;
        },
        __wbg_read_c071a1b73903424a: function(arg0) {
            const ret = arg0.read();
            return ret;
        },
        __wbg_readable_41e8ffa2e279379f: function(arg0) {
            const ret = arg0.readable;
            return ret;
        },
        __wbg_readable_41f1d08d6f48cffd: function(arg0) {
            const ret = arg0.readable;
            return ret;
        },
        __wbg_ready_e2644b82dba7a121: function(arg0) {
            const ret = arg0.ready;
            return ret;
        },
        __wbg_readystream_new: function(arg0) {
            const ret = ReadyStream.__wrap(arg0);
            return ret;
        },
        __wbg_reason_832acaf5f4083b7b: function(arg0, arg1) {
            const ret = arg1.reason;
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        },
        __wbg_removeEventListener_6e68185345978771: function() { return handleError(function (arg0, arg1, arg2, arg3) {
            arg0.removeEventListener(getStringFromWasm0(arg1, arg2), arg3);
        }, arguments); },
        __wbg_repeat_8e70ccf8a9875d04: function(arg0) {
            const ret = arg0.repeat;
            return ret;
        },
        __wbg_requestAnimationFrame_7b526ab7aa550c74: function() { return handleError(function (arg0, arg1) {
            const ret = arg0.requestAnimationFrame(arg1);
            return ret;
        }, arguments); },
        __wbg_resolve_0076e10020304ede: function(arg0) {
            const ret = Promise.resolve(arg0);
            return ret;
        },
        __wbg_restore_4a0961247d5ab895: function(arg0) {
            arg0.restore();
        },
        __wbg_resume_262977d0e323b264: function() { return handleError(function (arg0) {
            const ret = arg0.resume();
            return ret;
        }, arguments); },
        __wbg_rotate_f36ffd734da9c97a: function() { return handleError(function (arg0, arg1) {
            arg0.rotate(arg1);
        }, arguments); },
        __wbg_save_b7f4cd61db85a506: function(arg0) {
            arg0.save();
        },
        __wbg_seek_951866a89ebc1947: function() { return handleError(function (arg0, arg1) {
            const ret = arg0.seek(arg1);
            return ret;
        }, arguments); },
        __wbg_send_b5bdd806efe4baf6: function() { return handleError(function (arg0, arg1, arg2) {
            arg0.send(getStringFromWasm0(arg1, arg2));
        }, arguments); },
        __wbg_send_c1dad0ec2e52defb: function() { return handleError(function (arg0, arg1, arg2) {
            arg0.send(getArrayU8FromWasm0(arg1, arg2));
        }, arguments); },
        __wbg_setProperty_097bc3d55ce44513: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4) {
            arg0.setProperty(getStringFromWasm0(arg1, arg2), getStringFromWasm0(arg3, arg4));
        }, arguments); },
        __wbg_setTimeout_3a808dd861dd3c12: function(arg0, arg1) {
            const ret = setTimeout(arg0, arg1);
            return ret;
        },
        __wbg_setTimeout_8ea04e662228c605: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = arg0.setTimeout(arg1, arg2);
            return ret;
        }, arguments); },
        __wbg_setTimeout_db7bbc18a17e152a: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = arg0.setTimeout(arg1, arg2);
            return ret;
        }, arguments); },
        __wbg_set_145a351398b48c65: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = Reflect.set(arg0, arg1, arg2);
            return ret;
        }, arguments); },
        __wbg_set_575d3ddb70fe831d: function(arg0, arg1, arg2) {
            arg0.set(getArrayU8FromWasm0(arg1, arg2));
        },
        __wbg_set_algorithm_92d98348d929c756: function(arg0, arg1, arg2) {
            arg0.algorithm = getStringFromWasm0(arg1, arg2);
        },
        __wbg_set_binaryType_21835bf0df8f70aa: function(arg0, arg1) {
            arg0.binaryType = __wbindgen_enum_BinaryType[arg1];
        },
        __wbg_set_body_1fb0f1008bfc7df6: function(arg0, arg1) {
            arg0.body = arg1;
        },
        __wbg_set_cache_7507c4cc5938ccc7: function(arg0, arg1) {
            arg0.cache = __wbindgen_enum_RequestCache[arg1];
        },
        __wbg_set_close_code_2aa6ac609501f462: function(arg0, arg1) {
            arg0.closeCode = arg1 >>> 0;
        },
        __wbg_set_codec_2646ea5ce2875f6c: function(arg0, arg1, arg2) {
            arg0.codec = getStringFromWasm0(arg1, arg2);
        },
        __wbg_set_codec_ed40ae22dc4e3c23: function(arg0, arg1, arg2) {
            arg0.codec = getStringFromWasm0(arg1, arg2);
        },
        __wbg_set_congestion_control_37e2d6bd60627748: function(arg0, arg1) {
            arg0.congestionControl = __wbindgen_enum_WebTransportCongestionControl[arg1];
        },
        __wbg_set_create_4f5fb19abc6eb52a: function(arg0, arg1) {
            arg0.create = arg1 !== 0;
        },
        __wbg_set_credentials_e0dcce31ca532b7d: function(arg0, arg1) {
            arg0.credentials = __wbindgen_enum_RequestCredentials[arg1];
        },
        __wbg_set_data_4bfb41eeac658ab3: function(arg0, arg1) {
            arg0.data = arg1;
        },
        __wbg_set_data_cfaec8acc3174ae1: function(arg0, arg1) {
            arg0.data = arg1;
        },
        __wbg_set_error_20e6ff2bf6d7849d: function(arg0, arg1) {
            arg0.error = arg1;
        },
        __wbg_set_error_e97906e3d5d8a297: function(arg0, arg1) {
            arg0.error = arg1;
        },
        __wbg_set_format_b79a763b44206eea: function(arg0, arg1) {
            arg0.format = __wbindgen_enum_AudioSampleFormat[arg1];
        },
        __wbg_set_frame_count_0fb4764539f99c60: function(arg0, arg1) {
            arg0.frameCount = arg1 >>> 0;
        },
        __wbg_set_hardware_acceleration_c016d11df54fb9b6: function(arg0, arg1) {
            arg0.hardwareAcceleration = __wbindgen_enum_HardwareAcceleration[arg1];
        },
        __wbg_set_headers_40ad33dcf016613f: function(arg0, arg1) {
            arg0.headers = arg1;
        },
        __wbg_set_height_fde391767df1ce27: function(arg0, arg1) {
            arg0.height = arg1 >>> 0;
        },
        __wbg_set_keep_existing_data_354b50731143b818: function(arg0, arg1) {
            arg0.keepExistingData = arg1 !== 0;
        },
        __wbg_set_latency_hint_09538f31e4c2e3b4: function(arg0, arg1) {
            arg0.latencyHint = arg1;
        },
        __wbg_set_method_dcb32343247ec427: function(arg0, arg1, arg2) {
            arg0.method = getStringFromWasm0(arg1, arg2);
        },
        __wbg_set_mode_74e772635acb96ec: function(arg0, arg1) {
            arg0.mode = __wbindgen_enum_RequestMode[arg1];
        },
        __wbg_set_number_of_channels_e2802324a160bf9f: function(arg0, arg1) {
            arg0.numberOfChannels = arg1 >>> 0;
        },
        __wbg_set_onclose_a84370531f3d2948: function(arg0, arg1) {
            arg0.onclose = arg1;
        },
        __wbg_set_onerror_94ee307653399172: function(arg0, arg1) {
            arg0.onerror = arg1;
        },
        __wbg_set_onmessage_2f9c1243dc2af4ec: function(arg0, arg1) {
            arg0.onmessage = arg1;
        },
        __wbg_set_onmessage_cb6f77d2d8e0402a: function(arg0, arg1) {
            arg0.onmessage = arg1;
        },
        __wbg_set_onopen_c914147e8a2db4b0: function(arg0, arg1) {
            arg0.onopen = arg1;
        },
        __wbg_set_onstatechange_e09c9295ff87c268: function(arg0, arg1) {
            arg0.onstatechange = arg1;
        },
        __wbg_set_optimize_for_latency_fd3b7b1c37948f61: function(arg0, arg1) {
            arg0.optimizeForLatency = arg1 !== 0;
        },
        __wbg_set_output_1c36a2ff0dfde551: function(arg0, arg1) {
            arg0.output = arg1;
        },
        __wbg_set_output_8523355a83a4cb36: function(arg0, arg1) {
            arg0.output = arg1;
        },
        __wbg_set_output_channel_count_8a1e04d5e3bb2ef5: function(arg0, arg1) {
            arg0.outputChannelCount = arg1;
        },
        __wbg_set_passive_31e9f895d2ac0046: function(arg0, arg1) {
            arg0.passive = arg1 !== 0;
        },
        __wbg_set_plane_index_bcd9738bc31c0f01: function(arg0, arg1) {
            arg0.planeIndex = arg1 >>> 0;
        },
        __wbg_set_processor_options_752315e9453293e6: function(arg0, arg1) {
            arg0.processorOptions = arg1;
        },
        __wbg_set_reason_3a63c01277ca2502: function(arg0, arg1, arg2) {
            arg0.reason = getStringFromWasm0(arg1, arg2);
        },
        __wbg_set_require_unreliable_e5fd60b75b984539: function(arg0, arg1) {
            arg0.requireUnreliable = arg1 !== 0;
        },
        __wbg_set_sample_rate_b1db9f69dace8e15: function(arg0, arg1) {
            arg0.sampleRate = arg1;
        },
        __wbg_set_sample_rate_f186f87e08fbc129: function(arg0, arg1) {
            arg0.sampleRate = arg1 >>> 0;
        },
        __wbg_set_server_certificate_hashes_52aaf6f9b4ebba9a: function(arg0, arg1, arg2) {
            arg0.serverCertificateHashes = getArrayJsValueViewFromWasm0(arg1, arg2);
        },
        __wbg_set_signal_2dbd377604627f26: function(arg0, arg1) {
            arg0.signal = arg1;
        },
        __wbg_set_timestamp_6e8a3d77568933dd: function(arg0, arg1) {
            arg0.timestamp = arg1;
        },
        __wbg_set_timestamp_f048a80767e9ce8e: function(arg0, arg1) {
            arg0.timestamp = arg1;
        },
        __wbg_set_timestamp_f64_364296f627f55388: function(arg0, arg1) {
            arg0.timestamp = arg1;
        },
        __wbg_set_timestamp_f64_5572cb352cf6333b: function(arg0, arg1) {
            arg0.timestamp = arg1;
        },
        __wbg_set_type_1a91aca18d1b70c7: function(arg0, arg1) {
            arg0.type = __wbindgen_enum_EncodedVideoChunkType[arg1];
        },
        __wbg_set_type_7e7fbc1cff5d403a: function(arg0, arg1) {
            arg0.type = __wbindgen_enum_WorkerType[arg1];
        },
        __wbg_set_type_dcf75b2afa60c694: function(arg0, arg1, arg2) {
            arg0.type = getStringFromWasm0(arg1, arg2);
        },
        __wbg_set_type_f76e74825600d9f6: function(arg0, arg1) {
            arg0.type = __wbindgen_enum_EncodedAudioChunkType[arg1];
        },
        __wbg_set_value_202144d5548f935a: function(arg0, arg1) {
            arg0.value = arg1;
        },
        __wbg_set_value_bf45a2dfcba57147: function(arg0, arg1) {
            arg0.value = arg1;
        },
        __wbg_set_width_0ca908d167690992: function(arg0, arg1) {
            arg0.width = arg1 >>> 0;
        },
        __wbg_signal_e5a49a2d9c65b7f6: function(arg0) {
            const ret = arg0.signal;
            return ret;
        },
        __wbg_size_8f1c0b1a1fbb3810: function(arg0) {
            const ret = arg0.size;
            return ret;
        },
        __wbg_stack_3b0d974bbf31e44f: function(arg0, arg1) {
            const ret = arg1.stack;
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        },
        __wbg_state_54551b9345fb007f: function(arg0) {
            const ret = arg0.state;
            return (__wbindgen_enum_AudioContextState.indexOf(ret) + 1 || 4) - 1;
        },
        __wbg_static_accessor_GLOBAL_266715b9d96ba635: function() {
            const ret = typeof global === 'undefined' ? null : global;
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_static_accessor_GLOBAL_THIS_10fb7dc1ae063179: function() {
            const ret = typeof globalThis === 'undefined' ? null : globalThis;
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_static_accessor_SELF_0b583911f537483a: function() {
            const ret = typeof self === 'undefined' ? null : self;
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_static_accessor_WINDOW_d7f903d1508cbdc4: function() {
            const ret = typeof window === 'undefined' ? null : window;
            return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
        },
        __wbg_status_ce0a98d3c57125f3: function(arg0) {
            const ret = arg0.status;
            return ret;
        },
        __wbg_storage_f32f42a5cc35294c: function(arg0) {
            const ret = arg0.storage;
            return ret;
        },
        __wbg_store_37cdae4ca57cbc24: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = Atomics.store(arg0, arg1 >>> 0, arg2);
            return ret;
        }, arguments); },
        __wbg_stream_new: function(arg0) {
            const ret = Stream.__wrap(arg0);
            return ret;
        },
        __wbg_style_4bce24230e493a7c: function(arg0) {
            const ret = arg0.style;
            return ret;
        },
        __wbg_subarray_002b94d5e13d1411: function(arg0, arg1, arg2) {
            const ret = arg0.subarray(arg1 >>> 0, arg2 >>> 0);
            return ret;
        },
        __wbg_subarray_7c5c40a247c2bfd6: function(arg0, arg1, arg2) {
            const ret = arg0.subarray(arg1 >>> 0, arg2 >>> 0);
            return ret;
        },
        __wbg_suspend_2fbcec238306d5b7: function() { return handleError(function (arg0) {
            const ret = arg0.suspend();
            return ret;
        }, arguments); },
        __wbg_terminate_03eb72774b924b74: function(arg0) {
            arg0.terminate();
        },
        __wbg_then_c949d5a25a4e78f8: function(arg0, arg1, arg2) {
            const ret = arg0.then(arg1, arg2);
            return ret;
        },
        __wbg_then_e71170d78fcf8954: function(arg0, arg1) {
            const ret = arg0.then(arg1);
            return ret;
        },
        __wbg_timeOrigin_45fd6d01c4ad3049: function(arg0) {
            const ret = arg0.timeOrigin;
            return ret;
        },
        __wbg_timestamp_d747155251495239: function(arg0) {
            const ret = arg0.timestamp;
            return ret;
        },
        __wbg_top_ff4627294d2cdeb8: function(arg0) {
            const ret = arg0.top;
            return ret;
        },
        __wbg_transferControlToOffscreen_04a645fc13246276: function() { return handleError(function (arg0) {
            const ret = arg0.transferControlToOffscreen();
            return ret;
        }, arguments); },
        __wbg_translate_629dcb045d93d76d: function() { return handleError(function (arg0, arg1, arg2) {
            arg0.translate(arg1, arg2);
        }, arguments); },
        __wbg_types_75165d58d6612a8f: function(arg0) {
            const ret = arg0.types;
            return ret;
        },
        __wbg_url_8e28edeab4cd6bed: function(arg0, arg1) {
            const ret = arg1.url;
            const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len1 = WASM_VECTOR_LEN;
            getDataViewMemory0().setInt32(arg0 + 4 * 1, len1, true);
            getDataViewMemory0().setInt32(arg0 + 4 * 0, ptr1, true);
        },
        __wbg_value_419e13b648114eec: function(arg0) {
            const ret = arg0.value;
            return ret;
        },
        __wbg_value_b0f8eddb3809690f: function(arg0) {
            const ret = arg0.value;
            return ret;
        },
        __wbg_value_f3c585ee8f5ba40c: function(arg0) {
            const ret = arg0.value;
            return ret;
        },
        __wbg_warn_13abc63e0d4b3527: function(arg0) {
            console.warn(arg0);
        },
        __wbg_wasClean_b246ecade802c6ff: function(arg0) {
            const ret = arg0.wasClean;
            return ret;
        },
        __wbg_width_7a1b335e4a553dc3: function(arg0) {
            const ret = arg0.width;
            return ret;
        },
        __wbg_width_d5e379bde85b6eaa: function(arg0) {
            const ret = arg0.width;
            return ret;
        },
        __wbg_writable_33f24db0ddd7de32: function(arg0) {
            const ret = arg0.writable;
            return ret;
        },
        __wbg_writable_382dc0100ad88bb0: function(arg0) {
            const ret = arg0.writable;
            return ret;
        },
        __wbg_write_7e3b24737a66970d: function() { return handleError(function (arg0, arg1, arg2) {
            const ret = arg0.write(getArrayU8FromWasm0(arg1, arg2));
            return ret;
        }, arguments); },
        __wbg_write_bf07aa79dd36a472: function(arg0, arg1) {
            const ret = arg0.write(arg1);
            return ret;
        },
        __wbg_write_f88c29d142d623bd: function(arg0, arg1) {
            const ret = arg0.write(arg1);
            return ret;
        },
        __wbindgen_generic_0000000000000001: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [Externref], shim_idx: 114, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h041480084e245961);
            return ret;
        },
        __wbindgen_generic_0000000000000002: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [Externref], shim_idx: 236, ret: Externref, inner_ret: Some(Externref) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84);
            return ret;
        },
        __wbindgen_generic_0000000000000003: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [Externref], shim_idx: 236, ret: NamedExternref("Promise<any>"), inner_ret: Some(NamedExternref("Promise<any>")) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84_109);
            return ret;
        },
        __wbindgen_generic_0000000000000004: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("AudioData")], shim_idx: 114, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h041480084e245961_110);
            return ret;
        },
        __wbindgen_generic_0000000000000005: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("CloseEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2);
            return ret;
        },
        __wbindgen_generic_0000000000000006: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("Error")], shim_idx: 114, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h041480084e245961_112);
            return ret;
        },
        __wbindgen_generic_0000000000000007: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("Event")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_113);
            return ret;
        },
        __wbindgen_generic_0000000000000008: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("FocusEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_114);
            return ret;
        },
        __wbindgen_generic_0000000000000009: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("GamepadEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_115);
            return ret;
        },
        __wbindgen_generic_000000000000000a: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("KeyboardEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_116);
            return ret;
        },
        __wbindgen_generic_000000000000000b: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("MessageEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_117);
            return ret;
        },
        __wbindgen_generic_000000000000000c: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("MouseEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_118);
            return ret;
        },
        __wbindgen_generic_000000000000000d: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("PointerEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_119);
            return ret;
        },
        __wbindgen_generic_000000000000000e: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("ReadableStreamDefaultController")], shim_idx: 236, ret: NamedExternref("Promise<any>"), inner_ret: Some(NamedExternref("Promise<any>")) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84_120);
            return ret;
        },
        __wbindgen_generic_000000000000000f: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("VideoFrame")], shim_idx: 114, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h041480084e245961_121);
            return ret;
        },
        __wbindgen_generic_0000000000000010: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("WebTransportBidirectionalStream")], shim_idx: 114, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h041480084e245961_122);
            return ret;
        },
        __wbindgen_generic_0000000000000011: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("WebTransportSendStream")], shim_idx: 114, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h041480084e245961_123);
            return ret;
        },
        __wbindgen_generic_0000000000000012: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("WheelEvent")], shim_idx: 190, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_124);
            return ret;
        },
        __wbindgen_generic_0000000000000013: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("undefined")], shim_idx: 114, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h041480084e245961_125);
            return ret;
        },
        __wbindgen_generic_0000000000000014: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [], shim_idx: 226, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h133c62b6d7039393);
            return ret;
        },
        __wbindgen_generic_0000000000000015: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [], shim_idx: 238, ret: Externref, inner_ret: Some(Externref) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__hd12b6c8677db3dfe);
            return ret;
        },
        __wbindgen_generic_0000000000000016: function(arg0, arg1) {
            // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [], shim_idx: 320, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
            const ret = makeMutClosure(arg0, arg1, wasm_bindgen__convert__closures_____invoke__h766ae91388e84d5e);
            return ret;
        },
        __wbindgen_generic_0000000000000017: function(arg0) {
            // Cast intrinsic for `F64 -> Externref`.
            const ret = arg0;
            return ret;
        },
        __wbindgen_generic_0000000000000018: function(arg0, arg1) {
            // Cast intrinsic for `Ref(String) -> Externref`.
            const ret = getStringFromWasm0(arg0, arg1);
            return ret;
        },
        __wbindgen_generic_0000000000000019: function(arg0, arg1) {
            var v0 = getArrayJsValueFromWasm0(arg0, arg1);
            wasm.__wbindgen_free(arg0, arg1 * 4, 4);
            // Cast intrinsic for `Vector(NamedExternref("string")) -> Externref`.
            const ret = v0;
            return ret;
        },
        __wbindgen_init_externref_table: function() {
            const table = wasm.__wbindgen_externrefs;
            const offset = table.grow(4);
            table.set(0, undefined);
            table.set(offset + 0, undefined);
            table.set(offset + 1, null);
            table.set(offset + 2, true);
            table.set(offset + 3, false);
        },
    };
    return {
        __proto__: null,
        "./kyclient_wasm_bg.js": import0,
    };
}

const lAudioContext = (typeof AudioContext !== 'undefined' ? AudioContext : (typeof webkitAudioContext !== 'undefined' ? webkitAudioContext : undefined));
function wasm_bindgen__convert__closures_____invoke__h133c62b6d7039393(arg0, arg1) {
    wasm.wasm_bindgen__convert__closures_____invoke__h133c62b6d7039393(arg0, arg1);
}

function wasm_bindgen__convert__closures_____invoke__hd12b6c8677db3dfe(arg0, arg1) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__hd12b6c8677db3dfe(arg0, arg1);
    return ret;
}

function wasm_bindgen__convert__closures_____invoke__h766ae91388e84d5e(arg0, arg1) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h766ae91388e84d5e(arg0, arg1);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_113(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_113(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_114(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_114(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_115(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_115(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_116(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_116(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_117(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_117(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_118(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_118(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_119(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_119(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_124(arg0, arg1, arg2) {
    wasm.wasm_bindgen__convert__closures_____invoke__h0270c6e0a02ad5a2_124(arg0, arg1, arg2);
}

function wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84(arg0, arg1, arg2);
    return ret;
}

function wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84_109(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84_109(arg0, arg1, arg2);
    return ret;
}

function wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84_120(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__hcbdab7de42f6ba84_120(arg0, arg1, arg2);
    return ret;
}

function wasm_bindgen__convert__closures_____invoke__h041480084e245961(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h041480084e245961(arg0, arg1, arg2);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h041480084e245961_110(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h041480084e245961_110(arg0, arg1, arg2);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h041480084e245961_112(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h041480084e245961_112(arg0, arg1, arg2);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h041480084e245961_121(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h041480084e245961_121(arg0, arg1, arg2);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h041480084e245961_122(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h041480084e245961_122(arg0, arg1, arg2);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h041480084e245961_123(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h041480084e245961_123(arg0, arg1, arg2);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h041480084e245961_125(arg0, arg1, arg2) {
    const ret = wasm.wasm_bindgen__convert__closures_____invoke__h041480084e245961_125(arg0, arg1, arg2);
    if (ret[1]) {
        throw takeFromExternrefTable0(ret[0]);
    }
}

function wasm_bindgen__convert__closures_____invoke__h3e109237a49a83ea(arg0, arg1, arg2, arg3) {
    wasm.wasm_bindgen__convert__closures_____invoke__h3e109237a49a83ea(arg0, arg1, arg2, arg3);
}


const __wbindgen_enum_AudioContextState = ["suspended", "running", "closed"];


const __wbindgen_enum_AudioSampleFormat = ["u8", "s16", "s32", "f32", "u8-planar", "s16-planar", "s32-planar", "f32-planar"];


const __wbindgen_enum_BinaryType = ["blob", "arraybuffer"];


const __wbindgen_enum_EncodedAudioChunkType = ["key", "delta"];


const __wbindgen_enum_EncodedVideoChunkType = ["key", "delta"];


const __wbindgen_enum_HardwareAcceleration = ["no-preference", "prefer-hardware", "prefer-software"];


const __wbindgen_enum_RequestCache = ["default", "no-store", "reload", "no-cache", "force-cache", "only-if-cached"];


const __wbindgen_enum_RequestCredentials = ["omit", "same-origin", "include"];


const __wbindgen_enum_RequestMode = ["same-origin", "no-cors", "cors", "navigate"];


const __wbindgen_enum_WebTransportCongestionControl = ["default", "throughput", "low-latency"];


const __wbindgen_enum_WorkerType = ["classic", "module"];
const AuthCredentialsFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_authcredentials_free(ptr, 1));
const CanvasResizedEventFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_canvasresizedevent_free(ptr, 1));
const ClientFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_client_free(ptr, 1));
const ClientStateFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_clientstate_free(ptr, 1));
const ClientStoppedFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_clientstopped_free(ptr, 1));
const ConnectorFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_connector_free(ptr, 1));
const DisplayListUpdatedEventFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_displaylistupdatedevent_free(ptr, 1));
const GamepadBlocklistEntryFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_gamepadblocklistentry_free(ptr, 1));
const ReadyStreamFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_readystream_free(ptr, 1));
const StreamFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_stream_free(ptr, 1));
const StreamingConfigFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_streamingconfig_free(ptr, 1));
const StreamingConfigBuilderFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_streamingconfigbuilder_free(ptr, 1));
const VideoRendererWorkerCtxFinalization = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(ptr => wasm.__wbg_videorendererworkerctx_free(ptr, 1));

function addToExternrefTable0(obj) {
    const idx = wasm.__externref_table_alloc();
    wasm.__wbindgen_externrefs.set(idx, obj);
    return idx;
}

function _assertClass(instance, klass) {
    if (!(instance instanceof klass)) {
        throw new Error(`expected instance of ${klass.name}`);
    }
}

const CLOSURE_DTORS = (typeof FinalizationRegistry === 'undefined')
    ? { register: () => {}, unregister: () => {} }
    : new FinalizationRegistry(state => wasm.__wbindgen_destroy_closure(state.a, state.b));

function debugString(val) {
    // primitive types
    const type = typeof val;
    if (type == 'number' || type == 'boolean' || val == null) {
        return  `${val}`;
    }
    if (type == 'string') {
        return `"${val}"`;
    }
    if (type == 'symbol') {
        const description = val.description;
        if (description == null) {
            return 'Symbol';
        } else {
            return `Symbol(${description})`;
        }
    }
    if (type == 'function') {
        const name = val.name;
        if (typeof name == 'string' && name.length > 0) {
            return `Function(${name})`;
        } else {
            return 'Function';
        }
    }
    // objects
    if (Array.isArray(val)) {
        const length = val.length;
        let debug = '[';
        if (length > 0) {
            debug += debugString(val[0]);
        }
        for(let i = 1; i < length; i++) {
            debug += ', ' + debugString(val[i]);
        }
        debug += ']';
        return debug;
    }
    // Test for built-in
    const builtInMatches = /\[object ([^\]]+)\]/.exec(toString.call(val));
    let className;
    if (builtInMatches && builtInMatches.length > 1) {
        className = builtInMatches[1];
    } else {
        // Failed to match the standard '[object ClassName]'
        return toString.call(val);
    }
    if (className == 'Object') {
        // we're a user defined class or Object
        // JSON.stringify avoids problems with cycles, and is generally much
        // easier than looping through ownProperties of `val`.
        try {
            return 'Object(' + JSON.stringify(val) + ')';
        } catch (_) {
            return 'Object';
        }
    }
    // errors
    if (val instanceof Error) {
        return `${val.name}: ${val.message}\n${val.stack}`;
    }
    // TODO we could test for more things here, like `Set`s and `Map`s.
    return className;
}

function getArrayJsValueFromWasm0(ptr, len) {
    ptr = ptr >>> 0;
    const mem = getDataViewMemory0();
    const result = [];
    for (let i = ptr; i < ptr + 4 * len; i += 4) {
        result.push(wasm.__wbindgen_externrefs.get(mem.getUint32(i, true)));
    }
    wasm.__externref_drop_slice(ptr, len);
    return result;
}

function getArrayJsValueViewFromWasm0(ptr, len) {
    ptr = ptr >>> 0;
    const mem = getDataViewMemory0();
    const result = [];
    for (let i = ptr; i < ptr + 4 * len; i += 4) {
        result.push(wasm.__wbindgen_externrefs.get(mem.getUint32(i, true)));
    }
    return result;
}

function getArrayU8FromWasm0(ptr, len) {
    ptr = ptr >>> 0;
    return getUint8ArrayMemory0().subarray(ptr / 1, ptr / 1 + len);
}

let cachedDataViewMemory0 = null;
function getDataViewMemory0() {
    if (cachedDataViewMemory0 === null || cachedDataViewMemory0.buffer.detached === true || (cachedDataViewMemory0.buffer.detached === undefined && cachedDataViewMemory0.buffer !== wasm.memory.buffer)) {
        cachedDataViewMemory0 = new DataView(wasm.memory.buffer);
    }
    return cachedDataViewMemory0;
}

function getStringFromWasm0(ptr, len) {
    return decodeText(ptr >>> 0, len);
}

let cachedUint8ArrayMemory0 = null;
function getUint8ArrayMemory0() {
    if (cachedUint8ArrayMemory0 === null || cachedUint8ArrayMemory0.byteLength === 0) {
        cachedUint8ArrayMemory0 = new Uint8Array(wasm.memory.buffer);
    }
    return cachedUint8ArrayMemory0;
}

function handleError(f, args) {
    try {
        return f.apply(this, args);
    } catch (e) {
        const idx = addToExternrefTable0(e);
        wasm.__wbindgen_exn_store(idx);
    }
}

function isLikeNone(x) {
    return x === undefined || x === null;
}

function makeMutClosure(arg0, arg1, f) {
    const state = { a: arg0, b: arg1, cnt: 1 };
    const real = (...args) => {

        // First up with a closure we increment the internal reference
        // count. This ensures that the Rust closure environment won't
        // be deallocated while we're invoking it.
        state.cnt++;
        const a = state.a;
        state.a = 0;
        try {
            return f(a, state.b, ...args);
        } finally {
            state.a = a;
            real._wbg_cb_unref();
        }
    };
    real._wbg_cb_unref = () => {
        if (--state.cnt === 0) {
            wasm.__wbindgen_destroy_closure(state.a, state.b);
            state.a = 0;
            CLOSURE_DTORS.unregister(state);
        }
    };
    CLOSURE_DTORS.register(real, state, state);
    return real;
}

function passArrayJsValueToWasm0(array, malloc) {
    const ptr = malloc(array.length * 4, 4) >>> 0;
    for (let i = 0; i < array.length; i++) {
        const add = addToExternrefTable0(array[i]);
        getDataViewMemory0().setUint32(ptr + 4 * i, add, true);
    }
    WASM_VECTOR_LEN = array.length;
    return ptr;
}

function passStringToWasm0(arg, malloc, realloc) {
    if (realloc === undefined) {
        const buf = cachedTextEncoder.encode(arg);
        const ptr = malloc(buf.length, 1) >>> 0;
        getUint8ArrayMemory0().subarray(ptr, ptr + buf.length).set(buf);
        WASM_VECTOR_LEN = buf.length;
        return ptr;
    }

    let len = arg.length;
    let ptr = malloc(len, 1) >>> 0;

    const mem = getUint8ArrayMemory0();

    let offset = 0;

    for (; offset < len; offset++) {
        const code = arg.charCodeAt(offset);
        if (code > 0x7F) break;
        mem[ptr + offset] = code;
    }
    if (offset !== len) {
        if (offset !== 0) {
            arg = arg.slice(offset);
        }
        ptr = realloc(ptr, len, len = offset + arg.length * 3, 1) >>> 0;
        const view = getUint8ArrayMemory0().subarray(ptr + offset, ptr + len);
        const ret = cachedTextEncoder.encodeInto(arg, view);

        offset += ret.written;
        ptr = realloc(ptr, len, offset, 1) >>> 0;
    }

    WASM_VECTOR_LEN = offset;
    return ptr;
}

function takeFromExternrefTable0(idx) {
    const value = wasm.__wbindgen_externrefs.get(idx);
    wasm.__externref_table_dealloc(idx);
    return value;
}

let cachedTextDecoder = new TextDecoder('utf-8', { ignoreBOM: true, fatal: true });
cachedTextDecoder.decode();
const MAX_SAFARI_DECODE_BYTES = 2146435072;
let numBytesDecoded = 0;
function decodeText(ptr, len) {
    numBytesDecoded += len;
    if (numBytesDecoded >= MAX_SAFARI_DECODE_BYTES) {
        cachedTextDecoder = new TextDecoder('utf-8', { ignoreBOM: true, fatal: true });
        cachedTextDecoder.decode();
        numBytesDecoded = len;
    }
    return cachedTextDecoder.decode(getUint8ArrayMemory0().subarray(ptr, ptr + len));
}

const cachedTextEncoder = new TextEncoder();

if (!('encodeInto' in cachedTextEncoder)) {
    cachedTextEncoder.encodeInto = function (arg, view) {
        const buf = cachedTextEncoder.encode(arg);
        view.set(buf);
        return {
            read: arg.length,
            written: buf.length
        };
    };
}

let WASM_VECTOR_LEN = 0;

let wasmModule, wasmInstance, wasm;
function __wbg_finalize_init(instance, module) {
    wasmInstance = instance;
    wasm = instance.exports;
    wasmModule = module;
    cachedDataViewMemory0 = null;
    cachedUint8ArrayMemory0 = null;
    wasm.__wbindgen_start();
    return wasm;
}

async function __wbg_load(module, imports) {
    if (typeof Response === 'function' && module instanceof Response) {
        if (!module.ok) {
            throw new Error(`failed to fetch Wasm: ${module.status} ${module.statusText} fetching '${module.url}'`);
        }

        if (typeof WebAssembly.instantiateStreaming === 'function') {
            try {
                return await WebAssembly.instantiateStreaming(module, imports);
            } catch (e) {
                const validResponse = expectedResponseType(module.type);

                if (validResponse && module.headers.get('Content-Type') !== 'application/wasm') {
                    console.warn("`WebAssembly.instantiateStreaming` failed because your server does not serve Wasm with `application/wasm` MIME type. Falling back to `WebAssembly.instantiate` which is slower. Original error:\n", e);

                } else { throw e; }
            }
        }

        const bytes = await module.arrayBuffer();
        return await WebAssembly.instantiate(bytes, imports);
    } else {
        const instance = await WebAssembly.instantiate(module, imports);

        if (instance instanceof WebAssembly.Instance) {
            return { instance, module };
        } else {
            return instance;
        }
    }

    function expectedResponseType(type) {
        switch (type) {
            case 'basic': case 'cors': case 'default': return true;
        }
        return false;
    }
}

function initSync(module) {
    if (wasm !== undefined) return wasm;


    if (module !== undefined) {
        if (Object.getPrototypeOf(module) === Object.prototype) {
            ({module} = module)
        } else {
            console.warn('using deprecated parameters for `initSync()`; pass a single object instead')
        }
    }

    const imports = __wbg_get_imports();
    if (!(module instanceof WebAssembly.Module)) {
        module = new WebAssembly.Module(module);
    }
    const instance = new WebAssembly.Instance(module, imports);
    return __wbg_finalize_init(instance, module);
}

async function __wbg_init(module_or_path) {
    if (wasm !== undefined) return wasm;


    if (module_or_path !== undefined) {
        if (Object.getPrototypeOf(module_or_path) === Object.prototype) {
            ({module_or_path} = module_or_path)
        } else {
            console.warn('using deprecated parameters for the initialization function; pass a single object instead')
        }
    }

    if (module_or_path === undefined) {
        module_or_path = new URL('kyclient_wasm_bg.wasm', import.meta.url);
    }
    const imports = __wbg_get_imports();

    if (typeof module_or_path === 'string' || (typeof Request === 'function' && module_or_path instanceof Request) || (typeof URL === 'function' && module_or_path instanceof URL)) {
        module_or_path = fetch(module_or_path);
    }

    const { instance, module } = await __wbg_load(await module_or_path, imports);

    return __wbg_finalize_init(instance, module);
}

export { initSync, __wbg_init as default };
