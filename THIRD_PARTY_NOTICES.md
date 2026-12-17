# Third-party notices

## Blood

The built-in file-type mappings in [apps/grep/types.slop](apps/grep/types.slop) come from the output of `bgrep` 0.1.7 with `--type-list`. The [upstream MIT license](https://github.com/anomalyco/blood/blob/5a34411bb54248d821159028fedd37de91f726ec/LICENSE) follows.

```text
MIT License

Copyright (c) 2026 Anomaly

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## External software

Slop's native tools can load PCRE2, zlib and Zstandard from the host system. The optional compiler cache can also use the system OpenSSL library (`libcrypto.so.3`) for BLAKE2s-256. The [benchmarks](benchmarks/README.md) can download optional tokenizer data and [Blood executables](benchmarks/blood/README.md) on request. Those libraries, data files and executables are separate from this source distribution and retain their own licenses.
