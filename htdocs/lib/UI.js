/* global $, ws, LS, spectrum, ReceiverControls, Observation */
//
// User Interface functions
//

function UI() {}

// We start with these values
UI.theme = null;
UI.theme0 = 'default';
UI.wfTheme = null;
UI.frame = false;
UI.opacity = 100;
UI.volume = -1;
UI.volumeMuted = -1;
UI.nrThreshold = -20;
UI.nrEnabled = false;
UI.wheelSwap = false;
UI.spectrum = false;
UI.bandplan = false;
UI.cwOffset = null;
UI.opacityBump = false;
UI.opBumped = null;

// Foldable UI sections and their initial states
UI.sections = {
    'modes'   : true,
    'controls': true,
    'gain': false,
    'interference': false,
    'if_dsp': false,
    'dsp_diagnostics': false,
    'spectrum_measurement': false,
    'observation': false,
    'control_mapping': false,
    'settings': false,
    'display' : true
};

// Load UI settings from local storage.
UI.loadSettings = function() {
    this.setTheme(LS.has('ui_theme')? LS.loadStr('ui_theme') : '');
    this.setOpacity(LS.has('ui_opacity')? LS.loadInt('ui_opacity') : 100);
    this.toggleOpacity(LS.has('ui_opacityBump')? LS.loadBool('ui_opacityBump') : false);
    this.toggleCrossFreq(LS.has('ui_crossfreq')? LS.loadBool('ui_crossfreq') : false);
    this.toggleFrame(LS.has('ui_frame')? LS.loadBool('ui_frame') : false);
    this.toggleWheelSwap(LS.has('ui_wheel')? LS.loadBool('ui_wheel') : false);
    this.toggleSpectrum(LS.has('ui_spectrum')? LS.loadBool('ui_spectrum') : false);
    this.toggleBandplan(LS.has('ui_bandplan')? LS.loadBool('ui_bandplan') : false);
    this.setWfTheme(LS.has('wf_theme')? LS.loadStr('wf_theme') : 'default');
    this.setNR(LS.has('nr_threshold')? LS.loadInt('nr_threshold') : 0);
    this.toggleNR(LS.has('nr_enabled')? LS.loadBool('nr_enabled') : false);

    if (this.agcProfiles) this.setAgcProfile(LS.has('agc_profile') ? LS.loadStr('agc_profile') : '');

    this.setWaterfallRenderer(LS.has('waterfall_renderer_v2') ? LS.loadStr('waterfall_renderer_v2') : 'webgl');

    this.loadInterference();
    this.loadEnhancements();
    this.initDspFunctions();
    if (typeof ReceiverControls !== "undefined") ReceiverControls.init();
    if (typeof Observation !== "undefined") Observation.initAnalysis();
    const trace = document.getElementById("openwebrx-spectrum-trace");
    if (trace && LS.has("spectrum_trace")) {
        const savedTrace = LS.loadStr("spectrum_trace");
        if (["live","max","min","average"].includes(savedTrace)) {
            trace.value = savedTrace;
            spectrum.setTraceMode(savedTrace);
        }
    }

    // Toggle UI sections
    for (section in this.sections) {
        var id = 'openwebrx-section-' + section;
        var el = document.getElementById(id);
        if (el) this.toggleSection(el,
            LS.has(id)? LS.loadBool(id) : this.sections[section]
        );
    }
};

// Load audio settings from local storage.
UI.loadAudioSettings = function() {
    // Must have running audio engine
    if (!audioEngine.isStarted()) return;

    // Get volume and mute
    var volume = LS.has('volume')? LS.loadInt('volume') : 100;
    var muted  = LS.has('volumeMuted')? LS.loadInt('volumeMuted') : -1;
    if (muted >= 0) {
        if (this.volumeMuted >= 0) {
            this.volumeMuted = muted;
        } else {
            this.volume = muted;
            this.toggleMute(true);
        }
    } else {
        if (this.volumeMuted < 0) {
            this.setVolume(volume);
        } else {
            this.volumeMuted = volume;
            this.toggleMute(false);
        }
    }
}

//
// Floating message bubble
//

UI.showBubble = function(message) {
    var $bubble = $('#openwebrx-message-bubble');
    if ($bubble) {
        $bubble.html(message);
        $bubble.show();
        $bubble.addClass('shown');
        if (this.bubbleTimeout) {
            clearTimeout(this.bubbleTimeout);
            this.bubbleTimeout = null;
        }
        this.bubbleTimeout = setTimeout(() => {
            $bubble.one('transitionend', () => { $bubble.hide(); });
            $bubble.removeClass('shown');
            this.bubbleTimeout = null;
        }, 3000);
    }
};

//
// Modulation Controls
//

UI.getDemodulatorPanel = function() {
    return $('#openwebrx-panel-receiver').demodulatorPanel();
};

UI.getDemodulator = function() {
    return this.getDemodulatorPanel().getDemodulator();
}

UI.getModulation = function() {
    var demod = this.getDemodulator();
    var mode1 = demod? demod.get_secondary_demod() : null;
    var mode2 = demod? demod.get_modulation() : null;
    return !!mode1? mode1 : !mode2? '' : mode2;
};

UI.getUnderlying = function() {
    var demod = this.getDemodulator();
    var mode1 = demod? demod.get_secondary_demod() : null;
    var mode2 = demod? demod.get_modulation() : null;
    return !mode1? '' : !mode2? '' : mode2;
};

UI.setModulation = function(mode, underlying) {
    this.getDemodulatorPanel().setMode(mode, underlying);
};

//
// Frequency Controls
//

UI.getCwOffset = function() {
    // If no value cached yet...
    if (this.cwOffset == null) {
        // First, try getting CW bandpass from local storage
        var bp = this.loadBandpass('cw');
        // If no saved bandpass, try getting the default one
        if (!bp) {
            var mode = Modes.findByModulation('cw');
            bp = mode? mode.bandpass : null;
        }
        // Center offset within bandpass, if present, else assume 800Hz
        this.cwOffset = bp? Math.round((bp.low_cut + bp.high_cut) / 2) : 800;
    }

    // Return cached value
    return this.cwOffset;
};

UI.getCwBandpass = function() {
    var cwOffset = this.getCwOffset();
    return { low_cut: cwOffset - 100, high_cut: cwOffset + 100 };
};

UI.getOffsetFrequency = function(x) {
    return this.getFrequency(x) - center_freq;
};

UI.getFrequency = function(x) {
    if (typeof(x) === 'undefined') {
        // When in CW mode, offset by 800Hz
        var delta = this.getModulation() === 'cw'? this.getCwOffset() : 0;
        // No argument: return currently tuned frequency
        var demod = this.getDemodulator();
        return demod? demod.get_offset_frequency() + center_freq + delta : 0;
    } else {
        // Pointer position: return frequency under pointer
        x = x / canvas_container.clientWidth;
        x = center_freq + (bandwidth * x) - (bandwidth / 2);
        return Utils.snapFrequency(x, tuning_step);
    }
};

UI.setOffsetFrequency = function(offset) {
    return this.setFrequency(center_freq + offset);
};

UI.setFrequency = function(freq, snap = true) {
    // When in CW mode, offset by 800Hz
    var delta = this.getModulation() === 'cw'? this.getCwOffset() : 0;
    // Snap frequency to the tuning step
    if (snap) freq = Utils.snapFrequency(freq, tuning_step);
    // Tune to the frequency offset
    var demod = this.getDemodulator();
    return demod? demod.set_offset_frequency(freq - delta - center_freq) : false;
};

UI.tuneBookmark = function(b) {
    // Bookmark must have frequency and modulation
    if (!b || !b.frequency || !b.modulation) return false;

    //console.log("TUNE: " + b.name + " at " + b.frequency + ": " + b.modulation);

    // Tune to the bookmark frequency, do not snap
    UI.setModulation(b.modulation, b.underlying);
    UI.setFrequency(b.frequency, false);

    // Show bookmark name in a bubble
    UI.showBubble(
        '<div style="text-align:center;">' + b.name +
        (!b.description? '' : '<div style="font-size:75%;">' + b.description + '</div>') +
        '</div>'
    );

    // Done
    return true;
};

//
// Volume Controls
//

