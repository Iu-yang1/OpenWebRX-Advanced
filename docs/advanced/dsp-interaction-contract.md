# DSP interaction contract (v1.0.x)

All future DSP controls should follow **preset first → inspect/tune parameters → apply → save personal preset or reset selected preset**.

- Built-in recipes are explicit, immutable starting points, not measured universal optimum settings. Off reproduces the optional enhancement bypass; selection changes only that scope.
- IF and AF operate independently; shared legacy interference fields preserve the committed other scope. IF passband/shift remain explicit current-channel operations; presets do not retune, modify RF hardware gain, or modify decoder mode.
- Details default collapsed. Selecting a recipe applies it immediately. Editing is a draft until Apply or Save my preset. Apply retains active parameters across reconnect/reload; Save my preset updates a separate per-browser, per-scope slot. Reset preset restores the selected immutable recipe or saved user snapshot; Current settings resets to the last applied values.
- Existing preferences migrate without change and display Current settings if they do not match a built-in. No automatic neural algorithm choice, auto IQ calibration, or mode-driven override. Speech presets are listening-audio only; CW peak is adjustable, and SAM tracker is effective only in SAM.
- Preserve all existing expert controls, capability/telemetry feedback, decoder inputs and plugin layout. Neural model availability is reported by the existing UI/diagnostics; no silent substitution.
- Test preset payloads, independent scopes, reconnect/refresh, validation, saved snapshot and reset. Browser-local persistence is not a server-side shared preset library.
