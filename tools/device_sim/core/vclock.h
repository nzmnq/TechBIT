// Virtual clock. Every firmware task of every device is a coroutine; exactly one runs at a time and
// time jumps from one wake-up to the next, so a run is repeatable and can go faster than real time.
#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <queue>
#include <string>
#include <vector>

struct Task;

class Sched {
public:
    ~Sched();
    uint64_t now() const; // the running task's own clock, or the global one between tasks
    uint64_t global() const { return now_; }

    void at(uint64_t us, std::function<void()> fn);
    void after(uint64_t us, std::function<void()> fn) { at(now_ + us, std::move(fn)); }

    void spawn(const void* owner, void (*fn)(void*), void* arg, int priority);
    void kill(const void* owner); // unwinds and frees all tasks of a device; call between tasks only
    void sleep(uint64_t us);      // called by a task; throws SimTaskKilled if its device died meanwhile
    void busy(uint32_t us);
    void sync();                  // lets everything up to the task's own clock happen first
    bool inTask() const { return cur_ != nullptr; }

    void runUntil(uint64_t us);
    uint64_t switches = 0;

private:
    struct Event {
        uint64_t t;
        int prio;
        uint64_t seq;
        Task* task;
        std::shared_ptr<std::function<void()>> fn;
        bool operator<(const Event& o) const { return t != o.t ? t > o.t : prio != o.prio ? prio < o.prio : seq > o.seq; }
    };
    void resume(Task* t);
    static void entry();

    uint64_t now_ = 0, seq_ = 0;
    Task* cur_ = nullptr;
    std::priority_queue<Event> q_;
    std::vector<Task*> tasks_;
    std::vector<Task*> dead_; // still referenced by queued events
};