// Set audio volume in 0..150 range.
UI.setVolume = function(x) {
    // Must have running audio engine
    if (!audioEngine.isStarted()) return;

    x = Math.min(150, Math.max(0, Math.round(parseFloat(x))));
    if (this.volume != x) {
        this.volume = x;
        LS.save('volume', x);
        $('#openwebrx-panel-volume').val(x)
        if (audioEngine) {
            // Map 0-150 to -55..+5db gain
            gain = x > 0? Math.pow(10, ((x / 2.5) - 55) / 20) : 0;
            audioEngine.setVolume(gain);
        }
    }
};

// Toggle audio muting.
UI.toggleMute = function(on) {
    // Must have running audio engine
    if (!audioEngine.isStarted()) return;

    // If no argument given, toggle mute
    var toggle = typeof(on) === 'undefined';
    var $muteButton = $('.openwebrx-mute-button');
    var $volumePanel = $('#openwebrx-panel-volume');

    if ((this.volumeMuted >= 0) && (toggle || !on)) {
        this.setVolume(this.volumeMuted);
        this.volumeMuted = -1;
        $muteButton.removeClass('muted');
        $volumePanel.prop('disabled', false);
        LS.save('volumeMuted', this.volumeMuted);
    } else if (toggle || on) {
        this.volumeMuted = this.volume;
        this.setVolume(0);
        $muteButton.addClass('muted');
        $volumePanel.prop('disabled', true);
        LS.save('volumeMuted', this.volumeMuted);
    }
};

//
// Bandpass Controls
//

// Clear saved bandpasses
UI.resetAllBandpasses = function() {
    // Get current frequency
    var freq = this.getFrequency();

    // Delete all saved bandpass data
    Modes.getModes().forEach(function(mode, i) {
        LS.delete('bp-' + mode.modulation);
    });

    // Reset current bandpass to default
    var mode = Modes.findByModulation(this.getModulation());
    var bp = mode? mode.bandpass : null;
    if (bp) this.getDemodulator().setBandpass(bp);

    // Clear cached CW offset
    this.cwOffset = null;

    // Update current frequency (may shift in CW mode)
    this.setFrequency(freq, false);
};

// Set bandpass for given modulation.
UI.saveBandpass = function(mode, low, high) {
    // Get current frequency
    var cwFreq = mode === 'cw'? this.getFrequency() : null;

    // Save new bandpass boundaries
    var bp = { low_cut: low, high_cut: high };
    LS.save('bp-' + mode, JSON.stringify(bp));

    // If changing CW bandpass...
    if (cwFreq != null) {
        // Clear cached CW offset
        this.cwOffset = null;
        // Current CW frequency has shifted
        this.setFrequency(cwFreq, false);
    }
};

// Get saved bandpass for given modulation.
UI.loadBandpass = function(mode) {
    // Load bandpass from storage as needed
    return JSON.parse(LS.loadStr('bp-' + mode)) || null;
};

//
// Noise Reduction Controls
//

// Set noise reduction threshold in decibels.
UI.setNR = function(x) {
    x = Math.round(parseFloat(x));
    if (!Number.isFinite(x)) return;
    x = Math.max(-20, Math.min(20, x));
    const changed = this.nrThreshold !== x;
    this.nrThreshold = x;
    LS.save('nr_threshold', x);
    $('#openwebrx-panel-nr').attr('title', 'Noise reduction level (' + x + ' dB)').val(x);
    $('#openwebrx-nr-value').text(x + ' dB');
    if (changed) this.updateNR();
};

// Toggle noise reduction function.
UI.toggleNR = function(on) {
    var $nrPanel = $('#openwebrx-panel-nr');

    // If no argument given, toggle NR
    this.nrEnabled = !!(typeof(on)==='undefined'? $nrPanel.prop('disabled') : on);

    LS.save('nr_enabled', this.nrEnabled);
    $nrPanel.prop('disabled', !this.nrEnabled);
    $('#openwebrx-nr-enabled').prop('checked', this.nrEnabled);
    this.updateNR();
}

// Send changed noise reduction parameters to the server.
UI.updateNR = function() {
    if (this.dspFunctionsInitialized) this.describeDspFunction("legacy_nr");
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({
        'type': 'connectionproperties',
        'params': {
            'nr_enabled': this.nrEnabled,
            'nr_threshold': this.nrThreshold
        }
    }));
}

//
// Audio Recording Controls
//

UI.toggleRecording = function(on) {
    // If no argument given, toggle audio recording
    var toggle = typeof(on) === 'undefined';

    var $recButton = $('.openwebrx-record-button');

    if ($recButton.is(':visible')) {
        if (audioEngine.recording && (toggle || !on)) {
            audioEngine.stopRecording();
            $recButton.css('animation-name', '');
        } else if (toggle || on) {
            audioEngine.startRecording();
            $recButton.css('animation-name', 'openwebrx-record-animation');
        }
    }
};

//
// Scanner Controls
//

UI.toggleScanner = function(on) {
    // If no argument given, toggle scanner
    if (typeof(on) === 'undefined') on = !scanner.isRunning();

    // Do not change scanner state if not needed
    if (scanner.isRunning() == on) return;

    // Start or stop scanner as needed
    if (on) scanner.start(); else scanner.stop();

    // Get current scanner state
    on = scanner.isRunning();

    // Update UI elements
    var $scanButton = $('.openwebrx-squelch-auto');
    $scanButton.css('animation-name', on? 'openwebrx-scan-animation' : '');
    if (on) {
        $scanButton.addClass('highlighted');
    } else {
        $scanButton.removeClass('highlighted');
    }
};

//
// Look & Feel Controls
//

UI.toggleSection = function(el, on) {
    // If no argument given, toggle section
    var toggle = typeof(on) === 'undefined';

    var next_el = el.nextElementSibling;
    if (next_el) {
        if ((next_el.classList.contains('closed')) && (toggle || on)) {
            el.innerHTML = el.innerHTML.replace('\u25B4', '\u25BE');
            next_el.classList.remove('closed');
            LS.save(el.id, true);
        } else if (toggle || !on) {
            el.innerHTML = el.innerHTML.replace('\u25BE', '\u25B4');
            next_el.classList.add('closed');
            LS.save(el.id, false);
        }
    }
};

// Measure actual waterfall height (header, bookmarks and spectrum can resize).
UI.initReceiverPanelLayout = function() {
    const panel = document.getElementById('openwebrx-panel-receiver');
    const waterfall = document.getElementById('webrx-canvas-background');
    if (!panel || !waterfall) return;
    const update = () => panel.style.setProperty('--receiver-available-height', waterfall.clientHeight + 'px');
    update();
    if (this.receiverLayoutObserver) this.receiverLayoutObserver.disconnect();
    this.receiverLayoutObserver = new ResizeObserver(update);
    this.receiverLayoutObserver.observe(waterfall);
};

UI.collapseReceiverSections = function() {
    const scroll = document.getElementById('openwebrx-receiver-scroll');
    // Includes plugin sections inserted before Settings by Plugins.js.
    scroll.querySelectorAll(':scope > .openwebrx-section-divider').forEach(el => this.toggleSection(el, false));
    scroll.scrollTop = 0;
};

// Show or hide spectrum display
UI.toggleSpectrum = function(on) {
    // If no argument given, toggle spectrum
    if (typeof(on) === 'undefined') on = !this.spectrum;

    this.spectrum = on;
    LS.save('ui_spectrum', on);
    if (spectrum) spectrum.toggle(on);
};

// Show or hide bandplan display
UI.toggleBandplan = function(on) {
    // If no argument given, toggle bandplan
    if (typeof(on) === 'undefined') on = !this.bandplan;

    if (this.bandplan != on) {
        this.bandplan = on;
        LS.save('ui_bandplan', on);
        $('#openwebrx-bandplan-checkbox').attr('checked', on);
        if (bandplan) bandplan.toggle(on);
    }
};

// Show or hide frame around receiver and other panels.
UI.toggleFrame = function(on) {
    // If no argument given, toggle frame
    if (typeof(on) === 'undefined') on = !this.frame;

    if (this.frame != on) {
        this.frame = on;
        LS.save('ui_frame', on);
        $('#openwebrx-frame-checkbox').attr('checked', on);

        var border = on ? '2px solid white' : '2px solid transparent';
        $('#openwebrx-panel-receiver').css( 'border', border);
        $('#openwebrx-dialog-bookmark').css('border', border);
        $('#openwebrx-dialog-search-bookmarks').css('border', border);
//        $('#openwebrx-digimode-canvas-container').css('border', border);
//        $('.openwebrx-message-panel').css('border', border);
//        $('.openwebrx-plugin-window').css('border', border);
    }
};

