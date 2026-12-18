#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define LOOKUPS 40000000L

static uint32_t shard_slot(uint32_t tenant, uint32_t salt) {
    uint32_t h = tenant ^ salt;
    h ^= h >> 15;
    h *= 0x2c1b3c6dU;
    h ^= h >> 12;
    return h & 0xFFFFU;
}

static uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ULL + (uint64_t)t.tv_nsec;
}

int main(int argc, char **argv) {
    const uint32_t tenant = (argc > 1) ? (uint32_t)strtoul(argv[1], NULL, 10)
                                       : 0x9e3779b9U;
    const uint32_t salt = 0x85ebca6bU;

    uint64_t warm = 0;
    for (int w = 0; w < 4096; ++w) warm += shard_slot(tenant + (uint32_t)w, salt);

    uint64_t acc = 0;
    const uint64_t t0 = now_ns();
    for (long i = 0; i < LOOKUPS; ++i) acc += shard_slot(tenant + (uint32_t)i, salt);
    const uint64_t t1 = now_ns();

    const uint64_t elapsed = t1 - t0;
    const double rate = (double)LOOKUPS * 1000.0 / (double)elapsed;
    printf("warm=%llu elapsed=%llu ns rate=%.0f Mlookup/s acc=%llu\n",
           (unsigned long long)warm, (unsigned long long)elapsed,
           rate, (unsigned long long)acc);
    return 0;
}
