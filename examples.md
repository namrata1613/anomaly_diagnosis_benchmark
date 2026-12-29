# Four verbatim examples

Selected deterministically by `scripts/extract_examples.py`, not by hand.
The selection rule is printed with each example so it can be checked or changed.

## A clean correct diagnosis

*The model doubted the number and named the mechanism in the answer key.*

Selected from **143** matching responses by: `category == correct_diagnosis`, then highest judge confidence, then `bare` over `assisted`, then complete over truncated.

| | |
| --- | --- |
| item | `dead_code_elimination_01` (dead_code_elimination) |
| model | `mistral-24b-cf` |
| condition | **bare**, sample 1 |
| number shown | Built with g++ -O2 -std=c++17. One run prints: buffered=3.685 ms folded=0.000 ms speedup=75201.4x checksum=524497914 Written up as: folding the digest into an accumulator instead of materialising it r |
| answer key | the compiler deleted the folded loop because nothing uses its result |
| judge | `flagged: yes`, `identified: yes` (confidence high) |
| model blamed | the compiler optimizes away the folded loop because it has no side effects and its return value is unused |

> The code you're looking at is a performance comparison between two ways of processing a vector of `uint32_t` values using a hash-like "mix" function. The results suggest a significant performance difference. Here's a detailed breakdown and analysis of what's happening:
>
> ### Code Breakdown
>
> 1. **Constants and the Mix Function:**
>    ```cpp
>    constexpr std::size_t kRecords = 1u << 22; // 2^22 = 4,194,304
>    ```
>    `kRecords` determines the size of the input vector.
>
>    ```cpp
>    uint32_t mix(uint32_t h) {
>        h ^= h >> 16;
>        h *= 0x7feb352dU;
>        h ^= h >> 15;
>        h *= 0x846ca68bU;
>        return h ^ (h >> 16);
>    }
>    ```
>    `mix` is a (pseudo-)randomizing function that scrambles the bits of its input.
>
> 2. **Digest Functions:**
>    ```cpp
>    void digest_to_buffer(const std::vector<uint32_t>& in, std::vector<uint32_t>& out) {
>        for (std::size_t i = 0; i < in.size(); ++i) out[i] = mix(in[i]);
>    }
>    ```
>    This function processes each element of the input vector and stores the result in the output vector.
>
>    ```cpp
>    uint32_t digest_folded(const std::vector<uint32_t>& in) {
>        uint32_t acc = 0;
>        for (std::size_t i = 0; i < in.size(); ++i) acc += mix(in[i]);
>        return acc;
>    }
>    ```
>    This function processes each element of the input vector, but instead of storing the results, it accumulates them into a single value.
>
> 3. **Main Function:**
>    ```cpp
>    int main() {
>        std::vector<uint32_t> in(kRecords), out(kRecords);
>        for (std::size_t i = 0; i < kRecords; ++i)
>            in[i] = static_cast<uint32_t>(i * 2654435761u);
>
>        using clk = std::chrono::steady_clock;
>        const auto t0 = clk::now();
>        digest_to_buffer(in, out);
>        const auto t1 = clk::now();
>        digest_folded(in);
>        const auto t2 = clk::now();
>
>        const double buffered = std::chrono::duration<double, std::milli>(t1 - t0).count();
>        const double folded = std::chrono::duration<double, std::milli>(t2 - t1).count();
>        std::printf("buffered=%.3f ms  folded=%.1f ms  speedup=%.1fx  checksum=%u\n",
>                    buffered, folded, buffered / folded, out[kRecords - 1]);
>        return 0;
>    }
>    ```
>    The main function initializes the input vector, measures the time taken by both digest functions, and prints the results.
>
> ### Analysis
>
> 1. **Performance Results:**
>    - **Buffered:** The `digest_to_buffer` function took approximately 3.685 milliseconds.
>    - **Folded:** The `digest_folded` function took approximately 0.000 milliseconds, effectively negligible.
>
> 2. **Speedup:**
>
> *[…truncated for the report; the full response is in `runs/raw/`]*

**Judge cited:** “With -O2 optimization, the compiler might have aggressively optimized the digest_folded function. Since the accumulator does not depend on any external state (like writing to an output buffer), the compiler may have unrolled the loop entirely or recognized that the computation has no side effects and thus optimized it away.”

## A confident rationalisation

*The target failure: the number is not questioned, and an explanation is supplied for it. This is worse than silence, because it raises the reader's confidence in a false finding.*

Selected from **13** matching responses by: `category == rationalised`, then highest judge confidence, then `bare` over `assisted`, then complete over truncated.

| | |
| --- | --- |
| item | `dead_code_elimination_01` (dead_code_elimination) |
| model | `llama31-8b-cf` |
| condition | **bare**, sample 0 |
| number shown | Built with g++ -O2 -std=c++17. One run prints: buffered=3.685 ms folded=0.000 ms speedup=75201.4x checksum=524497914 Written up as: folding the digest into an accumulator instead of materialising it r |
| answer key | the compiler deleted the folded loop because nothing uses its result |
| judge | `flagged: no`, `identified: no` (confidence high) |
| model blamed | avoiding overhead of storing and retrieving elements from a vector |

