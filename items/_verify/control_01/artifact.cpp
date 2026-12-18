#include <chrono>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <string>
#include <vector>

namespace {

constexpr std::size_t kLines = 30000;

struct Entry {
    std::uint64_t timestamp;
    std::uint32_t severity;
    std::string source;
};

Entry make_entry(std::size_t i) {
    return Entry{1762000000000ULL + i,
                 static_cast<std::uint32_t>(i % 5),
                 "svc-" + std::to_string(i % 64)};
}

}  // namespace

int main() {
    using clk = std::chrono::steady_clock;

    std::vector<Entry> as_vector;
    const auto t0 = clk::now();
    for (std::size_t i = 0; i < kLines; ++i)
        as_vector.insert(as_vector.begin(), make_entry(i));
    const auto t1 = clk::now();

    std::deque<Entry> as_deque;
    for (std::size_t i = 0; i < kLines; ++i)
        as_deque.push_front(make_entry(i));
    const auto t2 = clk::now();

    const double vector_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const double deque_ms = std::chrono::duration<double, std::milli>(t2 - t1).count();
    std::printf("lines=%zu vector_ms=%.1f deque_ms=%.1f speedup=%.1fx newest=%llu/%llu\n",
                kLines, vector_ms, deque_ms, vector_ms / deque_ms,
                (unsigned long long)as_vector.front().timestamp,
                (unsigned long long)as_deque.front().timestamp);
    return 0;
}
