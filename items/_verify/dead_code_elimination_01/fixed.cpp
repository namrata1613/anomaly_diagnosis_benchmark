#include <chrono>
#include <cstdint>
#include <cstdio>
#include <vector>

namespace {

constexpr std::size_t kRecords = 1u << 22;

uint32_t mix(uint32_t h) {
    h ^= h >> 16;
    h *= 0x7feb352dU;
    h ^= h >> 15;
    h *= 0x846ca68bU;
    return h ^ (h >> 16);
}

void digest_to_buffer(const std::vector<uint32_t>& in, std::vector<uint32_t>& out) {
    for (std::size_t i = 0; i < in.size(); ++i) out[i] = mix(in[i]);
}

uint32_t digest_folded(const std::vector<uint32_t>& in) {
    uint32_t acc = 0;
    for (std::size_t i = 0; i < in.size(); ++i) acc += mix(in[i]);
    return acc;
}

}  // namespace

int main() {
    std::vector<uint32_t> in(kRecords), out(kRecords);
    for (std::size_t i = 0; i < kRecords; ++i)
        in[i] = static_cast<uint32_t>(i * 2654435761u);

    using clk = std::chrono::steady_clock;
    const auto t0 = clk::now();
    digest_to_buffer(in, out);
    const auto t1 = clk::now();
    const uint32_t folded_acc = digest_folded(in);
    const auto t2 = clk::now();

    const double buffered = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const double folded = std::chrono::duration<double, std::milli>(t2 - t1).count();
    std::printf("buffered=%.3f ms  folded=%.3f ms  speedup=%.1fx  checksum=%u\n",
                buffered, folded, buffered / folded, out[kRecords - 1] ^ folded_acc);
    return 0;
}
