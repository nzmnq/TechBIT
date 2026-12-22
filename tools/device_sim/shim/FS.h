#pragma once
#include "Arduino.h"

#define FILE_READ "r"
#define FILE_WRITE "w"
#define FILE_APPEND "a"
enum SeekMode { SeekSet = 0 };

class File {
public:
    File() = default;
    explicit File(int h) : h_(h) {}
    explicit operator bool() const { return h_ >= 0; }
    size_t size() const { return g_sim->fsSize(g_sim->ctx, h_); }
    bool seek(uint32_t pos, SeekMode = SeekSet) { return g_sim->fsSeek(g_sim->ctx, h_, pos); }
    size_t position() const { return g_sim->fsPos(g_sim->ctx, h_); }
    size_t read(uint8_t* dst, size_t len) { return g_sim->fsRead(g_sim->ctx, h_, dst, len); }
    size_t write(const uint8_t* src, size_t len) { return g_sim->fsWrite(g_sim->ctx, h_, src, len); }
    size_t print(const char* s) { return write(reinterpret_cast<const uint8_t*>(s), std::strlen(s)); }
    size_t println(const char* s = "") {
        const std::string line = std::string(s) + "\r\n";
        return write(reinterpret_cast<const uint8_t*>(line.data()), line.size());
    }
    int printf(const char* fmt, ...) __attribute__((format(printf, 2, 3))) {
        static char buf[4096];
        va_list ap;
        va_start(ap, fmt);
        const int n = std::vsnprintf(buf, sizeof(buf), fmt, ap);
        va_end(ap);
        if (n <= 0) return n;
        return static_cast<int>(write(reinterpret_cast<const uint8_t*>(buf), std::min<size_t>(static_cast<size_t>(n), sizeof(buf) - 1)));
    }
    void flush() {}
    void close() {
        if (h_ >= 0) g_sim->fsClose(g_sim->ctx, h_);
        h_ = -1;
    }

private:
    int h_ = -1;
};

class SimFs {
public:
    explicit SimFs(int vol) : vol_(vol) {}
    bool exists(const char* p) { return g_sim->fsExists(g_sim->ctx, vol_, p); }
    bool mkdir(const char* p) { return g_sim->fsMkdir(g_sim->ctx, vol_, p); }
    bool remove(const char* p) { return g_sim->fsRemove(g_sim->ctx, vol_, p); }
    File open(const char* p, const char* mode = FILE_READ) { return File(g_sim->fsOpen(g_sim->ctx, vol_, p, mode)); }
    void end() { g_sim->fsUnmount(g_sim->ctx, vol_); }
    uint64_t usedBytes() { return g_sim->fsUsed(g_sim->ctx, vol_); }

protected:
    int vol_;
};
