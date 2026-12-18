#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define SEGMENT_BYTES (6u << 20)
#define PASSES 6

typedef struct timespec stamp_t;

static stamp_t stamp(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t;
}

static long elapsed_ms(stamp_t from, stamp_t to) {
    return (to.tv_sec - from.tv_sec) * 1000L + (to.tv_nsec - from.tv_nsec) / 1000000L;
}

static uint32_t legacy_digest(const uint8_t *p, size_t n) {
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; ++i) {
        h ^= p[i];
        h *= 16777619u;
    }
    return h;
}

static uint32_t wide_digest(const uint8_t *p, size_t n) {
    uint32_t h = 2166136261u;
    const uint64_t *w = (const uint64_t *)p;
    for (size_t i = 0; i < n / 8; ++i) {
        uint64_t v = w[i];
        h ^= (uint32_t)(v ^ (v >> 32));
        h *= 16777619u;
    }
    return h;
}

int main(void) {
    uint8_t *segment = malloc(SEGMENT_BYTES);
    for (size_t i = 0; i < SEGMENT_BYTES; ++i)
        segment[i] = (uint8_t)((i * 31u) ^ (i >> 7));

    const size_t span = SEGMENT_BYTES - PASSES * 8;
    uint64_t legacy = 0, wide = 0;

    const stamp_t t0 = stamp();
    for (int p = 0; p < PASSES; ++p) legacy += legacy_digest(segment + p * 8, span);
    const stamp_t t1 = stamp();
    for (int p = 0; p < PASSES; ++p) wide += wide_digest(segment + p * 8, span);
    const stamp_t t2 = stamp();

    printf("segment_mb=%u passes=%d legacy_ms=%ld wide_ms=%ld digests=%llu/%llu\n",
           SEGMENT_BYTES >> 20, PASSES, elapsed_ms(t0, t1), elapsed_ms(t1, t2),
           (unsigned long long)legacy, (unsigned long long)wide);
    free(segment);
    return 0;
}