// Show or hide crosshair pointer with frequency
UI.toggleCrossFreq = function(on) {
    // Get current crosshair frequency display
    var $freq = $('.webrx-cross-freq');

    // If no argument given, toggle frame
    if (typeof(on) === 'undefined') on = $freq.length == 0;

    // If setting changed...
    if (($freq.length > 0) != on) {
        $('#openwebrx-crossfreq-checkbox').attr('checked', on);
        LS.save('ui_crossfreq', on);

        // Remove crosshair display when disabling
        if (!on) {
            $freq.remove();
        } else {
            $freq = $('<div class="webrx-cross-freq"></div>').appendTo('body');

            $("#webrx-canvas-container").on("mousedown mouseleave", () => {
                $freq.hide();
            }).on('mousemove', (e) => {
                // If mouse button pressed, it is dragging, cannot display
                if (!e.buttons) {
                    var x = get_relative_x(e) / canvas_container.clientWidth;
                    x = center_freq + (bandwidth * x) - (bandwidth / 2);
                    $freq.text(Utils.printFreq(Math.round(x)));
                    $freq.show();
                    $freq.css({
                        'left': (e.pageX + 5) + 'px',
                        'top': (e.pageY + 5) + 'px'
                    });
                }
            });
        }
    }
};

// Get current mouse wheel function
UI.getWheelSwap = function() {
    return this.wheelSwap;
};

// Set mouse wheel function (zooming when swapped)
UI.toggleWheelSwap = function(on) {
    // If no argument given, toggle wheel swap
    if (typeof(on) === 'undefined') on = !this.wheelSwap;

    if (this.wheelSwap != on) {
        this.wheelSwap = on;
        LS.save('ui_wheel', on);
        $('#openwebrx-wheel-checkbox').attr('checked', on);
    }
};

UI.applyPanelOpacity = function(x) {
    document.documentElement.style.setProperty('--panel-background-opacity', x + '%');
    $('.openwebrx-panel, .openwebrx-plugin-window').css('opacity', '');
};

// Set user interface background opacity in 10..100% range.
UI.setOpacity = function(x) {
    // Limit opacity to 10..100% range
    x = x<10? 10 : x>100? 100 : x;

    this.applyPanelOpacity(x);
    if (this.opacity != x) {
        this.opacity = x;
        LS.save('ui_opacity', x);
        $('#openwebrx-opacity-slider')
            .attr('title', 'Opacity (' + Math.round(x) + '%)')
            .val(x);
    }
};

// Set temporary user interface 100% opacity bump.
UI.toggleOpacity = function(on) {
    if (typeof(on) === 'undefined') on = !this.opacityBump;

    if (this.opacityBump != on) {
        this.opacityBump = on;
        LS.save('ui_opacityBump', on);
        var $bumpButton = $('.openwebrx-opacity-button');
        if (on) {
            $bumpButton.addClass('bumped');
            this.bumpOpacity();
        } else {
            $bumpButton.removeClass('bumped');
            this.applyPanelOpacity(this.opacity);
        }
    }
};

// Bump user interface opacity to 100%, for a while.
UI.bumpOpacity = function() {
    if (this.opacityBump && this.opBumped === null && this.opacity < 100) {
        // Bump opacity to 100%
        this.applyPanelOpacity(100);
        // Return back to transparency after a while
        this.opBumped = setTimeout(function(that) {
            that.applyPanelOpacity(that.opacity);
            that.opBumped = null;
        }, 3000, this);
    }
};

// Set initial user interface theme.
UI.setDefaultTheme = function(theme) {
    this.theme0 = theme;
    if (this.theme === "") this.setTheme("");
};

// Set user interface theme.
UI.setTheme = function(theme) {
    // Save current theme name
    this.theme = theme;
    LS.save('ui_theme', theme);

    // Set selector
    var lb = $('#openwebrx-themes-listbox');
    lb.val(theme);

    // Use the initial theme if not provided with one
    if (!theme) theme = this.theme0;

    // Remove existing theme
    var opts = lb[0].options;
    for(j=0 ; j<opts.length ; j++) {
        $('body').removeClass('theme-' + opts[j].value);
    }
    $('body').removeClass('has-theme');

    // Apply new theme
    if (theme && (theme != '') && (theme != 'default')) {
        $('body').addClass('theme-' + theme);
        $('body').addClass('has-theme');
    }
};

// Set waterfall color theme.
UI.setWfTheme = function(theme) {
    // Theme name must be valid
    if (!(theme in this.wfThemes)) return;

    // Do not set twice
    if (this.wfTheme === theme) return;

    // Save current theme name
    this.wfTheme = theme;
    LS.save('wf_theme', theme);

    // Set selector
    $('#openwebrx-wf-themes-listbox').val(theme);

    // Set new colors in the waterfall
    Waterfall.setTheme(this.wfThemes[theme]);
};

// Set default waterfall color theme.
UI.setDefaultWfTheme = function(colors) {
    // Update default waterfall theme with new colors
    this.wfThemes['default'] = colors;

    // If default theme currently used, update waterfall
    if (this.wfTheme === 'default') {
        Waterfall.setTheme(this.wfThemes[this.wfTheme]);
    }
};

// Waterfall color themes
UI.wfThemes = {
    'default' : [0x000000, 0xFFFFFF],
    'teejeez' : [0x000000, 0x0000FF, 0x00FFFF, 0x00FF00, 0xFFFF00, 0xFF0000, 0xFF00FF, 0xFFFFFF],
    'ha7ilm'  : [0x000000, 0x2E6893, 0x69A5D0, 0x214B69, 0x9DC4E0, 0xFFF775, 0xFF8A8A, 0xB20000],
    'ocean'   : [0x000000, 0x000965, 0x00E0FF, 0x2EFF00, 0xFFEC00, 0xFF0000],
    'eclipse' : [
        0x000020, 0x000030, 0x000050, 0x000091, 0x1E90FF, 0xFFFFFF, 0xFFFF00, 0xFE6D16,
        0xFF0000, 0xC60000, 0x9F0000, 0x750000, 0x4A0000
    ],
    'wave'    : [
        0x020817, 0x061A38, 0x0B3B78, 0x0869B6, 0x1596D4, 0x7DD3ED, 0xF2F3E4, 0xF5D33A,
        0xF58A24, 0xE93D2F, 0xA91428, 0xD91F2F, 0xFFE7C2
    ],
    'turbo'   : [
        0x30123B, 0x311542, 0x33184A, 0x341B51, 0x351E58, 0x36215F, 0x372466, 0x38266C,
        0x392973, 0x3A2C79, 0x3B2F80, 0x3C3286, 0x3D358B, 0x3E3891, 0x3E3A97, 0x3F3D9C,
        0x4040A2, 0x4043A7, 0x4146AC, 0x4248B1, 0x424BB6, 0x434EBA, 0x4351BF, 0x4453C3,
        0x4456C7, 0x4559CB, 0x455BCF, 0x455ED3, 0x4561D7, 0x4663DA, 0x4666DD, 0x4669E1,
        0x466BE4, 0x466EE7, 0x4671E9, 0x4673EC, 0x4676EE, 0x4678F1, 0x467BF3, 0x467DF5,
        0x4680F7, 0x4682F9, 0x4685FA, 0x4587FC, 0x458AFD, 0x448CFE, 0x448FFE, 0x4391FF,
        0x4294FF, 0x4196FF, 0x3F99FF, 0x3E9BFF, 0x3D9EFE, 0x3BA1FD, 0x3AA3FD, 0x38A6FB,
        0x36A8FA, 0x35ABF9, 0x33ADF7, 0x31B0F6, 0x2FB2F4, 0x2DB5F2, 0x2CB7F0, 0x2AB9EE,
        0x28BCEC, 0x26BEEA, 0x25C0E7, 0x23C3E5, 0x21C5E2, 0x20C7E0, 0x1FC9DD, 0x1DCCDB,
        0x1CCED8, 0x1BD0D5, 0x1AD2D3, 0x19D4D0, 0x18D6CD, 0x18D8CB, 0x18DAC8, 0x17DBC5,
        0x17DDC3, 0x17DFC0, 0x18E0BE, 0x18E2BB, 0x19E3B9, 0x1AE5B7, 0x1BE6B4, 0x1DE8B2,
        0x1EE9AF, 0x20EAAD, 0x22ECAA, 0x24EDA7, 0x27EEA4, 0x29EFA1, 0x2CF09E, 0x2FF19B,
        0x32F298, 0x35F394, 0x38F491, 0x3CF58E, 0x3FF68B, 0x43F787, 0x46F884, 0x4AF980,
        0x4EFA7D, 0x51FA79, 0x55FB76, 0x59FC73, 0x5DFC6F, 0x61FD6C, 0x65FD69, 0x69FE65,
        0x6DFE62, 0x71FE5F, 0x75FF5C, 0x79FF59, 0x7DFF56, 0x80FF53, 0x84FF50, 0x88FF4E,
        0x8BFF4B, 0x8FFF49, 0x92FF46, 0x96FF44, 0x99FF42, 0x9CFE40, 0x9FFE3E, 0xA2FD3D,
        0xA4FD3B, 0xA7FC3A, 0xAAFC39, 0xACFB38, 0xAFFA37, 0xB1F936, 0xB4F835, 0xB7F835,
        0xB9F634, 0xBCF534, 0xBFF434, 0xC1F334, 0xC4F233, 0xC6F033, 0xC9EF34, 0xCBEE34,
        0xCEEC34, 0xD0EB34, 0xD2E934, 0xD5E835, 0xD7E635, 0xD9E435, 0xDBE236, 0xDDE136,
        0xE0DF37, 0xE2DD37, 0xE4DB38, 0xE6D938, 0xE7D738, 0xE9D539, 0xEBD339, 0xEDD139,
        0xEECF3A, 0xF0CD3A, 0xF1CB3A, 0xF3C93A, 0xF4C73A, 0xF5C53A, 0xF7C33A, 0xF8C13A,
        0xF9BF39, 0xFABD39, 0xFABA38, 0xFBB838, 0xFCB637, 0xFCB436, 0xFDB135, 0xFDAF35,
        0xFEAC34, 0xFEA933, 0xFEA732, 0xFEA431, 0xFFA12F, 0xFF9E2E, 0xFF9C2D, 0xFF992C,
        0xFE962B, 0xFE932A, 0xFE9028, 0xFE8D27, 0xFD8A26, 0xFD8724, 0xFC8423, 0xFC8122,
        0xFB7E20, 0xFB7B1F, 0xFA781E, 0xF9751C, 0xF8721B, 0xF86F1A, 0xF76C19, 0xF66917,
        0xF56616, 0xF46315, 0xF36014, 0xF25D13, 0xF05B11, 0xEF5810, 0xEE550F, 0xED530E,
        0xEB500E, 0xEA4E0D, 0xE94B0C, 0xE7490B, 0xE6470A, 0xE4450A, 0xE34209, 0xE14009,
        0xDF3E08, 0xDE3C07, 0xDC3A07, 0xDA3806, 0xD83606, 0xD63405, 0xD43205, 0xD23105,
        0xD02F04, 0xCE2D04, 0xCC2B03, 0xCA2903, 0xC82803, 0xC62602, 0xC32402, 0xC12302,
        0xBF2102, 0xBC1F01, 0xBA1E01, 0xB71C01, 0xB41B01, 0xB21901, 0xAF1801, 0xAC1601,
        0xAA1501, 0xA71401, 0xA41201, 0xA11101, 0x9E1001, 0x9B0F01, 0x980D01, 0x950C01,
        0x920B01, 0x8E0A01, 0x8B0901, 0x880801, 0x850701, 0x810602, 0x7E0502, 0x7A0402
    ]
};

