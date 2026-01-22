#include <iostream>
#include <memory>
#include <string>
#include <vector>
#include <functional>
#include <cmath> 
#include <chrono>
#include <climits>
#include <optional>
#include <coroutine>
#include <future>
#include <gsl/gsl>
#include "llvm/ADT/Twine.h"
#include <map>
#include <bit>


#include "absl/strings/str_join.h"
#include "absl/time/time.h"
#include "absl/strings/str_split.h"

#include <boost/lexical_cast.hpp>
#include <boost/range/algorithm.hpp>

//
// Some of the tests require specific libraries such as: gsl, llvm twine, abseil, boost
// Make sure to link against them when compiling this file or remove the tests that use them.
// 

// ===============================
// Memory Tracking System
// ===============================
struct AllocationSnapshot {
    uint32_t Allocated;
    uint32_t Freed;
};

struct AllocationMetrics {
    uint32_t TotalAllocated = 0;
    uint32_t TotalFreed = 0;

    void Reset() {
        TotalAllocated = 0;
        TotalFreed = 0;
    }

    uint32_t CurrentUsage() const {
        return TotalAllocated - TotalFreed;
    }

    AllocationSnapshot Snapshot() const {
        return { TotalAllocated, TotalFreed };
    }

    void PrintDelta(const std::string& testName, const AllocationSnapshot& before) const {
        uint32_t deltaAlloc = TotalAllocated - before.Allocated;
        uint32_t deltaFree = TotalFreed - before.Freed;
        uint32_t netUsage  = (TotalAllocated - TotalFreed) - (before.Allocated - before.Freed);

        std::cout << "[" << testName << "]\n";
        std::cout << "  Allocated:   " << deltaAlloc << " bytes\n";
        std::cout << "  Freed:       " << deltaFree << " bytes\n";
        std::cout << "  Net usage:   " << netUsage << " bytes\n";
    }
};

static AllocationMetrics s_AllocationMetrics;

// Global new/delete tracking
void* operator new(size_t size) {
    // Allocate extra space to store the size
    void* ptr = malloc(size + sizeof(size_t));
    if (!ptr) throw std::bad_alloc();
    // Store the size at the beginning
    *reinterpret_cast<size_t*>(ptr) = size;
    s_AllocationMetrics.TotalAllocated += static_cast<uint32_t>(size);
    // Return pointer just after the size
    return static_cast<char*>(ptr) + sizeof(size_t);
}

void operator delete(void* memory) noexcept {
    if (!memory) return;
    void* original = static_cast<char*>(memory) - sizeof(size_t);
    size_t size = *reinterpret_cast<size_t*>(original);
    s_AllocationMetrics.TotalFreed += static_cast<uint32_t>(size);
    //std::cout << "Deleted memory of size: " << size << " bytes\n";
    free(original);
}

void* operator new[](size_t size) {
    void* ptr = malloc(size + sizeof(size_t));
    if (!ptr) throw std::bad_alloc();
    *reinterpret_cast<size_t*>(ptr) = size;
    s_AllocationMetrics.TotalAllocated += static_cast<uint32_t>(size);
    return static_cast<char*>(ptr) + sizeof(size_t);
}

void operator delete[](void* memory) noexcept {
    if (!memory) return;
    void* original = static_cast<char*>(memory) - sizeof(size_t);
    size_t size = *reinterpret_cast<size_t*>(original);
    s_AllocationMetrics.TotalFreed += static_cast<uint32_t>(size);
    //std::cout << "Deleted[] memory of size: " << size << " bytes\n";
    free(original);
}


// ===============================
// Test Harness
// ===============================
template <typename Func>
void RunMemoryTest(const std::string& testName, Func&& func, int iterations = 1) {

    auto before = s_AllocationMetrics.Snapshot();
    func();
    s_AllocationMetrics.PrintDelta(testName, before);

    int64_t totalTimeMicroseconds = 0;
    for (int i = 0; i < iterations; ++i) {
        auto start = std::chrono::high_resolution_clock::now();
        func();
        auto end = std::chrono::high_resolution_clock::now();
        totalTimeMicroseconds += std::chrono::duration_cast<std::chrono::microseconds>(end - start).count();
    }
    std::cout << "  Avg time:    " << (totalTimeMicroseconds / iterations) << " μs\n\n";
    
}



