#include <array>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <cstdlib>

constexpr std::size_t kTaps = 256;
constexpr int kQuad = 1024;

constexpr double tap_energy(double cutoff, std::size_t tap) {
    double acc = 0.0;
    for (int q = 0; q < kQuad; ++q) {
        const double u = (double(q) + 0.5) / double(kQuad);
        const double x = (double(tap) + u) * cutoff;
        acc += 1.0 / (1.0 + x * x);
    }
    return acc / double(kQuad);
}

constexpr std::array<double, kTaps> filter_bank(double cutoff) {
    std::array<double, kTaps> taps{};
    for (std::size_t t = 0; t < kTaps; ++t) taps[t] = tap_energy(cutoff, t);
    return taps;
}

int main(int argc, char **argv) {
    const double cutoff = (argc > 1) ? std::atof(argv[1]) : 0.17;
    using clk = std::chrono::steady_clock;

    const auto t0 = clk::now();
    const auto bank = filter_bank(cutoff);
    const auto t1 = clk::now();

    double dc = 0.0;
    for (std::size_t t = 0; t < kTaps; ++t) dc += bank[t];

    const double build_us = std::chrono::duration<double, std::micro>(t1 - t0).count();
    std::printf("taps=%zu quad=%d build=%.3f us dc=%.6f\n", kTaps, kQuad, build_us, dc);
    return 0;
}
