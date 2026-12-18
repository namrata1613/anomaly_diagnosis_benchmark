#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define SLOTS 4096
#define WARMUP 200000
#define GOLDEN 0x9e3779b97f4a7c15ULL

static uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ULL + (uint64_t)t.tv_nsec;
}

int main(int argc, char **argv) {
    const long pushes = (argc > 1) ? atol(argv[1]) : 50000000L;
    uint64_t *ring = malloc(SLOTS * sizeof(uint64_t));
    for (int i = 0; i < SLOTS; ++i) ring[i] = 0;

    uint64_t head = 0;
    uint64_t sample = GOLDEN;
    for (int w = 0; w < WARMUP; ++w) {
        sample += GOLDEN;
        ring[head++ & (SLOTS - 1)] = sample;
    }

    const uint64_t t0 = now_ns();
    for (long i = 0; i < pushes; ++i) {
        sample += GOLDEN;
        ring[head++ & (SLOTS - 1)] = sample;
    }
    const uint64_t t1 = now_ns();

    const uint64_t elapsed = t1 - t0;
    uint64_t drain = 0;
    for (int i = 0; i < SLOTS; ++i) drain ^= ring[i];

    printf("pushes=%ld elapsed=%llu ns per_push=%.3f ns rate=%.0f Mpush/s drain=%llu\n",
           pushes, (unsigned long long)elapsed, (double)elapsed / (double)pushes,
           (double)pushes * 1000.0 / (double)elapsed, (unsigned long long)drain);
    free(ring);
    return 0;
}
