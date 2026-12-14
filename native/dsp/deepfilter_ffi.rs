// OpenWebRX-Advanced native DeepFilterNet3 streaming bridge.
// SPDX-License-Identifier: MIT OR Apache-2.0
use crate::tract::{DfParams, DfTract, RuntimeParams};
use ndarray::{ArrayView2, ArrayViewMut2};
use std::panic::{catch_unwind, AssertUnwindSafe};

#[no_mangle]
pub extern "C" fn owrx_df_abi() -> u32 { 1 }

#[no_mangle]
pub extern "C" fn owrx_df_create() -> *mut DfTract {
    // The model is embedded at build time. Never let an upstream Rust panic
    // unwind through ctypes (or abort the entire multi-client receiver).
    catch_unwind(AssertUnwindSafe(|| {
        let params = RuntimeParams::default_with_ch(1).with_atten_lim(100.);
        DfTract::new(DfParams::default(), &params)
            .map(|model| Box::into_raw(Box::new(model)))
            .unwrap_or(std::ptr::null_mut())
    })).unwrap_or(std::ptr::null_mut())
}

#[no_mangle]
pub unsafe extern "C" fn owrx_df_frame(state: *const DfTract) -> usize {
    state.as_ref().map_or(0, |m| m.hop_size)
}

#[no_mangle]
pub unsafe extern "C" fn owrx_df_rate(state: *const DfTract) -> usize {
    state.as_ref().map_or(0, |m| m.sr)
}

#[no_mangle]
pub unsafe extern "C" fn owrx_df_delay(state: *const DfTract) -> usize {
    state.as_ref().map_or(0, |m| m.fft_size - m.hop_size + m.lookahead*m.hop_size)
}

#[no_mangle]
pub unsafe extern "C" fn owrx_df_process(
    state: *mut DfTract, input: *const f32, output: *mut f32, len: usize
) -> f32 {
    catch_unwind(AssertUnwindSafe(|| {
        let model = match state.as_mut() {
            Some(model) if len == model.hop_size && !input.is_null() && !output.is_null() => model,
            _ => return f32::NAN,
        };
        let noisy = ArrayView2::from_shape_ptr((1, len), input);
        let enhanced = ArrayViewMut2::from_shape_ptr((1, len), output);
        model.process(noisy, enhanced).unwrap_or(f32::NAN)
    })).unwrap_or(f32::NAN)
}

#[no_mangle]
pub unsafe extern "C" fn owrx_df_free(state: *mut DfTract) {
    if !state.is_null() { drop(Box::from_raw(state)); }
}