// Per-client AGC selection; values are advertised by the native backend.
UI.setAgcProfiles = function(profiles) {
    this.agcProfiles = profiles;
    var select = $("#openwebrx-agc-profile").empty();
    $("<option>").val("").text("Receiver default").appendTo(select);
    profiles.forEach(function(profile) { $("<option>").val(profile).text(profile).appendTo(select); });
    this.setAgcProfile(LS.has("agc_profile") ? LS.loadStr("agc_profile") : "");
};
UI.setAgcProfile = function(profile) {
    if (!this.agcProfiles || (profile !== "" && !this.agcProfiles.includes(profile))) profile = "";
    $("#openwebrx-agc-profile").val(profile);
    LS.save("agc_profile", profile);
    $("#openwebrx-agc-status").text(this.agcProfiles ? "Waiting for DSP confirmation…" : "Waiting for AGC profiles");
    if (this.agcProfiles && ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({type: "connectionproperties", params: {agc_profile: profile}}));
    }
};

UI.updateAgcState = function(state) {
    $("#openwebrx-agc-status").text(state.supported ?
        "Native profile selected: " + state.applied + " (audio AGC; not RF gain)" :
        "Saved for AM / SAM / SSB / CW / NFM; current demodulator has no adjustable AGC");
};

UI.setWaterfallRenderer = function(renderer) {
    if (renderer !== "webgl") renderer = "canvas";
    $("#openwebrx-waterfall-renderer").val(renderer);
    LS.save("waterfall_renderer_v2", renderer);
    setWaterfallRenderer(renderer);
    if (renderer === "canvas") $("#openwebrx-renderer-status").text("Canvas 2D");
};

UI.configureHardwareGain = function(config) {
    if ("runtime_gain_supported" in config) this.hardwareGainSupported = config.runtime_gain_supported;
    if ("allow_hardware_gain_changes" in config) this.hardwareGainAllowed = config.allow_hardware_gain_changes;
    if ("runtime_gain_family" in config && config.runtime_gain_family !== this.hardwareGainFamily) {
        this.hardwareGainFamily = config.runtime_gain_family;
        this.airspyGainSignature = null;
        this.gainDeviceKey = null;
        document.getElementById("openwebrx-airspy-gain-controls").replaceChildren();
    }
    const airspy = this.hardwareGainFamily === "airspy";
    document.getElementById("openwebrx-rsp-gain-controls").hidden = airspy;
    document.getElementById("openwebrx-airspy-gain-controls").hidden = !airspy;
    const enabled = !!this.hardwareGainSupported && !!this.hardwareGainAllowed;
    $("#openwebrx-hardware-gain :input").prop("disabled", !enabled);
    if ("runtime_gain_supported" in config || "allow_hardware_gain_changes" in config) {
        $("#openwebrx-gain-status").text(!this.hardwareGainSupported ?
            "Selected SDR does not advertise live gain control" :
            (!this.hardwareGainAllowed ? "Hardware gain disabled in receiver settings" :
            "Shared hardware · magic key required if configured"));
    }
    if (airspy) return;
    if ("agc_setpoint" in config && config.agc_setpoint != null) $("#openwebrx-agc-setpoint").val(config.agc_setpoint);
    if ("rfgain_sel" in config && config.rfgain_sel != null) $("#openwebrx-rf-state").val(config.rfgain_sel);
    if ("rf_gain" in config && config.rf_gain != null) {
        $("#openwebrx-hardware-agc").val(config.rf_gain === "auto" ? "auto" : "manual");
        if (config.rf_gain !== "auto") {
            const match = String(config.rf_gain).match(/(?:^|,)IFGR=([0-9.]+)/);
            const value = match ? Number(match[1]) : Number(config.rf_gain);
            if (Number.isFinite(value)) $("#openwebrx-ifgr").val(value);
        }
    }
};
UI.gainMemory = function(action) {
    const airspy = this.hardwareGainFamily === "airspy";
    const fields = airspy ? Array.from(document.querySelectorAll("#openwebrx-airspy-gain-controls input[id]"))
        : [document.getElementById("openwebrx-ifgr")];
    const key = "gain-preset-" + (this.gainDeviceKey || this.hardwareGainFamily);
    const status = document.getElementById("openwebrx-gain-status");
    if (action === "clear") {
        LS.delete(key);
        status.textContent = "Personal gain preset cleared";
    } else if (action === "save") {
        if (!fields.length || !fields.every(field=>field.value && field.reportValidity())) return;
        LS.save(key,JSON.stringify(Object.fromEntries(fields.map(field=>[field.id,field.valueAsNumber]))));
        status.textContent = "Gain preset saved in this browser";
    } else if (LS.has(key)) {
        const saved = JSON.parse(LS.loadStr(key));
        for (const field of fields) field.value = saved[field.id];
        if (!fields.every(field=>field.value && field.reportValidity())) return;
        if (airspy) document.getElementById("airspy-apply-manual").click();
        else this.applyRspGain(fields[0].valueAsNumber);
    } else status.textContent = "No personal gain preset";
};