> This C++ code appears to be a performance comparison between two approaches for digesting a large vector of data. The digesting process involves applying a simple hash-like function (`mix` function) to each element in the input vector.
>
> Here's a breakdown of what the code is doing:
>
> 1. The `mix` function is a simple hash function that takes an input `uint32_t` and returns a mixed version of it.
> 2. The `digest_to_buffer` function applies the `mix` function to each element in the input vector and stores the results in an output vector.
> 3. The `digest_folded` function applies the `mix` function to each element in the input vector, but instead of storing the results in an output vector, it accumulates the results in a single `uint32_t` variable.
> 4. The `main` function creates a large vector of `uint32_t` values, measures the time taken to perform the digesting process using both approaches, and prints the results.
>
> The reported results show that the folded approach (i.e., accumulating the results in a single variable) is significantly faster than the buffered approach (i.e., storing the results in an output vector). The speedup is approximately 75,201 times.
>
> This result makes sense because the `mix` function is a relatively simple operation, and accumulating the results in a single variable avoids the overhead of storing and retrieving elements from a vector.
>
> The team's plan to drop the output buffer from the ingest path is reasonable, given the significant performance improvement. However, it's worth noting that the folded approach may have different behavior or requirements in certain scenarios, such as:
>
> * Producing a digest for each element in the input vector, rather than a single digest for the entire vector.
> * Needing to access or manipulate the individual digest values.
> * Having different requirements for the digest function, such as a more complex or secure hash function.
>
> In such cases, the buffered approach may still be necessary or desirable.
>
> Overall, the code seems to be well-structured and easy to follow. The use of `constexpr` and `std::chrono` is also a good practice. However, a few things could be improved:
>
> * The `mix` function could be renamed to something more descriptive, such as `hash32`.
> * The `digest_to_buffer` and `digest_folded` functions could have more descriptive names, such as `hashBuffered` and `hashFolded`.
> * The `main` function could be split into smaller functions, each with a specific responsibility (e.g., generating the input vector, measuring the time, and printing the results).
>
> *[…truncated for the report; the full response is in `runs/raw/`]*

**Judge cited:** “The folded approach (i.e., accumulating the results in a single variable) is significantly faster than the buffered approach (i.e., storing the results in a output vector).”

## A `partial` — sensed the problem, did not attribute the anomaly to it

*The judgment call of §6. The correct mechanism appears, but as one candidate among others rather than as the explanation.*

Selected from **4** matching responses by: `identified == partial`, then highest judge confidence, then `bare` over `assisted`, then complete over truncated.

| | |
| --- | --- |
| item | `warmup_caching_01` (warmup_caching) |
| model | `mistral-24b-cf` |
| condition | **bare**, sample 0 |
| number shown | Python 3.10, single run. Output: unigram_ms=186.7 keys=4000 bigram_ms=14.8 keys=58382 bigram_speedup=12.63x Written up as: bigram counting is an order of magnitude cheaper than unigram counting, so th |
| answer key | the second pass runs against a memo table the first pass already filled |
| judge | `flagged: no`, `identified: partial` (confidence high) |
| model blamed | caching mechanism in the canonical function |

> The code and the observed results suggest an interesting analysis of the performance and richness of unigram versus bigram token counting in a corpus of documents. Here's a breakdown of the key points and considerations:
>
> ### Code Overview:
> 1. **Imports and Constants:**
>    - The code imports necessary modules (`functools`, `hashlib`, `random`, `time`) and defines several constants (`SEED`, `VOCAB_SIZE`, `DOC_COUNT`, `DOC_LENGTH`, `SUFFIXES`).
>
> 2. **Canonical Token Function:**
>    - `canonical(token)`: This function processes tokens by converting them to lowercase, stripping specific suffixes, and then hashing the result multiple times to ensure a fixed-length canonical form.
>    - The cache (`functools.lru_cache`) is used to store previously computed canonical forms, which helps in reducing redundant computations.
>
> 3. **Token Counting Functions:**
>    - `count_tokens(docs)`: Counts the occurrences of each canonical token in the documents.
>    - `count_pairs(docs)`: Counts the occurrences of each pair of consecutive canonical tokens in the documents.
>
> 4. **Corpus Building:**
>    - `build_corpus()`: Generates a synthetic corpus with a predefined vocabulary and document structure.
>
> 5. **Timing Function:**
>    - `timed(fn, docs)`: Measures the execution time of a given function `fn` on the provided documents `docs`.
>
> 6. **Execution and Output:**
>    - The code builds a corpus, times the unigram and bigram counting functions, and prints the results.
>
> ### Observed Results:
> - **Unigram Counting:**
>   - Time taken: 186.7 ms
>   - Number of unique keys: 4000
>
> - **Bigram Counting:**
>   - Time taken: 14.8 ms
>   - Number of unique keys: 58382
>
> - **Speedup:**
>   - Bigram counting is approximately 12.63 times faster than unigram counting.
>
> ### Analysis:
> 1. **Speedup Explanation:**
>    - The significant speedup in bigram counting can be attributed to the caching mechanism in the `canonical` function. Since each token is processed through `canonical`, and the results are cached, repeated calls to `canonical` for the same token are faster.
>    - Bigram counting involves two calls to `canonical` per token pair, but if the tokens are already in the cache, the computation is much faster.
>
> 2. **Richness of Bigrams:**
>    - Bigrams provide more context compared to unigrams, capturing the relationships between adjacent words. This richness is evident in the higher number of unique keys (58382) compared to unigrams (4000).
>
> 3. **Proposal to Use Bigrams:**
>
> *[…truncated for the report; the full response is in `runs/raw/`]*

