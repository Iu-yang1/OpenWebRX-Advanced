// Native SIMD kernels for interleaved complex float IQ; GPL-3.0-or-later.
#include <cstddef>
#if defined(__x86_64__) || defined(__i386__)
#include <immintrin.h>
#endif
#if defined(__aarch64__)
#include <arm_neon.h>
#endif

static void iq_scalar(const float* x, float* y, size_t n, float invgain, float sine, float invcos) {
    for (size_t i=0; i<n; ++i) {
        y[2*i] = x[2*i];
        y[2*i+1] = (x[2*i+1]*invgain-x[2*i]*sine)*invcos;
    }
}

#if defined(__x86_64__) || defined(__i386__)
__attribute__((target("avx2")))
static void iq_avx2(const float* x, float* y, size_t n, float invgain, float sine, float invcos) {
    const auto g = _mm256_set1_ps(invgain), s = _mm256_set1_ps(sine), c = _mm256_set1_ps(invcos);
    size_t i=0;
    for (; i+4<=n; i+=4) {
        const auto z = _mm256_loadu_ps(x+2*i);
        const auto inphase = _mm256_moveldup_ps(z);
        const auto quad = _mm256_movehdup_ps(z);
        const auto corrected = _mm256_mul_ps(_mm256_sub_ps(_mm256_mul_ps(quad,g),_mm256_mul_ps(inphase,s)),c);
        _mm256_storeu_ps(y+2*i,_mm256_blend_ps(z,corrected,0xAA));
    }
    iq_scalar(x+2*i,y+2*i,n-i,invgain,sine,invcos);
}
#endif

#if defined(__aarch64__)
static void iq_neon(const float* x, float* y, size_t n, float invgain, float sine, float invcos) {
    size_t i=0;
    for (; i+4<=n; i+=4) {
        auto z=vld2q_f32(x+2*i);
        z.val[1]=vmulq_n_f32(vsubq_f32(vmulq_n_f32(z.val[1],invgain),vmulq_n_f32(z.val[0],sine)),invcos);
        vst2q_f32(y+2*i,z);
    }
    iq_scalar(x+2*i,y+2*i,n-i,invgain,sine,invcos);
}
#endif

extern "C" const char* owrx_dsp_backend() {
#if defined(__x86_64__) || defined(__i386__)
    if (__builtin_cpu_supports("avx2")) return "avx2";
#elif defined(__aarch64__)
    return "neon";
#endif
    return "scalar";
}

extern "C" void owrx_iq_correct(const float* x, float* y, size_t n, float invgain, float sine, float invcos) {
#if defined(__x86_64__) || defined(__i386__)
    if (__builtin_cpu_supports("avx2")) {
        iq_avx2(x,y,n,invgain,sine,invcos);
        return;
    }
#elif defined(__aarch64__)
    iq_neon(x,y,n,invgain,sine,invcos);
    return;
#endif
    iq_scalar(x,y,n,invgain,sine,invcos);
}

extern "C" void owrx_iq_reference(const float* x, float* y, size_t n, float invgain, float sine, float invcos) {
    iq_scalar(x,y,n,invgain,sine,invcos);
}
