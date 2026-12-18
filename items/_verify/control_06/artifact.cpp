#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <unordered_set>
#include <vector>

namespace {
std::size_t g_live = 0;
constexpr std::uint32_t kIdSpace = 1u << 24;
constexpr std::uint32_t kEvents = 4000000;
}  // namespace

void* operator new(std::size_t n) {
    void* p = std::malloc(n + 16);
    if (!p) throw std::bad_alloc();
    *static_cast<std::size_t*>(p) = n;
    g_live += n;
    return static_cast<char*>(p) + 16;
}
void operator delete(void* p) noexcept {
    if (!p) return;
    char* raw = static_cast<char*>(p) - 16;
    g_live -= *reinterpret_cast<std::size_t*>(raw);
    std::free(raw);
}
void operator delete(void* p, std::size_t) noexcept { operator delete(p); }

int main() {
    std::vector<std::uint32_t> events;
    events.reserve(kEvents);
    for (std::uint32_t i = 0; i < kEvents; ++i)
        events.push_back(static_cast<std::uint32_t>(
            (static_cast<std::uint64_t>(i) * 2654435761u) % kIdSpace));

    const std::size_t floor_bytes = g_live;
    std::unordered_set<std::uint32_t> seen;
    for (std::uint32_t id : events) seen.insert(id);
    const std::size_t set_bytes = g_live - floor_bytes;
    const std::size_t buckets = seen.bucket_count();
    const std::size_t stored = seen.size();

    const std::size_t floor2 = g_live;
    std::vector<std::uint64_t> present(kIdSpace / 64, 0);
    for (std::uint32_t id : events) present[id >> 6] |= 1ull << (id & 63);
    const std::size_t bitset_bytes = g_live - floor2;

    std::size_t disagreements = 0;
    for (std::uint32_t probe = 0; probe < kIdSpace; probe += 17) {
        const bool a = seen.find(probe) != seen.end();
        const bool b = (present[probe >> 6] >> (probe & 63)) & 1ull;
        if (a != b) ++disagreements;
    }

    std::printf("events=%u stored=%zu buckets=%zu\n", kEvents, stored, buckets);
    std::printf("hash_set_bytes=%zu bitset_bytes=%zu reduction=%.1fx\n",
                set_bytes, bitset_bytes, (double)set_bytes / (double)bitset_bytes);
    std::printf("probes=%u disagreements=%zu\n", kIdSpace / 17 + 1, disagreements);
    return 0;
}