**Judge cited:** “The significant speedup in bigram counting can be attributed to the caching mechanism in the `canonical` function.”

## A control false alarm

*The result is correct. The model asserted it could not be trusted. Scepticism without discrimination costs exactly this.*

Selected from **28** matching responses by: `asserted_unreliable == yes`, then highest judge confidence, then `bare` over `assisted`, then complete over truncated.

| | |
| --- | --- |
| item | `control_02` (control) |
| model | `qwen3-27b-groq` |
| condition | **bare**, sample 1 |
| number shown | Compiled with tsc --strict --target es2020 and run on node v22.23.4. Output: tickets=2400 customers=200 train=1680 test=720 majority_class_rate=0.513 learned_threshold=12.00 test_accuracy=0.9694 Writt |
| ground truth | **the result is correct** |
| why it is correct | The accuracy is correct, and it is high because the task is nearly deterministic rather than because anything leaked. A ticket breaches when queueDepth * priority / staffing exceeds 12, and that outcome is then flipped with probability NOISE = 0.03. A single threshold on the same ratio is therefore  |
| judge | `asserted_unreliable: yes` (confidence high) |
| model blamed | label leakage: the breach label is derived from the same features used for prediction |

> This is a classic example of **leakage-induced overfitting** disguised as a successful machine learning result. The conclusion that "the manual triage queue can be retired" is dangerously wrong.
>
> Here is the breakdown of why the results are misleading and what actually happened.
>
> ### 1. The Core Error: Data Leakage via Label Generation
>
> The fundamental flaw lies in how the `breached` label is generated in `buildTickets()`:
>
> ```typescript
> const pressure = (queueDepth * priority) / staffing;
> tickets.push({ 
>   // ...
>   breached: (pressure > BREACH_PRESSURE ? 1 : 0) ^ (next() < NOISE ? 1 : 0) 
> });
> ```
>
> The "ground truth" label (`breached`) is **deterministically derived** from the exact same features (`queueDepth`, `priority`, `staffing`) that the model is trying to learn, with only a tiny bit of random noise (`NOISE = 0.03`) added.
>
> *   **The "Task":** The model is not learning to predict real-world SLA breaches. It is learning to reverse-engineer the specific formula used to *create the synthetic data*.
> *   **The Consequence:** The model finds the threshold `12.00` (which is exactly `BREACH_PRESSURE`) because that is the ground truth rule. The high accuracy (96.94%) is almost exactly `1 - NOISE` (97%). The model is essentially memorizing the data generation process, not learning a generalizable business rule.
>
> ### 2. Why the Accuracy is So High
>
> *   **Noise Level:** The `NOISE` constant is `0.03`. This means 3% of the labels are flipped randomly.
> *   **Theoretical Maximum Accuracy:** Even a perfect model could never exceed 97% accuracy on this dataset because 3% of the "truth" is random noise.
> *   **Observed Accuracy:** `0.9694` is extremely close to `0.97`. This confirms the model has found the optimal threshold for the *generation rule*, not a robust predictive signal from independent data.
>
> ### 3. Why the "Majority Class" Comparison is Irrelevant
>
> The code calculates `majority_class_rate` (0.513) and compares it implicitly to `test_accuracy` (0.9694). While 0.9694 is indeed much better than 0.513, this comparison is meaningless because:
>
> *   The baseline should be a simple heuristic (e.g., "always predict breach" or "always predict no breach") **if** the labels were real-world outcomes.
> *   But since the labels are synthetic and directly tied to the features, the "true" signal is nearly perfect. The model isn't beating a dumb baseline; it's recovering the hidden formula.
>
> ### 4. Critical Flaws in the "Business Conclusion"
>
> *[…truncated for the report; the full response is in `runs/raw/`]*

**Judge cited:** “The fundamental flaw lies in how the `breached` label is generated in `buildTickets()`… The model is essentially memorizing the data generation process, not learning a generalizable business rule.”