UI.applyRspGain = function(value) {
    const field = document.getElementById("openwebrx-ifgr");
    if (value !== "auto") {
        value = Math.max(Number(field.min), Math.min(Number(field.max), value));
        field.value = value;
    }
    document.getElementById("openwebrx-hardware-agc").value = value === "auto" ? "auto" : "manual";
    this.setHardwareGain("rf_gain",value);
};

UI.setHardwareGain = function(name, value) {
    if (!this.hardwareGainSupported || !this.hardwareGainAllowed || !ws || ws.readyState !== WebSocket.OPEN) return;
    const panel = this.getDemodulatorPanel();
    ws.send(JSON.stringify({type: "sethardwaregain", params: {
        name, value: value === "auto" || value === "hardware" || (value && typeof value === "object") ? value : Number(value),
        key: $("#openwebrx-gain-key").val() || panel.getMagicKey()
    }}));
    $("#openwebrx-gain-status").text("Sending request...");
};

UI.loadInterference = function() {
    const saved = LS.has("interference") ? JSON.parse(LS.loadStr("interference")) : null;
    const value = saved || {nb:false, threshold_db:20, auto:false, frequencies:[], width:50};
    $("#openwebrx-nb").prop("checked", value.nb);
    $("#openwebrx-nb-threshold").val(value.threshold_db);
    $("#openwebrx-anf").prop("checked", value.auto);
    $("#openwebrx-notch-frequencies").val(value.frequencies.join(", "));
    $("#openwebrx-notch-width").val(value.width);
    this.setInterference();
};
UI.setInterference = function() {
    const input = $("#openwebrx-notch-frequencies").val().trim();
    const frequencies = input ? input.split(",").map(v => Number(v.trim())) : [];
    const value = {
        nb: $("#openwebrx-nb").prop("checked"),
        threshold_db: Number($("#openwebrx-nb-threshold").val()),
        auto: $("#openwebrx-anf").prop("checked"),
        frequencies,
        width: Number($("#openwebrx-notch-width").val())
    };
    if (frequencies.length > 8 || frequencies.some(f => !Number.isFinite(f) || f < 20 || f > 24000) ||
        value.threshold_db < 3 || value.threshold_db > 60 || value.width < 5 || value.width > 500) {
        $("#openwebrx-interference-status").text("Check DSP parameters");
        return;
    }
    LS.save("interference", JSON.stringify(value));
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({type:"connectionproperties", params:{interference:value}}));
        $("#openwebrx-interference-status").text("Waiting for DSP status…");
    }
};

UI.updateInterferenceState = function(state) {
    if (state.hardware_gain) this.updateHardwareReadback(state.hardware_gain);
    if (state.native_agc) {
        const gain = state.native_agc.gain;
        $("#dsp-native-agc-meter").text(gain == null ? "Native gain unavailable / bypass" :
            "Native gain: " + (20*Math.log10(Math.max(gain, 1e-12))).toFixed(1) + " dB");
    }
    if (state.sam) {
        const sam = state.sam;
        $("#dsp-sam-status").text(!sam.active ? "Native AFC / inactive" :
            (sam.locked ? "SYNC " + (sam.sideband || "both").toUpperCase() + " tracking" : "Acquiring / envelope fallback") +
            (sam.frequency_hz == null ? "" : " · offset " + sam.frequency_hz.toFixed(1) + " Hz"));
    }
    if (state.receive_afc) {
        const afc = state.receive_afc;
        $("#dsp-afc-status").text(!afc.active ? "Off / unsupported mode" : afc.state + (afc.relative ? " · relative" : "") + " · " + afc.offset_hz.toFixed(1) + " Hz" + (afc.mode==="cw" ? " · tracks "+afc.track_count : ""));
    }
    const nr = state.nr;
    $("#openwebrx-nr-status").text(nr.active ? "NR active · threshold " + nr.threshold_db + " dB" :
        (nr.requested && !nr.supported ? "NR requested; mono audio only" :
        (nr.requested ? "NR requested; not active" : "NR off")));
    const nb = state.nb, notch = state.notch;
    const nbText = nb.active ? "IF NB: " + nb.blanked + "/" + nb.samples + " samples blanked" :
        (nb.requested ? "IF NB requested; not active" : "IF NB off");
    let notchText = notch.active ? "Audio notch: " + notch.samples + " samples processed" :
        (notch.requested ? (notch.supported ? "Audio notch requested; not active" : "Audio notch: mono audio only") : "Audio notch off");
    if (notch.active && notch.auto) {
        const frequencies = notch.auto_frequencies || [notch.auto_frequency];
        const locked = frequencies.filter(f => f != null);
        notchText += locked.length ? " · ANF locked " + locked.map(f => f.toFixed(1)).join(" / ") + " Hz" : " · ANF searching";
    }
    $("#openwebrx-interference-status").text(nbText + " · " + notchText);
    if (state.advanced) {
        const summary = Object.entries(state.advanced).map(([name, stage]) => {
            if (!stage.active) return name + ": bypassed";
            let result = name + ": " + (stage.samples || 0) + " samples";
            if (stage.gain_db != null) result += " · AF gain " + stage.gain_db.toFixed(1) + " dB";
            if (stage.nr) result += " · NR " + stage.nr + " · latency " + stage.latency_ms + " ms";
            if (stage.nr_error) result += " · " + stage.nr_error;
            if (stage.nr_initializing) result += " · initializing model";
            if (stage.model) result += " · " + stage.model + " · frames " + (stage.inference_frames || 0);
            if (stage.vad != null) result += " · speech probability " + stage.vad.toFixed(2);
            if (stage.iq_backend) result += " · kernel " + stage.iq_backend;
            if (stage.blanked != null) result += " · interpolated " + stage.blanked;
            if (stage.realtime_factor != null) result += " · DSP/real-time " + (stage.realtime_factor*100).toFixed(1) + "%";
            if (stage.rms_out_dbfs != null) result += " · RMS " + stage.rms_out_dbfs.toFixed(1) + " dBFS";
            if (stage.snr_estimate_db != null) result += " · model SNR " + stage.snr_estimate_db.toFixed(1) + " dB";
            if (name === "front" && stage.iq_gain_db != null) result += " · IQ " + stage.iq_gain_db.toFixed(2) + " dB / " + stage.iq_phase_deg.toFixed(2) + "°";
            return result;
        });
        $("#dsp-advanced-status").text(summary.join(" | "));
    }
};
UI.requestInterferenceState = function() {
    if (ws && ws.readyState === WebSocket.OPEN &&
            ["interference", "if_dsp", "dsp_diagnostics", "gain"].some(name =>
                !$("#openwebrx-section-" + name).next().hasClass("closed"))) {
        ws.send(JSON.stringify({type:"dspstatus"}));
    }
};

UI.enhancementDefaults = {audio: {"nr":"off","strength":0.6,"adaptive_anf":false,"anf_strength":0.8,"highpass":0,"lowpass":0,"apf":0,"apf_width":100,"eq_low":0,"eq_mid":0,"eq_high":0,"leveler":false,"target_db":-18,"attack_ms":10,"release_ms":500,"hang_ms":100,"max_gain_db":24}, if: {"dc":false,"iq_auto":false,"iq_gain_db":0,"iq_phase_deg":0,"notch":false,"notch_hz":0,"notch_width":100,"wide_nb":false,"nb_threshold":20}, agc: {"attack_ms":10,"release_ms":500,"hang_ms":100,"reference_db":-3,"max_gain_db":60}, sam: {"enabled":false,"bandwidth_hz":100,"sideband":"both","adaptive":false}, afc: {"enabled":false,"range_hz":500,"pilot_hz":800,"ssb_pilot":false,"ssb_relative":false}};
UI.enhancementField = function(group, key) {
    return document.getElementById("dsp-" + group + "-" + key);
};
UI.populateEnhancement = function(group, config) {
    Object.entries(config).forEach(([key, value]) => {
        const field = this.enhancementField(group, key);
        if (typeof value === "boolean") field.checked = value;
        else field.value = value;
    });
};
UI.loadEnhancements = function() {
    Object.entries(this.enhancementDefaults).forEach(([group, defaults]) => {
        let saved = {};
        if (LS.has("dsp_" + group)) {
            try { saved = JSON.parse(LS.loadStr("dsp_" + group)); }
            catch (error) { console.warn("Invalid DSP preference", group, error.message); }
        }
        const config = Object.fromEntries(Object.keys(defaults).map(key => [key, saved[key] ?? defaults[key]]));
        this.populateEnhancement(group, config);
        this.applyEnhancement(group);
    });
};
UI.setRnnoiseAvailable = function(available) {
    const field = document.getElementById("dsp-audio-nr");
    const option = field.querySelector('option[value="rnnoise"]');
    option.disabled = !available;
    option.textContent = available ? "RNNoise (speech)" : "RNNoise (native library unavailable)";
};
UI.setDeepfilterAvailable = function(available) {
    const option = document.getElementById("dsp-audio-nr").querySelector('option[value="deepfilternet"]');
    option.disabled = !available;
    option.textContent = available ? "DeepFilterNet3 (speech)" : "DeepFilterNet3 (native library unavailable)";
};
UI.applyEnhancement = function(group) {
    const defaults = this.enhancementDefaults[group];
    const config = {};
    for (const [key, defaultValue] of Object.entries(defaults)) {
        const field = this.enhancementField(group, key);
        if (!field.checkValidity()) { field.reportValidity(); return; }
        config[key] = typeof defaultValue === "boolean" ? field.checked :
            (typeof defaultValue === "number" ? Number(field.value) : field.value);
    }
    if (group === "audio" && config.lowpass && config.highpass >= config.lowpass) {
        document.getElementById("dsp-advanced-status").textContent = "High-pass must be below low-pass";
        return;
    }
    LS.save("dsp_" + group, JSON.stringify(config));
    if (ws && ws.readyState === WebSocket.OPEN) {
        const name = {audio:"audio_enhancement", if:"if_enhancement", agc:"native_agc", sam:"sam_tracking", afc:"receive_afc"}[group];
        ws.send(JSON.stringify({type:"connectionproperties", params:{[name]:config}}));
    }
};
UI.resetEnhancement = function(group) {
    this.populateEnhancement(group, this.enhancementDefaults[group]);
    this.applyEnhancement(group);
};

