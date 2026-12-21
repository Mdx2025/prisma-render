#pragma once
#include <charconv>
#include <locale>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace atelier {
// Some libc++ versions provide integer from_chars and floating to_chars
// without a floating from_chars overload. Keep the CLI locale-independent.
template <class T> static T number(std::string_view s, T low, T high) {
  T n{};
  bool parsed;
  if constexpr (requires { std::from_chars(s.data(), s.data() + s.size(), n); }) {
    auto [p, ec] = std::from_chars(s.data(), s.data() + s.size(), n);
    parsed = ec == std::errc{} && p == s.data() + s.size();
  } else {
    std::istringstream input{std::string(s)};
    input.imbue(std::locale::classic());
    input >> std::noskipws >> n;
    parsed = !s.empty() && s.front() != '+' && input && input.eof();
  }
  if (!parsed || !(n >= low && n <= high))
    throw std::invalid_argument("out of range: " + std::string(s));
  return n;
}
} // namespace atelier
