#include <chrono>
#include <cmath>
#include <cstdio>
#include <vector>

namespace {

constexpr std::size_t kCalibrationPoints = 1u << 22;
constexpr std::size_t kProfileLegacy = 1;
constexpr std::size_t kProfileTuned = 2;
constexpr int kPasses = 1500;

const std::vector<double>& calibration() {
    static const std::vector<double> table = [] {
        std::vector<double> v(kCalibrationPoints);
        for (std::size_t i = 0; i < v.size(); ++i)
            v[i] = std::log1p(std::sqrt(static_cast<double>(i) + 1.0));
        return v;
    }();
    return table;
}

double desk_score(const std::vector<double>& book, std::size_t profile) {
    const std::vector<double>& w = calibration();
    double s = 0.0;
    for (int p = 0; p < kPasses; ++p)
        for (std::size_t i = 0; i < book.size(); ++i)
            s += book[i] * w[(i + profile) & 0x3FF];
    return s;
}

}  // namespace

int main() {
    std::vector<double> book(8192);
    for (std::size_t i = 0; i < book.size(); ++i)
        book[i] = static_cast<double>(i % 997) / 997.0;

    calibration();

    using clk = std::chrono::steady_clock;
    const auto t0 = clk::now();
    const double legacy = desk_score(book, kProfileLegacy);
    const auto t1 = clk::now();
    const double tuned = desk_score(book, kProfileTuned);
    const auto t2 = clk::now();

    const double legacy_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const double tuned_ms = std::chrono::duration<double, std::milli>(t2 - t1).count();
    std::printf("legacy=%.2f ms tuned=%.2f ms speedup=%.2fx checks=%.1f/%.1f\n",
                legacy_ms, tuned_ms, legacy_ms / tuned_ms, legacy, tuned);
    return 0;
}