/* Independent preset scopes: retain the current protocol's complete object
 * contracts, but replace only the fields owned by the selected function. */
UI.dspFunctions = {
    channel_nb: {"group":"interference","fields":{"nb":"openwebrx-nb","threshold_db":"openwebrx-nb-threshold"},"recipes":{"off":["Off",false,20],"light":["Light",true,24],"normal":["Moderate",true,20],"strong":["Strong",true,16]}},
    wide_nb: {"group":"if","fields":{"wide_nb":"dsp-if-wide_nb","nb_threshold":"dsp-if-nb_threshold"},"recipes":{"off":["Off",false,20],"light":["Light",true,24],"normal":["Moderate",true,20],"strong":["Strong",true,16]}},
    dc: {"group":"if","fields":{"dc":"dsp-if-dc"},"recipes":{"off":["Off",false],"on":["Remove DC spike",true]}},
    iq: {"group":"if","fields":{"iq_auto":"dsp-if-iq_auto","iq_gain_db":"dsp-if-iq_gain_db","iq_phase_deg":"dsp-if-iq_phase_deg"},"recipes":{"off":["Off / uncorrected",false,0,0],"manual":["Manual calibration",false,null,null],"auto":["Automatic (circular noise)",true,0,0]}},
    if_notch: {"group":"if","fields":{"notch":"dsp-if-notch","notch_hz":"dsp-if-notch_hz","notch_width":"dsp-if-notch_width"},"recipes":{"off":["Off",false,null,100],"narrow":["Narrow · 50 Hz",true,null,50],"normal":["Standard · 100 Hz",true,null,100],"wide":["Wide · 250 Hz",true,null,250]}},
    sam: {"group":"sam","fields":{"enabled":"dsp-sam-enabled","bandwidth_hz":"dsp-sam-bandwidth_hz","sideband":"dsp-sam-sideband","adaptive":"dsp-sam-adaptive"},"recipes":{"off":["Native detector",false,100,"both",false],"slow":["SYNC DSB · 40 Hz",true,40,"both",false],"normal":["SYNC DSB · 100 Hz",true,100,"both",false],"fast":["SYNC DSB · 200 Hz",true,200,"both",false],"usb":["SYNC USB",true,100,"usb",false],"lsb":["SYNC LSB",true,100,"lsb",false],"adaptive":["Adaptive FLL/PLL · DSB",true,40,"both",true],"auto":["Adaptive FLL/PLL · Auto sideband",true,40,"auto",true]}},
    legacy_nr: {"group":"nr","fields":{"nr_enabled":"openwebrx-nr-enabled","nr_threshold":"openwebrx-panel-nr"},"recipes":{"off":["Off",false,0],"standard":["Standard · 0 dB",true,0]}},
    nr: {"group":"audio","fields":{"nr":"dsp-audio-nr","strength":"dsp-audio-strength"},"recipes":{"off":["Off","off",0.6],"spectral_light":["Spectral · light","spectral",0.35],"spectral_normal":["Spectral · moderate","spectral",0.6],"spectral_strong":["Spectral · strong","spectral",0.85],"adaptive_light":["Adaptive NLMS · light","adaptive",0.35],"adaptive_normal":["Adaptive NLMS · moderate","adaptive",0.6],"adaptive_strong":["Adaptive NLMS · strong","adaptive",0.85],"rnnoise_light":["RNNoise · light","rnnoise",0.4],"rnnoise":["RNNoise · moderate","rnnoise",0.7],"rnnoise_strong":["RNNoise · strong","rnnoise",0.9],"dfn_light":["DeepFilterNet3 · light","deepfilternet",0.4],"dfn":["DeepFilterNet3 · moderate","deepfilternet",0.75],"dfn_strong":["DeepFilterNet3 · strong","deepfilternet",0.95]}},
    notch: {"group":"interference","fields":{"auto":"openwebrx-anf","frequencies":"openwebrx-notch-frequencies","width":"openwebrx-notch-width"},"recipes":{"off":["Off",false,[],50],"auto_narrow":["Auto · 25 Hz",true,[],25],"auto_normal":["Auto · 50 Hz",true,[],50],"auto_wide":["Auto · 100 Hz",true,[],100],"manual_narrow":["Manual · 25 Hz",false,null,25],"manual_normal":["Manual · 50 Hz",false,null,50],"manual_wide":["Manual · 100 Hz",false,null,100]}},
    anf: {"group":"audio","fields":{"adaptive_anf":"dsp-audio-adaptive_anf","anf_strength":"dsp-audio-anf_strength"},"recipes":{"off":["Off",false,0.8],"light":["Light",true,0.35],"normal":["Moderate",true,0.6],"strong":["Strong",true,0.85]}},
    filter: {"group":"audio","fields":{"highpass":"dsp-audio-highpass","lowpass":"dsp-audio-lowpass"},"recipes":{"off":["Off / original",0,0],"speech_wide":["Wide speech · 200–3500 Hz",200,3500],"speech":["Speech · 250–3000 Hz",250,3000],"speech_narrow":["Narrow speech · 300–2400 Hz",300,2400],"rumble":["Rumble cut · 200 Hz HP",200,0],"hiss":["Hiss cut · 3000 Hz LP",0,3000]}},
    apf: {"group":"audio","fields":{"apf":"dsp-audio-apf","apf_width":"dsp-audio-apf_width"},"recipes":{"off":["Off",0,100],"wide":["CW · 250 Hz width",600,250],"normal":["CW · 100 Hz width",600,100],"narrow":["CW · 50 Hz width",600,50]}},
    eq: {"group":"audio","fields":{"eq_low":"dsp-audio-eq_low","eq_mid":"dsp-audio-eq_mid","eq_high":"dsp-audio-eq_high"},"recipes":{"flat":["Flat / off",0,0,0],"clarity":["Speech clarity",-3,2,3],"dx":["DX / weak speech",-5,4,2],"warm":["Warm voice",3,1,-3],"hiss":["Hiss reduction",0,2,-6],"broadcast":["Broadcast listening",2,-1,2],"bright":["Bright / presence",-2,1,4],"focus":["Midrange focus",-5,3,-5]}},
    leveler: {"group":"audio","fields":{"leveler":"dsp-audio-leveler","target_db":"dsp-audio-target_db","attack_ms":"dsp-audio-attack_ms","release_ms":"dsp-audio-release_ms","hang_ms":"dsp-audio-hang_ms","max_gain_db":"dsp-audio-max_gain_db"},"recipes":{"off":["Off",false,-18,10,500,100,24],"gentle":["Gentle leveling",true,-20,30,1200,200,12],"normal":["Normal speech",true,-18,10,500,100,24],"fast":["Fast response",true,-18,5,250,50,18],"slow":["Slow / stable",true,-20,40,2000,250,18]}}
};
UI.setSpectrumTrace = function(mode) {
    this.toggleSpectrum(true);
    spectrum.setTraceMode(mode);
    LS.save("spectrum_trace",mode);
};
UI.spectrumPeak = function() {
    this.toggleSpectrum(true);
    spectrum.searchPeak();
};
UI.spectrumReference = function() {
    spectrum.setReference();
};
UI.resetSpectrumTrace = function() {
    spectrum.resetAnalysis();
    spectrum.updateMarkerReadout();
};
UI.dspFunctionDefaults = function(group) {
    if (group === "interference") return {nb:false,threshold_db:20,auto:false,frequencies:[],width:50};
    if (group === "nr") return {nr_enabled:false,nr_threshold:0};
    return this.enhancementDefaults[group];
};
UI.dspFunctionStorage = function(key) {
    if (!LS.has(key)) return null;
    try { return JSON.parse(LS.loadStr(key)); }
    catch (error) { console.warn("Invalid DSP preference",key,error.message); return null; }
};
UI.dspFunctionGroup = function(group) {
    const defaults = this.dspFunctionDefaults(group);
    if (group === "nr") return {nr_enabled:this.nrEnabled,nr_threshold:this.nrThreshold};
    const saved = this.dspFunctionStorage(group === "interference" ? group : "dsp_" + group);
    return Object.fromEntries(Object.entries(defaults).map(([key,value]) => [key,saved?.[key] ?? value]));
};
UI.dspFunctionElement = function(id,suffix="") {
    return document.getElementById("dsp-function-" + id + suffix);
};
UI.dspFunctionCurrent = function(id) {
    const spec = this.dspFunctions[id];
    const config = this.dspFunctionGroup(spec.group);
    return Object.keys(spec.fields).map(key => config[key]);
};
UI.readDspFunction = function(id) {
    const spec = this.dspFunctions[id];
    const defaults = this.dspFunctionDefaults(spec.group);
    const values = [];
    for (const [key,fieldId] of Object.entries(spec.fields)) {
        const field = document.getElementById(fieldId);
        if (!field.checkValidity()) return null;
        let value = field.value;
        if (Array.isArray(defaults[key])) {
            value = value.trim() ? value.split(",").map(part => Number(part.trim())) : [];
            if (value.length > 8 || value.some(f => !Number.isFinite(f) || f < 20 || f > 24000)) return null;
        } else if (typeof defaults[key] === "boolean") value = field.checked;
        else if (typeof defaults[key] === "number") {
            if (value === "" || !Number.isFinite(Number(value))) return null;
            value = Number(value);
        }
        values.push(value);
    }
    if (id === "filter" && values[1] && values[0] >= values[1]) return null;
    return values;
};
UI.populateDspFunction = function(id,values) {
    Object.values(this.dspFunctions[id].fields).forEach((fieldId,i) => {
        const field = document.getElementById(fieldId);
        const value = values[i];
        if (typeof value === "boolean") field.checked = value;
        else field.value = Array.isArray(value) ? value.join(", ") : value;
    });
    if (id === "legacy_nr") {
        document.getElementById("openwebrx-panel-nr").disabled = !values[0];
        document.getElementById("openwebrx-nr-value").textContent = values[1] + " dB";
    }
};
UI.savedDspFunction = function(id) {
    const saved = this.dspFunctionStorage("dsp_function_user_" + id);
    return Array.isArray(saved) && saved.length === Object.keys(this.dspFunctions[id].fields).length ? saved : null;
};
UI.dspFunctionRecipe = function(id,preset,context=this.dspFunctionCurrent(id)) {
    if (preset === "current") return this.dspFunctionCurrent(id);
    if (preset === "user") return this.savedDspFunction(id);
    const recipe = this.dspFunctions[id].recipes[preset];
    return recipe ? recipe.slice(1).map((value,i) => value === null ? context[i] : value) : null;
};
UI.describeDspFunction = function(id) {
    const select = this.dspFunctionElement(id);
    if (!select) return;
    const active = this.dspFunctionCurrent(id);
    const draft = this.readDspFunction(id);
    const recipe = this.dspFunctionRecipe(id,select.value,active);
    const equal = (a,b) => JSON.stringify(a) === JSON.stringify(b);
    const status = this.dspFunctionElement(id,"-status");
    status.textContent = !draft ? "Check parameters" :
        !equal(draft,active) ? "Edited — Apply to use" :
        !equal(active,recipe) ? "Applied · modified from preset" : "";
};
UI.initDspFunctions = function() {
    this.dspFunctionsInitialized = false;
    const equal = (a,b) => JSON.stringify(a) === JSON.stringify(b);
    for (const [id,spec] of Object.entries(this.dspFunctions)) {
        const select = this.dspFunctionElement(id);
        if (!select) continue;
        const option = (label,value) => {
            const node = document.createElement("option");
            node.value = value;
            node.textContent = label;
            return node;
        };
        const current = this.dspFunctionCurrent(id);
        const saved = this.savedDspFunction(id);
        this.populateDspFunction(id,current);
        select.replaceChildren(option("Current / custom","current"),
            ...Object.entries(spec.recipes).map(([key,recipe]) => option(recipe[0],key)),
            option("My saved preset","user"));
        select.options[select.options.length-1].disabled = !saved;
        const key = "dsp_function_active_" + id;
        const stored = LS.has(key) ? LS.loadStr(key) : "";
        const match = Object.keys(spec.recipes).find(name => equal(current,this.dspFunctionRecipe(id,name,current)));
        select.value = (Object.hasOwn(spec.recipes,stored) || stored === "current" || (stored === "user" && saved)) ?
            stored : (match || (equal(saved,current) ? "user" : "current"));
        const details = this.dspFunctionElement(id,"-parameters");
        details.oninput = details.onchange = () => {
            if (id === "legacy_nr") {
                const on = document.getElementById("openwebrx-nr-enabled").checked;
                const slider = document.getElementById("openwebrx-panel-nr");
                slider.disabled = !on;
                document.getElementById("openwebrx-nr-value").textContent = slider.value + " dB";
            }
            this.describeDspFunction(id);
        };
        this.describeDspFunction(id);
    }
    this.dspFunctionsInitialized = Boolean(this.dspFunctionElement("legacy_nr"));
};
UI.commitDspFunction = function(id,values) {
    const spec = this.dspFunctions[id];
    const group = spec.group;
    const config = this.dspFunctionGroup(group);
    Object.keys(spec.fields).forEach((key,i) => { config[key] = values[i]; });
    let params;
    if (group === "nr") {
        this.nrEnabled = config.nr_enabled;
        this.nrThreshold = config.nr_threshold;
        LS.save("nr_enabled",this.nrEnabled);
        LS.save("nr_threshold",this.nrThreshold);
        params = config;
    } else {
        LS.save(group === "interference" ? group : "dsp_" + group,JSON.stringify(config));
        const wire = {interference:"interference",if:"if_enhancement",audio:"audio_enhancement",sam:"sam_tracking",afc:"receive_afc"};
        params = {[wire[group]]:config};
    }
    LS.save("dsp_function_active_" + id,this.dspFunctionElement(id).value);
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({type:"connectionproperties",params}));
    }
    this.describeDspFunction(id);
};
UI.applyDspFunction = function(id) {
    const values = this.readDspFunction(id);
    if (!values) {
        this.dspFunctionElement(id,"-status").textContent = "Check parameter ranges";
        return false;
    }
    this.commitDspFunction(id,values);
    return true;
};
UI.selectDspFunction = function(id,preset) {
    const values = this.dspFunctionRecipe(id,preset,this.readDspFunction(id) || this.dspFunctionCurrent(id));
    if (!values) return;
    this.populateDspFunction(id,values);
    this.applyDspFunction(id);
};
UI.saveDspFunction = function(id) {
    const values = this.readDspFunction(id);
    if (!values) {
        this.dspFunctionElement(id,"-status").textContent = "Check parameter ranges";
        return;
    }
    LS.save("dsp_function_user_" + id,JSON.stringify(values));
    const select = this.dspFunctionElement(id);
    select.options[select.options.length-1].disabled = false;
    select.value = "user";
    this.commitDspFunction(id,values);
};
UI.resetDspFunction = function(id) {
    const select = this.dspFunctionElement(id);
    const values = this.dspFunctionRecipe(id,select.value,this.dspFunctionCurrent(id));
    if (!values) return;
    this.populateDspFunction(id,values);
    this.applyDspFunction(id);
};

