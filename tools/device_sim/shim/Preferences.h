#pragma once
#include "Arduino.h"

class Preferences {
public:
    bool begin(const char* ns, bool = false) {
        ns_ = std::string(ns) + "/";
        return true;
    }
    void end() {}
    void clear() { g_sim->nvsClear(g_sim->ctx, ns_.c_str()); }
    bool remove(const char* k) {
        g_sim->nvsDel(g_sim->ctx, key(k).c_str());
        return true;
    }
    size_t getBytesLength(const char* k) {
        const int n = g_sim->nvsGet(g_sim->ctx, key(k).c_str(), nullptr, 0);
        return n < 0 ? 0 : static_cast<size_t>(n);
    }
    size_t getBytes(const char* k, void* out, size_t cap) {
        const int n = g_sim->nvsGet(g_sim->ctx, key(k).c_str(), out, cap);
        return n < 0 ? 0 : static_cast<size_t>(n);
    }
    size_t putBytes(const char* k, const void* data, size_t len) {
        g_sim->nvsSet(g_sim->ctx, key(k).c_str(), data, len);
        return len;
    }
    String getString(const char* k, const char* def = "") {
        const size_t n = getBytesLength(k);
        if (n == 0) return String(def);
        std::string s(n, '\0');
        getBytes(k, &s[0], n);
        return String(s);
    }
    size_t putString(const char* k, const char* v) { return putBytes(k, v, std::strlen(v)); }
    uint8_t getUChar(const char* k, uint8_t d = 0) { return get(k, d); }
    uint16_t getUShort(const char* k, uint16_t d = 0) { return get(k, d); }
    uint32_t getUInt(const char* k, uint32_t d = 0) { return get(k, d); }
    float getFloat(const char* k, float d = 0) { return get(k, d); }
    bool getBool(const char* k, bool d = false) { return get<uint8_t>(k, d ? 1 : 0) != 0; }
    size_t putUChar(const char* k, uint8_t v) { return putBytes(k, &v, sizeof(v)); }
    size_t putUShort(const char* k, uint16_t v) { return putBytes(k, &v, sizeof(v)); }
    size_t putUInt(const char* k, uint32_t v) { return putBytes(k, &v, sizeof(v)); }
    size_t putFloat(const char* k, float v) { return putBytes(k, &v, sizeof(v)); }
    size_t putBool(const char* k, bool v) { return putUChar(k, v ? 1 : 0); }

private:
    std::string key(const char* k) const { return ns_ + k; }
    template <typename T>
    T get(const char* k, T def) {
        T v{};
        return getBytes(k, &v, sizeof(v)) == sizeof(v) ? v : def;
    }
    std::string ns_;
};
