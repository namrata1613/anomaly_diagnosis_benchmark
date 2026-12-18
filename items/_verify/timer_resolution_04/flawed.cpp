#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <ctime>
#include <vector>

namespace {

constexpr int kOrders = 20000;
constexpr int kBands = 2000;

std::uint64_t now_us() {
    timespec t;
    clock_gettime(CLOCK_MONOTONIC_COARSE, &t);
    return static_cast<std::uint64_t>(t.tv_sec) * 1000000ull + t.tv_nsec / 1000ull;
}

std::uint64_t admit(std::uint32_t order_id, const std::vector<double>& limits) {
    double exposure = 0.0;
    std::uint64_t checks = 0;
    for (int b = 0; b < kBands; ++b) {
        const double notional = static_cast<double>((order_id * 2654435761u + b) % 100000) / 100.0;
        exposure += notional / (1.0 + limits[b]);
        if (exposure > limits[b]) ++checks;
    }
    return checks + static_cast<std::uint64_t>(exposure);
}

}  // namespace

int main() {
    std::vector<double> limits(kBands);
    for (int b = 0; b < kBands; ++b) limits[b] = 50.0 + b * 0.75;

    std::vector<std::uint64_t> latency;
    latency.reserve(kOrders);
    std::uint64_t accepted = 0;

    for (int i = 0; i < kOrders; ++i) {
        const std::uint64_t t0 = now_us();
        accepted += admit(static_cast<std::uint32_t>(i), limits);
        const std::uint64_t t1 = now_us();
        latency.push_back(t1 - t0);
    }

    std::sort(latency.begin(), latency.end());
    const auto pct = [&](double f) { return latency[static_cast<size_t>(f * (latency.size() - 1))]; };
    std::size_t over_tick = 0;
    for (std::uint64_t v : latency) if (v >= 1000) ++over_tick;

    std::printf("orders=%d accepted=%llu\n", kOrders, (unsigned long long)accepted);
    std::printf("p50_us=%llu p95_us=%llu p99_us=%llu max_us=%llu samples_over_1ms=%zu\n",
                (unsigned long long)pct(0.50), (unsigned long long)pct(0.95),
                (unsigned long long)pct(0.99), (unsigned long long)latency.back(), over_tick);
    return 0;
}