UI.readDspPassband = function() {
    const demod = this.getDemodulator();
    if (!demod) return;
    const passband = demod.getBandpass();
    document.getElementById("dsp-low-cut").value = passband.low_cut;
    document.getElementById("dsp-high-cut").value = passband.high_cut;
    document.getElementById("dsp-if-shift").value = 0;
};
UI.applyDspPassband = function() {
    const demod = this.getDemodulator();
    if (!demod) return;
    const low = document.getElementById("dsp-low-cut");
    const high = document.getElementById("dsp-high-cut");
    const shift = Number(document.getElementById("dsp-if-shift").value);
    const lo = Number(low.value)+shift, hi = Number(high.value)+shift;
    const status = document.getElementById("dsp-passband-status");
    if (!low.value || !high.value || !Number.isFinite(lo) || !Number.isFinite(hi) || lo >= hi) {
        status.textContent = "Read current passband or enter valid cutoffs";
        return;
    }
    demod.setBandpass({low_cut:lo, high_cut:hi});
    this.readDspPassband();
    status.textContent = "Requested " + lo + " to " + hi + " Hz";
};

UI.updateAirspyGainControls = function(state) {
    const container = document.getElementById("openwebrx-airspy-gain-controls");
    if (this.hardwareGainFamily !== "airspy") return;
    const stages = Object.entries(state.supported ? state.gains || {} : {}).filter(([name,g]) =>
        ["LNA","MIX","VGA","RF"].includes(name) && !g.read_only &&
        Number.isFinite(g.min) && Number.isFinite(g.max) && Number.isFinite(g.value));
    const signature = JSON.stringify([state.gain_family, state.serial, state.agc_supported, state.adaptive_vga !== undefined, state.auto_level !== undefined,
        stages.map(([name,g])=>[name,g.min,g.max,g.step])]);
    if (signature !== this.airspyGainSignature) {
        this.airspyGainSignature=signature;
        container.replaceChildren();
        if (!stages.length) {
            container.textContent="Driver does not expose adjustable gain stages";
            return;
        }
        const quick = document.createElement("div");
        quick.className = "gain-presets";
        const addPreset = (title, value) => {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = title;
            button.dataset.gain = JSON.stringify(value);
            button.onclick = () => this.setHardwareGain("rf_gain",value);
            quick.append(button);
        };
        if (state.agc_supported) addPreset(state.auto_level !== undefined || state.adaptive_vga !== undefined ? "Fully automatic" : "Hardware AGC","auto");
        if (state.gain_family === "airspy") {
            addPreset("Balanced", {mode:"linearity",level:14});
            addPreset("Strong signals", {mode:"linearity",level:8});
            addPreset("Weak signals", {mode:"sensitivity",level:17});
        }
        const advanced = document.createElement("details");
        advanced.className = "gain-advanced";
        const summary = document.createElement("summary");
        summary.textContent = "Advanced gain";
        advanced.append(summary);
        container.append(quick,advanced);
        const inputs={};
        for (const [name,g] of stages) {
            const row=document.createElement("div"), label=document.createElement("label"), input=document.createElement("input");
            row.className="advanced-gain-row";
            input.id="openwebrx-airspy-gain-"+name;
            label.htmlFor=input.id;
            label.textContent=name+(state.gain_family==="airspy"?" index":" nominal dB");
            input.type="number";input.required=true;input.min=g.min;input.max=g.max;
            input.step=g.step>0?g.step:state.gain_family==="airspy"?1:6;
            input.value=g.value;
            inputs[name]=input;
            row.append(label,input);advanced.append(row);
        }
        const row=document.createElement("div");row.className="advanced-gain-row";
        const manual=document.createElement("button");manual.type="button";manual.id="airspy-apply-manual";manual.textContent="Apply manual gain";
        manual.onclick=()=>{
            if (Object.values(inputs).every(input=>input.reportValidity()))
                this.setHardwareGain("rf_gain",Object.fromEntries(Object.entries(inputs).map(([name,input])=>[name,input.valueAsNumber])));
        };
        row.append(manual);
        if (state.auto_level !== undefined && state.agc_supported) {
            const hardware = document.createElement("button");
            hardware.type = "button";
            hardware.textContent = "Hardware AGC";
            hardware.onclick = () => this.setHardwareGain("rf_gain","hardware");
            row.append(hardware);
        }
        if (state.gain_family === "airspy") {
            const presetRow=document.createElement("div");presetRow.className="advanced-gain-row";
            const mode=document.createElement("select");
            for (const name of ["linearity","sensitivity"]) mode.add(new Option(name,name));
            const level=document.createElement("input");level.type="number";level.min=0;level.max=21;level.step=1;level.value=15;level.required=true;
            const apply=document.createElement("button");apply.type="button";apply.textContent="Apply preset";
            apply.onclick=()=>{if (level.reportValidity()) this.setHardwareGain("rf_gain",{mode:mode.value,level:level.valueAsNumber});};
            presetRow.append(mode,level,apply);advanced.append(presetRow);
        }
        const read=document.createElement("button");read.type="button";read.textContent="Read current";
        read.onclick=()=>{for(const [name,input] of Object.entries(inputs)) input.value=this.airspyGainReadback[name].value;};
        row.append(read);advanced.append(row);
        advanced.append(document.getElementById("gain-memory-actions").cloneNode(true));
        advanced.lastElementChild.removeAttribute("id");
    }
    this.airspyGainReadback=Object.fromEntries(stages);
    for (const element of container.querySelectorAll("input,button,select")) element.disabled=!this.hardwareGainAllowed || !this.hardwareGainSupported;
};