// ===============================
// Main Entry Point
// ===============================
int main() {
    s_AllocationMetrics.Reset();


    std::cout << "C++ version: " << __cplusplus << "\n";

    
    std::vector<std::pair<std::string, std::function<void()>>> tests = {

        // Rule: abseil-duration-factory-float
        { "Before: abseil-duration-factory-float", [] {
            absl::Duration d1 = absl::Seconds(10.0);
            absl::Duration d2 = absl::Seconds(static_cast<double>(10));
            [[maybe_unused]] auto total = d1 + d2;
        }},
        { "After: abseil-duration-factory-float", [] {
            absl::Duration d1 = absl::Seconds(10);
            absl::Duration d2 = absl::Seconds(10);
            [[maybe_unused]] auto total = d1 + d2;
        }},

        // Rule: abseil-faster-strsplit-delimiter
        { "Before: abseil-faster-strsplit-delimiter", [] {
            std::string str = "alpha|beta|gamma|delta|epsilon";

            // ❌ Using string literal: triggers less efficient overload
            std::vector<std::string> parts = absl::StrSplit(str, "|"); // allocates
            (void)parts;
            
            // ❌ With ByAnyChar
            std::vector<std::string> parts2 = absl::StrSplit(str, absl::ByAnyChar("|"));
            (void)parts2;

            // ❌ With MaxSplits
            std::vector<std::string> parts3 = absl::StrSplit(str, absl::MaxSplits("|", 2));
            (void)parts3;
        }},
        { "After: abseil-faster-strsplit-delimiter", [] {
            std::string str = "alpha|beta|gamma|delta|epsilon";

            // ✅ Using char overload: more efficient
            std::vector<std::string> parts = absl::StrSplit(str, '|'); // allocates
            (void)parts;

            // ✅ Direct char, replaces ByAnyChar
            std::vector<std::string> parts2 = absl::StrSplit(str, '|');
            (void)parts2;

            // ✅ Char in MaxSplits
            std::vector<std::string> parts3 = absl::StrSplit(str, absl::MaxSplits('|', 2));
            (void)parts3;
        }},

        // Rule: abseil-redundant-strcat-calls
        { "Before: abseil-redundant-strcat-calls", [] {
            std::string bigA(1000, 'A');
            std::string bigB(1000, 'B');
            std::string bigC(1000, 'C');
            std::string bigD(1000, 'D');


            [[maybe_unused]] std::string s = absl::StrCat(
                bigA, absl::StrCat(bigB, absl::StrCat(bigC, bigD))
            );
        }},
        { "After: abseil-redundant-strcat-calls", [] {
            std::string bigA(1000, 'A');
            std::string bigB(1000, 'B');
            std::string bigC(1000, 'C');
            std::string bigD(1000, 'D');

            [[maybe_unused]] std::string s = absl::StrCat(
                bigA, bigB, bigC, bigD
            );
        }},

        // Rule: abseil-str-cat-append
        { "Before: abseil-str-cat-append", [] {
            std::string a(1000, 'X'); // heap allocation
            std::string b(1000, 'Y'); // heap allocation
            a = absl::StrCat(a, b); // ❌ temporary + assignment
        }},
        { "After: abseil-str-cat-append", [] {
            std::string a(1000, 'X'); // heap allocation
            std::string b(1000, 'Y'); // same allocation
            absl::StrAppend(&a, b); // ✅ in-place append
        }},


        // Rule: altera-struct-pack-align
        { "Before: altera-struct-pack-align", [] {
            struct example {
                char a;
                double b;
                char c;
            };
            auto* ptr = new example;
        }},
        { "After: altera-struct-pack-align", [] {
            struct good_example {
                char a;
                double b;
                char c;
            } __attribute__((packed)) __attribute__((aligned(16)));
            auto* ptr = new good_example;
        }},

        // Rule: altera-struct-pack-align
        { "Before: altera-struct-pack-align-2", [] {
            struct example {
                char A;
                int B;
                char C;
                double D;
                char E;
            };
            auto* ptr = new example;
        }},
        { "After: altera-struct-pack-align-2", [] {
            struct good_example {
                char A;
                int B;
                char C;
                double D;
                char E;
            } __attribute__((packed)) __attribute__((aligned(16)));
            auto* ptr = new good_example;
        }},

        // Rule: boost-use-ranges
        { "Before: boost-use-ranges", [] {
            std::vector<int> Items = {1, 2, 3, 4, 5, 0};
            std::vector<int> Items1 = {1, 2, 3};
            std::vector<int> Items2 = {1, 2, 3};

            [[maybe_unused]] auto Iter1 = std::find(Items.begin(), Items.end(), 0);
            [[maybe_unused]] bool AreSame = std::equal(Items1.cbegin(), Items1.cend(),
                                                    std::begin(Items2), std::end(Items2));
        }},
        { "After: boost-use-ranges", [] {
            std::vector<int> Items = {1, 2, 3, 4, 5, 0};
            std::vector<int> Items1 = {1, 2, 3};
            std::vector<int> Items2 = {1, 2, 3};

            [[maybe_unused]] auto Iter1 = boost::range::find(Items, 0);
            [[maybe_unused]] bool AreSame = boost::range::equal(Items1, Items2);
        }},



        // Rule: boost-use-to-string
        { "Before: boost-use-to-string", [] {
            [[maybe_unused]] auto str = boost::lexical_cast<std::string>(42);
            [[maybe_unused]] auto wstr = boost::lexical_cast<std::wstring>(2137LL);
        }},
        { "After: boost-use-to-string", [] {
            [[maybe_unused]] auto str = std::to_string(42);
            [[maybe_unused]] auto wstr = std::to_wstring(2137LL);
        }},

        // Rule: bugprone-bitwise-pointer-cast
        { "Before: bugprone-bitwise-pointer-cast (memcpy pointer bits)", [] {
            int* x = new int(0x3f800000);
            float* y = nullptr;
            std::memcpy(&y, &x, sizeof(x)); // copying pointer bytes (warn)
            delete x; // avoid leak
        }},
        { "After: bugprone-bitwise-pointer-cast (use reinterpret_cast if truly needed)", [] {
            int* x = new int(0x3f800000);
            [[maybe_unused]] float* y = reinterpret_cast<float*>(x); // explicit intent
            // Do not dereference y; ownership still with x.
            delete x; // avoid leak
        }},

        // Rule: bugprone-default-operator-new-on-overaligned-type
        {
            "Before: bugprone-default-operator-new-on-overaligned-type", [] {

                struct alignas(128) Vector1 {
                    char elems[128];
                };

                // ❌ Default new: may return only 16-byte aligned pointer
                auto* ptr = new Vector1;

                // Use it so the compiler doesn't optimize it away
                ptr->elems[0] = 42;

                delete ptr;
            }
        },
        {
            "After: bugprone-default-operator-new-on-overaligned-type", [] {

                struct alignas(128) Vector1 {
                    char elems[128];

                    static void* operator new(std::size_t nbytes) {
                        return ::operator new(nbytes, std::align_val_t{128});
                    }
                    static void operator delete(void* p, std::size_t nbytes) noexcept {
                        ::operator delete(p, nbytes, std::align_val_t{128});
                    }
                };

                // ✅ Custom aligned new: returns 128-byte aligned pointer
                auto* ptr = new Vector1;

                ptr->elems[0] = 42;

                delete ptr;
            }
        },


        // Rule: bugprone-implicit-widening-of-multiplication-result
        { "Before: bugprone-implicit-widening-of-multiplication-result", [] {
            int width = 100;
            int height = 100;
            // ❌ Implicit widening
            [[maybe_unused]] char* buffer = new char[width * height]; // overflow risk
            delete[] buffer;
        }},
        { "After1: bugprone-implicit-widening-of-multiplication-result (making widening explicit)", [] {
            int width = 100;
            int height = 100;
            // ✅ Explicit widening before multiplication
            [[maybe_unused]] char* buffer = new char[static_cast<unsigned long>(width * height)];
            delete[] buffer;
        }},
        { "After2: bugprone-implicit-widening-of-multiplication-result (wider type)", [] {
            int width = 100;
            int height = 100;
            // ✅ Explicit widening before multiplication
            [[maybe_unused]] char* buffer = new char[static_cast<long>(width) * height];
            delete[] buffer;
        }},

        // Rule: bugprone-inaccurate-erase
        { "Before: bugprone-inaccurate-erase", [] {
            std::vector<std::string> xs = {
                "target", "a", "b", "target", "c", "target"
            };

            // ❌ Only erases one occurrence of "target"
            xs.erase(std::remove(xs.begin(), xs.end(), std::string("target")));
        }},
        { "After: bugprone-inaccurate-erase ", [] {
            std::vector<std::string> xs = {
                "target", "a", "b", "target", "c", "target"
            };

            // ✅ Erases all occurrences at the end
            xs.erase(std::remove(xs.begin(), xs.end(), std::string("target")), xs.end());
        }},


        // Rule: bugprone-not-null-terminated-result
        { "Before: bugprone-not-null-terminated-result", [] {
            std::string input = "exampleexampleexample";
            char* buffer = new char[input.size()]; // ❌ no space for null terminator
            memcpy(buffer, input.data(), input.size());
            [[maybe_unused]] char dummy = buffer[0];
            delete[] buffer;
        }},
        { "After: bugprone-not-null-terminated-result", [] {
            std::string input = "exampleexampleexample";
            char* buffer = new char[input.size() + 1]; // ✅ space for null terminator
            strcpy(buffer, input.data());
            [[maybe_unused]] char dummy = buffer[0];
            delete[] buffer;
        }},

        // Rule: bugprone-optional-value-conversion
        { "Before: bugprone-optional-value-conversion", [] {
            std::optional<std::string> opt = std::string(1000, 'X'); // allocate big string

            // ❌ Extract to std::string, then re-wrap into std::optional<std::string>
            std::optional<std::string> copy(opt.value());

            volatile auto sink = copy;
            (void)sink;
        }},
        { "After: bugprone-optional-value-conversion ", [] {
            std::optional<std::string> opt = std::string(1000, 'X'); // allocate big string

            // ✅ Direct copy of the optional
            std::optional<std::string> copy(opt);

            volatile auto sink = copy;
            (void)sink;
        }},


        // Rule: bugprone-shared-ptr-array-mismatch
        { "Before: bugprone-shared-ptr-array-mismatch", [] {
            std::shared_ptr<int> ptr(new int[10000]); // ❌ uses delete instead of delete[]
        }},
        { "After: bugprone-shared-ptr-array-mismatch", [] {
            std::shared_ptr<int[]> ptr(new int[10000]); // ✅ correctly matched shared_ptr<T[]>
        }},


        // Rule: bugprone-string-constructor
        { "Before: bugprone-string-constructor", [] {
            //[[maybe_unused]] std::string a('x', 1000);     // ❌ probably meant 5000 'x' — but gives string of 120 'x'
            [[maybe_unused]] std::string b("test", 200);   // ❌ allocates a long string with garbage past "test"
        }},
        { "After: bugprone-string-constructor", [] {
            //[[maybe_unused]] std::string a(1000, 'x');     // ✅ fill constructor — 5000 'x'
            [[maybe_unused]] std::string b("test", 4);     // ✅ just "test"
        }},

        // Rule: bugprone-string-integer-assignment
        { "Before: bugprone-string-integer-assignment", [] {
            std::string s;
            int x = 5965;

            s = 6;  // ❌ assigns a single char (implicit int->char)
            s = x;  // ❌ implicit int->char again (implementation-defined/truncation)

            volatile size_t sink = s.size();
        }},
        { "After: bugprone-string-integer-assignment", [] {
            std::string s;
            int x = 5965;

            s = '6';                 // ✅ explicit character
            s = std::to_string(x);   // ✅ proper integer-to-string conversion

            volatile size_t sink = s.size();
        }},

        // Rule: bugprone-string-integer-assignment (allocation-focused)
        // We use a very large unsigned value so std::to_string(x) produces ~20 chars,
        // which typically exceeds SSO and forces a heap allocation on most libstdc++/libc++.
        { "Before: bugprone-string-integer-assignment (alloc)", [] {
            std::string s;
            const unsigned long long x = 18446744073709551615ULL; // 20 digits

            for (int i = 0; i < 10000; ++i) {
                s = x;                 // ❌ implicit int->char: keeps only 1 char (likely SSO, no heap)
            }

            // prevent optimization
            volatile size_t sink = s.size();
            (void)sink;
        }},
        { "After: bugprone-string-integer-assignment (alloc)", [] {
            std::string s;
            const unsigned long long x = 18446744073709551615ULL; // 20 digits

            for (int i = 0; i < 10000; ++i) {
                s = std::to_string(x);  // ✅ correct: creates ~20-char string (likely heap allocation)
            }

            volatile size_t sink = s.size();
            (void)sink;
        }},



        // Rule: bugprone-suspicious-memset-usage (Case 1 - char literal '0')
        { "Before: bugprone-suspicious-memset-usage-case1", [] {
            auto ip = std::make_unique<int[]>(5);

            // ❌ Fills memory with ASCII '0' = 48 (0x30)
            std::memset(ip.get(), '0', 1);
        }},
        { "After: bugprone-suspicious-memset-usage-case1", [] {
            auto ip = std::make_unique<int[]>(5);

            // ✅ Fills memory with actual zero bytes
            std::memset(ip.get(), 0, 1);
        }},

        // Rule: bugprone-suspicious-memset-usage (Case 2 - truncated fill value)
        { "Before: bugprone-suspicious-memset-usage-case2", [] {
            auto ip = std::make_unique<int[]>(5);

            // ❌ 0xABCD gets truncated to 0xCD (unsigned char)
            std::memset(ip.get(), 0xABCD, 1);
        }},
        { "After: bugprone-suspicious-memset-usage-case2", [] {
            auto ip = std::make_unique<int[]>(5);

            // ✅ Safe fill value
            std::memset(ip.get(), 0x00, 1);
        }},

        // Rule: bugprone-suspicious-memset-usage (Case 3 - byte count is zero)
        { "Before: bugprone-suspicious-memset-usage-case3", [] {
            auto ip = std::make_unique<int[]>(5);

            // ❌ Likely argument swap: fills 0 bytes with sizeof(int)
            std::memset(ip.get(), sizeof(int), 0);
        }},
        { "After: bugprone-suspicious-memset-usage-case3", [] {
            auto ip = std::make_unique<int[]>(5);

            // ✅ Fills 1 byte with zero
            std::memset(ip.get(), 0, 1);
        }},


        // Rule: bugprone-suspicious-realloc-usage
        { "Before: bugprone-suspicious-realloc-usage", [] {
            void* p = malloc(10000);
            p = realloc(p, 20000); // ❌ if realloc fails, memory is leaked
            free(p); // may free nullptr
        }},
        { "After: bugprone-suspicious-realloc-usage", [] {
            void* p = malloc(10000);
            void* tmp = realloc(p, 20000);
            if (tmp) p = tmp; // ✅ safe
            free(p);
        }},

        // Rule: bugprone-tagged-union-member-count
        { "Before: bugprone-tagged-union-member-count", [] {
            enum Tags {
                Tag1,
                Tag2,
            };

            struct TaggedUnion { // ❌ 3 union members but only 2 tags
                Tags Kind;
                union {
                    int I;
                    float F;
                    char* Str;
                } Data;
            };

            [[maybe_unused]] auto* arr = new TaggedUnion[10000]; // memory layout impact
            delete[] arr;
        }},
        { "After: bugprone-tagged-union-member-count", [] {
            enum Tags {
                Tag1,
                Tag2,
                Tag3,
            };

            struct TaggedUnion { // ✅ 3 tags match 3 union members
                Tags Kind;
                union {
                    int I;
                    float F;
                    char* Str;
                } Data;
            };

            [[maybe_unused]] auto* arr = new TaggedUnion[10000];
            delete[] arr;
        }},

        // Rule: bugprone-unhandled-self-assignment
        { "Before: bugprone-unhandled-self-assignment", [] {
            struct T {
                int* p;

                T(int v = 0) : p(new int(v)) {}
                T(const T& rhs) : p(rhs.p ? new int(*rhs.p) : nullptr) {}
                ~T() { delete p; }

                T& operator=(const T& rhs) { // ❌ no self-assignment check
                    delete p;
                    p = new int(*rhs.p);
                    return *this;
                }
            };

            T a(42);
            a = a; // self-assignment triggers double-delete or bad copy
        }},
        { "After: bugprone-unhandled-self-assignment (self-assignement)", [] {
            struct T {
                int* p;

                T(int v = 0) : p(new int(v)) {}
                T(const T& rhs) : p(rhs.p ? new int(*rhs.p) : nullptr) {}
                ~T() { delete p; }

                T& operator=(const T& rhs) {
                    if (this == &rhs)
                        return *this;
                    delete p;
                    p = new int(*rhs.p);
                    return *this;
                }
            };

            T a(42);
            a = a; // ✅ safe
        }},
        { "After: bugprone-unhandled-self-assignment (copy-and-swap)", [] {
            struct T {
                int* p;

                T(int v = 0) : p(new int(v)) {}
                T(const T& rhs) : p(rhs.p ? new int(*rhs.p) : nullptr) {}
                ~T() { delete p; }

                void swap(T &rhs) {
                    using std::swap;
                    swap(p, rhs.p);
                }

                T& operator=(T rhs) {
                    swap(rhs);
                    return *this;
                }
            };

            T a(42);
            a = a; // ✅ safe
        }},
        { "After: bugprone-unhandled-self-assignment (copy-and-move)", [] {
            struct T {
                int* p;

                T(int v = 0) : p(new int(v)) {}
                T(const T& rhs) : p(rhs.p ? new int(*rhs.p) : nullptr) {}
                ~T() { delete p; }

                 T(T&& rhs) noexcept : p(rhs.p) {
                    rhs.p = nullptr;
                }

                T& operator=(T&& rhs) noexcept {
                    if (this != &rhs) {
                        delete p;
                        p = rhs.p;
                        rhs.p = nullptr;
                    }
                    return *this;
                }

                T& operator=(const T& rhs) {
                    T tmp(rhs); 
                    *this = std::move(tmp);
                    return *this;
                }
            };

            T a(42);
            a = a; // ✅ safe
        }},

        

        // Rule: bugprone-unused-local-non-trivial-variable
        { "Before: bugprone-unused-local-non-trivial-variable", [] {
            std::string s = "this is a large unused string that triggers heap allocation"; // ❌ unused
        }},
        { "After: bugprone-unused-local-non-trivial-variable", [] {
            // ✅ string removed — no allocation
        }},

        // Rule: bugprone-unused-return-value (unique_ptr::release)
        { "Before: bugprone-unused-return-value", [] {
            std::unique_ptr<int> p = std::make_unique<int>(42);
            p.release(); // ❌ leaked pointer — no delete
        }},
        { "After: bugprone-unused-return-value", [] {
            std::unique_ptr<int> p = std::make_unique<int>(42);
            int* raw = p.release(); // ✅ captured
            delete raw;
        }},

        // Rule: cert-oop57-cpp
        { "Before: cert-oop57-cpp", [] {
            struct S {
                std::unique_ptr<int> ptr;
            };

            S a{std::make_unique<int>(42)};
            S b{std::make_unique<int>(99)};

            // ❌ memcpy bypasses smart pointer logic — double delete on destruction
            std::memcpy(&a, &b, sizeof(S));
            // Avoid destructor crash:
            a.ptr.release(); // manually prevent double delete
            b.ptr.release(); // (we've copied the raw bits)
        }},
        { "After: cert-oop57-cpp", [] {
            struct S {
                std::unique_ptr<int> ptr;
            };

            S a{std::make_unique<int>(42)};
            S b{std::make_unique<int>(99)};

            // ✅ safe move
            a = std::move(b);
        }},

        // Rule: cppcoreguidelines-avoid-capturing-lambda-coroutines
        { "Before: cppcoreguidelines-avoid-capturing-lambda-coroutines", [] {
            struct TrivialCoroutine {
                struct promise_type {
                    TrivialCoroutine get_return_object() { return {}; }
                    std::suspend_always initial_suspend() { return {}; }
                    std::suspend_always final_suspend() noexcept { return {}; }
                    void return_void() {}
                    void unhandled_exception() {}
                };
            };

            std::shared_ptr<int> resource = std::make_shared<int>(42);

            auto coroutine_lambda = [&resource]() -> TrivialCoroutine {
                co_await std::suspend_always{};
                *resource += 1; // ❌ may access freed memory
                co_return;
            };

            {
                auto c = coroutine_lambda(); // closure destroyed here
            }

            // ❌ resume coroutine (hypothetically) after `resource` is destroyed
        }},
        { "After: cppcoreguidelines-avoid-capturing-lambda-coroutines", [] {
            struct TrivialCoroutine {
                struct promise_type {
                    TrivialCoroutine get_return_object() { return {}; }
                    std::suspend_always initial_suspend() { return {}; }
                    std::suspend_always final_suspend() noexcept { return {}; }
                    void return_void() {}
                    void unhandled_exception() {}
                };
            };

            std::shared_ptr<int> resource = std::make_shared<int>(42);

            auto coroutine_lambda = [](std::shared_ptr<int> res) -> TrivialCoroutine {
                co_await std::suspend_always{};
                *res += 1;  // ✅ safe
                co_return;
            };

            {
                auto c = coroutine_lambda(resource); // lifetime managed by shared_ptr
            }

        }},

        { "Before: cppcoreguidelines-avoid-const-or-ref-data-members", [] {
            struct Bad {
                const std::string s;
                Bad(std::string val) : s(std::move(val)) {}
            };

            std::vector<Bad> vec;
            for (int i = 0; i < 1000; ++i)
                vec.emplace_back("hello"); // always copy-constructs, never assigns
        }},
        { "After: cppcoreguidelines-avoid-const-or-ref-data-members", [] {
            struct Good {
                std::string s;
                Good(std::string val) : s(std::move(val)) {}
            };

            std::vector<Good> vec;
            for (int i = 0; i < 1000; ++i)
                vec.emplace_back("hello"); // can reuse storage more freely
        }},




        // Rule: cppcoreguidelines-init-variables
        { "Before: cppcoreguidelines-init-variables", [] {
                int* arr;
                double* values;
                int size;

                size = 10;
                arr = new int[size];
                values = new double[size];
        }},
        { "After: cppcoreguidelines-init-variables", [] {
                int* arr = nullptr;
                double* values = nullptr;
                int size = 0;

                size = 10;
                arr = new int[size];
                values = new double[size];
        }},

        // Rule: cppcoreguidelines-no-malloc
        { "Before: cppcoreguidelines-no-malloc", [] {
            char* some_string = (char*) malloc(sizeof(char) * 20); // ❌ manual allocation
            some_string[0] = 'H';  // prevent optimization
            free(some_string);     // manual deallocation
        }},
        { "After: cppcoreguidelines-no-malloc", [] {
            std::vector<char> some_string(20);  // ✅ RAII-managed memory
            some_string[0] = 'H';               
        }},

        // Rule: cppcoreguidelines-owning-memory
        { "Before: cppcoreguidelines-owning-memory", [] {
            int* p = new int(42);  // ❌ ownership not declared
            *p += 1;
            delete p;
        }},
        { "After: cppcoreguidelines-owning-memory", [] {
            gsl::owner<int*> p = new int(42);  // ✅ explicitly owned
            *p += 1;
            delete p;
        }},



        // Rule: cppcoreguidelines-prefer-member-initializer
        { "Before: cppcoreguidelines-prefer-member-initializer", [] {
            struct C {
                std::string s;
                C() {
                    s = "hello hello hello"; // ❌ assignment after default init
                }
            };
            C c;
        }},
        { "After: cppcoreguidelines-prefer-member-initializer", [] {
            struct C {
                std::string s;
                C() : s("hello hello hello") {} // ✅ direct init, skips redundant work
            };
            C c;
        }},


        // Rule: cppcoreguidelines-pro-type-member-init
        { "Before: cppcoreguidelines-pro-type-member-init", [] {
            struct A {
                int x; // ❌ uninitialized
                A() {} // UB if x is used
            };

            A a;
            int y = a.x; // potentially garbage
        }},
        { "After: cppcoreguidelines-pro-type-member-init", [] {
            struct A {
                int x{}; // ✅ value-initialized
                A() {}   // safe to read a.x
            };

            A a;
            int y = a.x;
        }},

        // Rule: cppcoreguidelines-pro-type-member-init
        {
            "Before: cppcoreguidelines-pro-type-member-init (2)", [] {

                struct PositiveFieldBeforeConstructor {
                    int F;                          // ❌ uninitialized
                    PositiveFieldBeforeConstructor() {}
                };

                // Allocate on heap so memory harness captures it
                auto* ptr = new PositiveFieldBeforeConstructor();

                // Touch the field to mimic real use
                int value = ptr->F;                 // may read garbage

                delete ptr;
            }
        },
        {
            "After: cppcoreguidelines-pro-type-member-init (2)", [] {

                struct PositiveFieldBeforeConstructor {
                    int F{};                        // ✅ value-initialized
                    PositiveFieldBeforeConstructor() {}
                };

                // Allocate on heap so memory harness captures it
                auto* ptr = new PositiveFieldBeforeConstructor();

                // Safe read — deterministic value
                int value = ptr->F;

                delete ptr;
            }
        },


        // Rule: cppcoreguidelines-rvalue-reference-param-not-moved
        { "Before: cppcoreguidelines-rvalue-reference-param-not-moved", [] {
            auto logic = [](std::string&& input) {
                std::string copy(input); // forgot to std::move
            };

            logic(std::string(10000, 'x')); // large string to trigger heap
        }},
        { "After: cppcoreguidelines-rvalue-reference-param-not-moved", [] {
            auto logic = [](std::string&& input) {
                std::string copy(std::move(input)); // correctly moved
            };

            logic(std::string(10000, 'x'));
        }},

        // Rule: cppcoreguidelines-slicing
        { "Before: cppcoreguidelines-slicing", [] {
            struct B {
                std::string a = "hello hello hello";
                virtual std::string f() const { return a; }
            };

            struct D : B {
                std::string b = "hello hello hello";
                std::string f() const override { return a + b; }
            };

            auto use = [](B b) { [[maybe_unused]] std::string x = b.f(); };  // ❌ slicing

            D d;
            use(d); // copies and slices
        }},
        { "After: cppcoreguidelines-slicing", [] {
            struct B {
                std::string a = "hello hello hello";
                virtual std::string f() const { return a; }
            };

            struct D : B {
                std::string b = "hello hello hello";
                std::string f() const override { return a + b; }
            };

            auto use = [](const B& b) { [[maybe_unused]] std::string x = b.f(); };  // ✅ reference — no slicing

            D d;
            use(d); // retains polymorphism
        }},


        // Rule: cppcoreguidelines-special-member-functions
        { "Before: cppcoreguidelines-special-member-functions", [] {
            struct Leaky {
                char* data;
                Leaky() {
                    data = new char[5000];  // ✅ allocation
                }
                ~Leaky() {}  // ❌ manually defined — but no move/copy constructor/assignments
            };

            Leaky a;
        }},
        { "After: cppcoreguidelines-special-member-functions", [] {
            struct Safe {
                char* data;

                Safe() {
                    data = new char[5000];
                }
                Safe(const Safe&) = delete;
                Safe &operator=(const Safe &) = delete;
                Safe(Safe &&) = delete;
                Safe &operator=(Safe &&) = delete;
                ~Safe() {
                    delete[] data;  // ✅ clean-up
                }
            };

            Safe a;
        }},

        

        // Rule: cppcoreguidelines-virtual-class-destructor
        { "Before: cppcoreguidelines-virtual-class-destructor", [] {
            struct Foo {
                virtual void f() {}
            protected:
                virtual ~Foo() {} 
            };

            class Bar {
                virtual void f() {}
            public:
                ~Bar() {} 
            };


            Foo* foo = new Foo();

            Bar* bar = new Bar();
        }},
        { "After: cppcoreguidelines-virtual-class-destructor", [] {
            struct Foo {
                virtual void f() {}
            protected:
                ~Foo() {} 
            };

            class Bar {
                virtual void f() {}
            public:
                virtual ~Bar() {} 
            };

            Foo* foo = new Foo();
            Bar* bar = new Bar();


        }},

        // Rule: fuchsia-statically-constructed-objects
        {
            "Before: fuchsia-statically-constructed-objects", [] {

                class ClassWithCtor {
                public:
                    ClassWithCtor(int Val) : Val(Val) {}
                private:
                    int Val;
                };

                // ❌ Static object with non-constexpr constructor
                // This is what the checker warns about.
                static ClassWithCtor G2(123);

                // Nothing to allocate — just force the function to run
                (void)G2;
            }
        },
        {
            "After: fuchsia-statically-constructed-objects", [] {

                class ClassWithCtor {
                public:
                    constexpr ClassWithCtor(int Val) : Val(Val) {}   // forced constexpr
                private:
                    int Val;
                };

                // ✅ Allowed: constexpr constructor → statically initialized
                static ClassWithCtor G2(123);

                (void)G2;
            }
        },


        // Rule: google-runtime-int
        { "Before: google-runtime-int", [] {
            struct Bad {
                short s = 1;
                long l = 42; //Windows: 32-bit, Linux: 64-bit
                long long ll = 100;

            };

            auto* p = new Bad();
            delete p;
        }},

        { "After: google-runtime-int", [] {
            struct Good {
                int16_t s = 1;
                int64_t l = 42;
                int64_t ll = 100;

            };

            auto* p = new Good();
            delete p;
        }},

        // Rule: hicpp-ignored-remove-result
        { "Before: hicpp-ignored-remove-result", [] {
            std::vector<int> vec = {1, 2, 3, 2, 4, 2};
            std::remove(vec.begin(), vec.end(), 2); // ❌ ignored result
        }},

        { "After: hicpp-ignored-remove-result", [] {
            std::vector<int> vec = {1, 2, 3, 2, 4, 2};
            auto new_end = std::remove(vec.begin(), vec.end(), 2); // ✅ use return value
            vec.erase(new_end, vec.end()); // ✅ properly erase
        }},


        // Rule: llvm-twine-local
        { "Before: llvm-twine-local", [] {
            // ❌ Dangerous: Twine refers to temporaries
            static llvm::Twine badTwine = llvm::Twine("Hello hello hello") + "World world world";
            std::string output = badTwine.str();  // May lead to undefined behavior
            [[maybe_unused]] size_t len = output.length();  // Force evaluation
        }},

        { "After: llvm-twine-local", [] {
            // ✅ Safe: use .str() immediately to create a stable string
            static std::string goodString = (llvm::Twine("Hello hello hello ") + "World world world").str();
            std::string output = goodString;
            [[maybe_unused]] size_t len = output.length();  // Force evaluation
        }},

        // Rule: misc-const-correctness (simple int value)
        {  "Before: misc-const-correctness", [] {
        
            struct MyClass {
                void const_qualified_method() const {
                    // does nothing, but must be const-qualified for the check
                }
            };
            std::string potential_const_string = "hello hello hello";       // Before transformation
            std::string copy_of_value = potential_const_string;

            MyClass could_be_const;       // Before transformation
            could_be_const.const_qualified_method();


            std::string &reference_value = potential_const_string;       // Before transformation
            std::string another_copy = reference_value;

            std::string *pointer_variable = &potential_const_string; // Before transformation
            std::string last_copy = *pointer_variable;
        }},
        { "After: misc-const-correctness", [] {
            struct MyClass {
                void const_qualified_method() const {
                    // does nothing, but must be const-qualified for the check
                }
            };
            std::string const potential_const_string = "hello hello hello"; // After transformation
            std::string copy_of_value = potential_const_string;

            MyClass const could_be_const; // After transformation
            could_be_const.const_qualified_method();

            std::string const& reference_value = potential_const_string; // After transformation
            std::string another_copy = reference_value;

            std::string const*const pointer_variable = &potential_const_string; // After transformation, both pointer itself and pointee are supported.
            std::string last_copy = *pointer_variable;
        }},



        { "Before: misc-throw-by-value-catch-by-reference", [] {
            struct Big {
                std::unique_ptr<int[]> data;
                Big() : data(new int[1000]) {}
                Big(const Big& other) : data(new int[1000]) {
                    std::copy(other.data.get(), other.data.get() + 1000, data.get());
                }
            };
            try {
                throw Big(); // thrown by value
            } catch (Big b) { // ❌ caught by value — copy
                volatile int x = b.data[0];
            }
        }},
        { "After: misc-throw-by-value-catch-by-reference", [] {
            struct Big {
                std::unique_ptr<int[]> data;
                Big() : data(new int[1000]) {}
                Big(const Big& other) : data(new int[1000]) {
                    std::copy(other.data.get(), other.data.get() + 1000, data.get());
                }
            };
            try {
                throw Big(); // thrown by value
            } catch (Big& b) { // ✅ caught by ref — no copy
                volatile int x = b.data[0];
            }
        }},


        // Rule: misc-uniqueptr-reset-release
        { "Before: misc-uniqueptr-reset-release", [] {
            std::unique_ptr<int> x;
            std::unique_ptr<int> y(new int(42));
            x.reset(y.release()); // ❌ inefficient form
            volatile int val = *x;
        }},

        { "After: misc-uniqueptr-reset-release", [] {
            std::unique_ptr<int> x;
            std::unique_ptr<int> y(new int(42));
            x = std::move(y); // ✅ idiomatic and efficient
            volatile int val = *x;
        }},

        { "Before: modernize-avoid-c-arrays", [] {
            int arr[3] = {1, 2, 3};       // ❌ C-style array
            volatile int sum = 0;
            for (int i = 0; i < 3; ++i)
                sum += arr[i];
        }},

        { "After: modernize-avoid-c-arrays", [] {
            std::array<int, 3> arr = {1, 2, 3};  // ✅ std::array
            volatile int sum = 0;
            for (int i = 0; i < 3; ++i)
                sum += arr[i];
        }},

        // Rule: modernize-make-shared
        { "Before: modernize-make-shared", [] {
            struct MyPair {
                int a, b;
                MyPair(int a, int b) : a(a), b(b) {}
            };

            auto my_ptr = std::shared_ptr<MyPair>(new MyPair(1, 2));
        }},
        { "After: modernize-make-shared", [] {
            struct MyPair {
                int a, b;
                MyPair(int a, int b) : a(a), b(b) {}
            };

            auto my_ptr = std::make_shared<MyPair>(1, 2);
        }},

        // Rule: modernize-make-unique
        { "Before: modernize-make-unique (ctor + new)", [] {
            struct MyPair {
                int a, b;
                MyPair(int a, int b) : a(a), b(b) {}
            };

            auto my_ptr = std::unique_ptr<MyPair>(new MyPair(1, 2));
        }},
        { "After: modernize-make-unique (ctor + new)", [] {
            struct MyPair {
                int a, b;
                MyPair(int a, int b) : a(a), b(b) {}
            };

            auto my_ptr = std::make_unique<MyPair>(1, 2);
        }},

        { "Before: modernize-make-unique (reset + new)", [] {
            struct MyPair { int a, b; MyPair(int a, int b) : a(a), b(b) {} };
            std::unique_ptr<MyPair> my_ptr;
            my_ptr.reset(new MyPair(1, 2));
        }},
        { "After: modernize-make-unique (reset + new)", [] {
            struct MyPair { int a, b; MyPair(int a, int b) : a(a), b(b) {} };
            std::unique_ptr<MyPair> my_ptr;
            my_ptr = std::make_unique<MyPair>(1, 2);
        }},


        
        // Rule: modernize-min-max-use-initializer-list
        { "Before: modernize-min-max-use-initializer-list", [] {
            std::vector<int> v1(10000, 1);
            std::vector<int> v2(10000, 2);
            std::vector<int> v3(10000, 3);

            // ❌ Nested std::max: only 2 copies total
            auto x = std::max(std::max(v1, v2), v3);
        }},
        { "After: modernize-min-max-use-initializer-list", [] {
            std::vector<int> v1(10000, 1);
            std::vector<int> v2(10000, 2);
            std::vector<int> v3(10000, 3);

            // ❌ Initializer list causes ALL 3 vectors to be copied
            auto x = std::max({v1, v2, v3});
        }},
        { "Fixed for Performance Considerations: modernize-min-max-use-initializer-list with std::ref", [] {
            std::vector<int> v1(10000, 1);
            std::vector<int> v2(10000, 2);
            std::vector<int> v3(10000, 3);

            // ✅ Use std::ref to avoid copies
            auto x = std::max({std::ref(v1), std::ref(v2), std::ref(v3)},
                            [](const auto& a, const auto& b) {
                                return a.get() < b.get();
                            }).get();

        }},

        // Rule: modernize-pass-by-value
        { "Before: modernize-pass-by-value", [] {
            struct Widget {
                std::string name;
                Widget(const std::string& n) : name(n) {}
            };

            std::string s = "BenchmarkBenchmark";
            Widget w(s);            // copy
            Widget w2("TemporaryTemporary"); // copy, though could be moved
        }},
        { "After: modernize-pass-by-value", [] {
            struct Widget {
                std::string name;
                Widget(std::string n) : name(std::move(n)) {}
            };

            std::string s = "BenchmarkBenchmark";
            Widget w(s);            // copy
            Widget w2("TemporaryTemporary"); // move
        }},

        // Rule: modernize-replace-auto-ptr
        { "Before: modernize-replace-auto-ptr", [] {
            std::auto_ptr<int> a(new int(42));
            std::auto_ptr<int> b;
            b = a;
            // Simulate transfer of ownership
            if (b.get()) *b = *b + 1;
        }},
        { "After: modernize-replace-auto-ptr", [] {
            std::unique_ptr<int> a(new int(42));
            std::unique_ptr<int> b;
            b = std::move(a); // explicit move
            if (b.get()) *b = *b + 1;
        }},

                // Rule: modernize-replace-disallow-copy-and-assign-macro
        { "Before: modernize-replace-disallow-copy-and-assign-macro", [] {
            #define DISALLOW_COPY_AND_ASSIGN(Type) \
                Type(const Type&) = delete;        \
                Type& operator=(const Type&) = delete;

            class Foo {
            private:
                DISALLOW_COPY_AND_ASSIGN(Foo)
            public:
                Foo() { new int[10000]; } // allocate memory to track
            };

            Foo a;
        }},
        { "After: modernize-replace-disallow-copy-and-assign-macro", [] {
            class Foo {
            private:
                Foo(const Foo&) = delete;
                Foo& operator=(const Foo&) = delete;
            public:
                Foo() { new int[10000]; } // same allocation
            };

            Foo a;
        }},

        // Rule: modernize-return-braced-init-list
        { "Before: modernize-return-braced-init-list", [] {
            struct Baz {
                Baz() { new int[10000]; } // trigger memory allocation
            };

            struct Foo {
                Foo(Baz) {}
            };

            auto bar = []() -> Foo {
                Baz baz;
                return Foo(baz); // ❌ explicit constructor call
            };

            Foo f = bar();
        }},
        { "After: modernize-return-braced-init-list", [] {
            struct Baz {
                Baz() { new int[10000]; } // trigger memory allocation
            };

            struct Foo {
                Foo(Baz) {}
            };

            auto bar = []() -> Foo {
                Baz baz;
                return {baz}; // ✅ braced-init list
            };

            Foo f = bar();
        }},


        // Rule: modernize-shrink-to-fit
        { "Before: modernize-shrink-to-fit", [] {
            std::vector<int> data;
            data.reserve(100000);
            for (int i = 0; i < 50000; ++i)
                data.push_back(i);

            // Remove half the elements, now we have excess capacity
            data.resize(25000);

            // ❌ Copy-and-swap trick (expensive and causes double allocation)
            std::vector<int>(data).swap(data);
        }},
        { "After: modernize-shrink-to-fit", [] {
            std::vector<int> data;
            data.reserve(100000);
            for (int i = 0; i < 50000; ++i)
                data.push_back(i);

            // Remove half the elements
            data.resize(25000);

            // ✅ Modern shrink call
            data.shrink_to_fit();
        }},

        // Rule: modernize-use-bool-literals
        { "Before: modernize-use-bool-literals", [] {
            // ❌ Uses integer literals to represent booleans
            bool p = 1;
            bool f = static_cast<bool>(0);
            bool x = p ? 1 : 0;

            // Prevent optimization
            if (p || f || x) {
                new int;
            }
        }},
        { "After: modernize-use-bool-literals", [] {
            // ✅ Uses proper boolean literals
            bool p = true;
            bool f = false;
            bool x = p ? true : false;

            // Prevent optimization
            if (p || f || x) {
                new int;
            }
        }},



        // Rule: modernize-use-default-member-init
        { "Before: modernize-use-default-member-init", [] {
            struct A {
                A() : i(5), j(10.0) {}
                A(int i_) : i(i_), j(10.0) {}
                int i;
                double j;
            };

            new A;

        }},
        { "After: modernize-use-default-member-init", [] {
            struct A {
                A() {}
                A(int i_) : i(i_) {}
                int i{5};
                double j{10.0};
            };

            new A;

        }},

        // Rule: modernize-use-emplace
        { "Before: modernize-use-emplace", [] {
            struct MyClass {
                int a, b;
                MyClass(int a, int b) : a(a), b(b) {}
            };

            std::vector<MyClass> v;
            v.push_back(MyClass(21, 37));  // ❌ Unnecessary temporary
            v.push_back(MyClass(42, 99));
            v.push_back(MyClass(10, 20));

            std::vector<std::pair<int, int>> w;
            w.push_back(std::pair<int, int>(21, 37));  // ❌ Avoidable copy
            w.push_back(std::make_pair(10, 30));
            w.push_back(std::make_pair(99, 88));
        }},
        { "After: modernize-use-emplace", [] {
            struct MyClass {
                int a, b;
                MyClass(int a, int b) : a(a), b(b) {}
            };

            std::vector<MyClass> v;
            v.emplace_back(21, 37);  // ✅ Constructs in-place
            v.emplace_back(42, 99);
            v.emplace_back(10, 20);

            std::vector<std::pair<int, int>> w;
            w.emplace_back(21, 37);  // ✅ No intermediate pair
            w.emplace_back(10, 30);
            w.emplace_back(99, 88);
        }},

        // Rule: performance-enum-size
        { "Before: performance-enum-size", [] {
            enum Color {
                RED = -1,
                GREEN = 0,
                BLUE = 1
            };

            std::optional<Color> color_opt = GREEN;

            auto ptr = std::make_unique<std::optional<Color>>(color_opt);
        }},
        { "After: performance-enum-size", [] {
            enum Color : std::int8_t {
                RED = -1,
                GREEN = 0,
                BLUE = 1
            };

            std::optional<Color> color_opt = GREEN;

            auto ptr = std::make_unique<std::optional<Color>>(color_opt);
        }},



        // Rule: performance-for-range-copy
        { "Before: performance-for-range-copy", [] {
            std::vector<std::string> words(1000, std::string(1000, 'x')); // heap alloc

            for (auto word : words) { // ❌ copies each std::string (expensive)
                [[maybe_unused]] size_t len = word.size();
            }
        }},
        { "After: performance-for-range-copy", [] {
            std::vector<std::string> words(1000, std::string(1000, 'x')); // heap alloc

            for (const auto& word : words) { // ✅ avoids copy
                [[maybe_unused]] size_t len = word.size();
            }
        }},


        // Rule: performance-implicit-conversion-in-loop
        { "Before: performance-implicit-conversion-in-loop", [] {
            std::map<int, std::vector<std::string>> my_map;
            my_map[1] = {"a", "b", "c"};
            my_map[2] = {"d", "e"};

            // ❌ Implicit conversion from pair<const int, vector<string>> to pair<int, vector<string>> -> deep copy
            for (const std::pair<int, std::vector<std::string>>& p : my_map) {
                std::string combined;
                for (const auto& s : p.second)
                    combined += s;
            }
        }},
        { "After: performance-implicit-conversion-in-loop", [] {
            std::map<int, std::vector<std::string>> my_map;
            my_map[1] = {"a", "b", "c"};
            my_map[2] = {"d", "e"};

            // ✅ Avoid conversion by letting the compiler deduce the correct type
            for (const auto& p : my_map) {
                std::string combined;
                for (const auto& s : p.second)
                    combined += s;
            }
        }},

        // Rule: performance-inefficient-string-concatenation
        { "Before: performance-inefficient-string-concatenation", [] {
            std::string a("Foo"), b("Baz");
            for (int i = 0; i < 100; ++i) {
                a = a + "Bar" + b;  // ❌ inefficient: multiple temporary allocations and copies
            }
        }},
        { "After: performance-inefficient-string-concatenation", [] {
            std::string a("Foo"), b("Baz");
            for (int i = 0; i < 100; ++i) {
                a.append("Bar").append(b);  // ✅ efficient: in-place appending, avoids temporaries
            }
        }},

        // Rule: performance-inefficient-vector-operation
        { "Before: performance-inefficient-vector-operation", [] {
            std::vector<int> v;
            for (int i = 0; i < 10000; ++i) {
                v.push_back(i);  // ❌ may reallocate multiple times
            }
        }},
        { "After: performance-inefficient-vector-operation", [] {
            std::vector<int> v;
            v.reserve(10000);     // ✅ preallocate memory
            for (int i = 0; i < 10000; ++i) {
                v.push_back(i);   // avoids repeated reallocation
            }
        }},

        // Rule: performance-move-const-arg
        { "Before: performance-move-const-arg", [] {
            const std::string s1 = "HelloHelloHello";
            std::string s2 = std::move(s1);  // ❌ no move will happen (const)

            int x = 42;
            int y = std::move(x);            // ❌ trivially copyable, move is useless

            std::string s3 = "WorldWorldWorld";
            const std::string& ref = std::move(s3);  // ❌ move to const ref has no effect
        }},
        { "After: performance-move-const-arg", [] {
            const std::string s1 = "HelloHelloHello";
            std::string s2 = s1;             // ✅ copy (same behavior as before)

            int x = 42;
            int y = x;                       // ✅ regular copy

            std::string s3 = "WorldWorldWorld";
            const std::string& ref = s3;     // ✅ regular reference
        }},


        // Rule: performance-move-constructor-init (cert-oop11-cpp)
        { "Before: performance-move-constructor-init", [] {
            struct Data {
                std::vector<std::string> vec;
                Data(std::vector<std::string> v) : vec(std::move(v)) {}
                Data(Data&& other) : vec(other.vec) {}  // ❌ copy constructor used instead of move
            };

            std::vector<std::string> largeVec(10000, "abcdefgh");
            Data d1(std::move(largeVec));
            Data d2(std::move(d1));  // triggers copy instead of move
        }},
        { "After: performance-move-constructor-init", [] {
            struct Data {
                std::vector<std::string> vec;
                Data(std::vector<std::string> v) : vec(std::move(v)) {}
                Data(Data&& other) : vec(std::move(other.vec)) {}  // ✅ move constructor used
            };

            std::vector<std::string> largeVec(10000, "abcdefgh");
            Data d1(std::move(largeVec));
            Data d2(std::move(d1));  // moves efficiently
        }},

        // Rule: performance-no-automatic-move
        {
            "Before: performance-no-automatic-move", [] {

                struct Wrapper {
                    Wrapper(const std::vector<int>& v) : data(v) {}
                    Wrapper(std::vector<int>&& v) : data(std::move(v)) {}
                    std::vector<int> data;
                };

                auto create_before = []() -> Wrapper {
                    const std::vector<int> v(1000, 42);
                    return v;  // ✔ WARNING: const prevents automatic move
                };

                auto out = create_before();
                (void)out;
            }
        },
        {
            "After: performance-no-automatic-move", [] {

                struct Wrapper {
                    Wrapper(const std::vector<int>& v) : data(v) {}
                    Wrapper(std::vector<int>&& v) : data(std::move(v)) {}
                    std::vector<int> data;
                };

                auto create_after = []() -> Wrapper {
                    std::vector<int> v(1000, 42);
                    return v;  // ✔ will use Wrapper(Obj&&)
                };

                auto out = create_after();
                (void)out;
            }
        },




        // Rule: performance-unnecessary-copy-initialization
        { "Before: performance-unnecessary-copy-initialization", [] {
            struct Foo {
                const std::string& name() const {
                    static std::string n(10000, 'x'); // heap allocation once
                    return n;
                }
            };

            Foo foo;

            std::string UnnecessaryCopy1 = foo.name(); // ❌ copied unnecessarily
            [[maybe_unused]] auto a = UnnecessaryCopy1.find("bar");

            std::string UnnecessaryCopy2 = UnnecessaryCopy1; // ❌ another copy
            [[maybe_unused]] auto b = UnnecessaryCopy2.find("bar");
        }},
        { "After: performance-unnecessary-copy-initialization", [] {
            struct Foo {
                const std::string& name() const {
                    static std::string n(10000, 'x'); // same allocation
                    return n;
                }
            };

            Foo foo;

            const std::string& s1 = foo.name(); // ✅ no copy
            [[maybe_unused]] auto a = s1.find("bar");

            const std::string& s2 = s1;         // ✅ still no copy
            [[maybe_unused]] auto b = s2.find("bar");
        }},

        // Rule: performance-unnecessary-value-param
        { "Before: performance-unnecessary-value-param", [] {
            struct ExpensiveToCopy {
                std::vector<int> data;
                ExpensiveToCopy() : data(10000, 42) {}
                void ConstMethod() const {}
            };

            auto f = [](const std::string value) {
                [[maybe_unused]] auto len = value.find("bar");
            };

            auto g = [](ExpensiveToCopy value) {
                value.ConstMethod();
                ExpensiveToCopy copy(value); // ❌ copy again
            };

            std::string s(10000, 'x');
            ExpensiveToCopy obj;

            f(s); // ❌ copies string
            g(obj); // ❌ copies twice
        }},
        { "After: performance-unnecessary-value-param", [] {
            struct ExpensiveToCopy {
                std::vector<int> data;
                ExpensiveToCopy() : data(10000, 42) {}
                void ConstMethod() const {}
            };

            auto f = [](const std::string& value) {
                [[maybe_unused]] auto len = value.find("bar");
            };

            auto g = [](const ExpensiveToCopy& value) {
                value.ConstMethod();
                ExpensiveToCopy copy(value); // ✅ one copy remains, parameter not copied
            };

            std::string s(10000, 'x');
            ExpensiveToCopy obj;

            f(s); // ✅ no copy
            g(obj); // ✅ only 1 copy
        }},



        // Rule: readability-uniqueptr-delete-release
        { "Before: readability-uniqueptr-delete-release", [] {
            std::unique_ptr<int> ptr(new int[10000]); // heap allocation
            delete[] ptr.release(); // manual deletion
        }},
        { "After: readability-uniqueptr-delete-release", [] {
            std::unique_ptr<int> ptr(new int[10000]); // heap allocation
            ptr = nullptr; // lets unique_ptr handle deallocation
        }},






        // Add more Clang-Tidy test cases below 👇
        // { "Before: XXX", [] { /* your test */ }},
        // { "After:  XXX", [] { /* your test */ }},
    };
    

    for (const auto& [name, test] : tests) {
        RunMemoryTest(name, test);
    }

    return 0;
}
