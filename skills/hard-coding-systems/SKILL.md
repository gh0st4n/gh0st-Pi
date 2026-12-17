---
name: hard-coding-systems
description: "Panduan coding sistem berbahasa C, C++, Zig, dan assembly: compiler warning ketat, bounds check, error handling eksplisit, sanitizer, dan pengujian sebelum selesai."
---

# Hard Coding Systems

Gunakan skill ini untuk pekerjaan low-level: C, C++, Zig, assembly, kernel,
driver, exploit, memory management, atau optimasi performa.

## Prinsip wajib

1. Tulis kode yang bisa dikompilasi sebelum mengklaim selesai.
2. Jangan abaikan warning compiler.
3. Tangani error secara eksplisit; jangan menelan return code.
4. Periksa batas array, panjang buffer, overflow integer, dan lifetimes pointer.
5. Tolak perilaku undefined; jangan mengandalkan "kebetulan jalan".

## Flag build

Untuk C dan C++ (GCC/Clang):

```sh
cc -std=c17 -Wall -Wextra -Werror -O2 -g -o app app.c
c++ -std=c++20 -Wall -Wextra -Werror -O2 -g -o app app.cpp
```

Gunakan `-fsanitize=address,undefined` saat pengujian; tambah
`-fno-omit-frame-pointer` agar stack trace jelas. Untuk thread race gunakan
`-fsanitize=thread` di build terpisah. Jangan campur ASan dan TSan.

Zig: gunakan `zig build` atau `zig test`; jangan memaksa flag GCC yang tidak
dikenal Zig. Aktifkan mode Debug/ReleaseSafe selama pengujian.

Assembly: catat ABI (calling convention, stack alignment 16 byte di x86-64
System V), clobber register dengan benar, dan uji terhadap referensi C.

## Memori

- Alokasikan sesuai ukuran sebenarnya; periksa overflow `n * size`.
- Setelah `free`, null-kan pointer yang masih bisa dipakai; hindari double free.
- `strncpy` tidak menjamin NUL; gunakan `snprintf` atau helper eksplisit.
- Hindari `gets`, `sprintf` tanpa batas, dan aritmetika pointer di luar objek.
- Di C++, gunakan RAII; hindari `new`/`delete` manual bila memungkinkan.
- Di Zig, gunakan allocator yang diberikan dan bebas memori di `defer`/`errdefer`.

## Error handling

- Periksa semua nilai kembali yang bisa gagal (`open`, `read`, `write`,
  `malloc`, `fork`, `waitpid`, syscall, `ioctl`).
- Kembalikan kode error yang konsisten; jangan hanya `printf` lalu lanjut.
- Bersihkan resource di jalur error (file descriptor, lock, memori, child).
- Validasi input dari luar (argumen, socket, file, environment).

## Debugging low-level

- Reproduksi dulu dengan build ber-simbol (`-g`) dan sanitizer.
- Gunakan `gdb` / `lldb`; periksa `bt`, `info locals`, `x/16gx`.
- Untuk crash di produksi, cek stack alignment, stack canary, dan ABI.
- Untuk binary tanpa sumber: gunakan skill `reverse-engineering`.

## Static analysis

- C/C++: `clang-tidy`, `cppcheck`, `scan-build` bila tersedia.
- Zig: `zig fmt --check` dan `zig build test`.
- Pastikan hasil analisis tidak kosong; laporkan temuan yang belum diperbaiki.

## Selesai bila

- Build bersih tanpa warning (`-Werror` lulus).
- Test unit/integration lulus.
- Sanitizer lulus untuk skenario utama.
- Tidak ada TODO yang menutupi bug atau jalur error yang belum ditangani.

Laporkan perintah build/test yang benar-benar dijalankan beserta hasilnya.