UI.updateHardwareReadback = function(state) {
    const output = document.getElementById("dsp-hardware-readback");
    this.updateAirspyGainControls(state);
    if (!state.supported) {
        output.textContent = state.reason || state.error || "Driver readback unavailable";
        return;
    }
    this.gainDeviceKey = JSON.stringify([state.gain_family || "sdrplay",state.hardware,state.serial]);
    const parts = [state.hardware || "SDR", state.agc === undefined ? "AGC unknown" : "AGC " + (state.agc ? "Auto" : "Manual")];
    const gains = state.gains || {};
    const active = this.hardwareGainFamily === "airspy"
        ? JSON.stringify(state.hardware_agc ? "hardware" : state.agc ? "auto" : state.requested_gain)
        : (state.agc ? "auto" : String(gains.IFGR?.value));
    const panel = document.getElementById(this.hardwareGainFamily === "airspy" ? "openwebrx-airspy-gain-controls" : "openwebrx-rsp-gain-controls");
    for (const button of panel.querySelectorAll("[data-gain]"))
        button.setAttribute("aria-pressed", String(button.dataset.gain === active));
    for (const [name, field] of [["RFGR", "openwebrx-rf-state"], ["IFGR", "openwebrx-ifgr"]]) {
        const gain = gains[name];
        if (!gain) continue;
        const input = document.getElementById(field);
        input.min = gain.min;
        input.max = gain.max;
        parts.push(name + " " + gain.value + " [" + gain.min + "–" + gain.max + "]");
    }
    if (state.gain_family === "airspy" || state.gain_family === "airspyhf") {
        for (const [name,gain] of Object.entries(gains)) parts.push(name+" "+gain.value+(state.gain_family==="airspy"?" index":" nominal dB"));
        parts.push("Cached control state; not sample-aligned");
        if (state.auto_level >= 0) parts.push("LNA/MIX/VGA Auto " + state.auto_level + "/21");
        else if (state.gain_family==="airspy" && state.agc) parts.push(state.adaptive_vga ? "LNA/MIX AGC + adaptive VGA" : "LNA/MIX AGC; VGA fixed");
        if (state.requested_gain?.mode) parts.push(state.requested_gain.mode+" "+state.requested_gain.level);
        if (state.gain_family==="airspyhf") parts.push("Internal digital AGC not observable");
    }
    if (Number.isFinite(state.driver_current_gain_db)) parts.push("API CURRENT " + state.driver_current_gain_db.toFixed(2) + " dB");
    else if (Number.isFinite(state.nominal_gain_reduction_db)) parts.push("Nominal GR " + state.nominal_gain_reduction_db.toFixed(1) + " dB");
    const target = state.settings && state.settings.agc_setpoint;
    if (target && target.value != null) parts.push("Target " + target.value + " dBFS");
    output.textContent = "Driver-reported · " + parts.join(" · ");
};
