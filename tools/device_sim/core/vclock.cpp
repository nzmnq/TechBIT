#include "vclock.h"

#include <algorithm>
#include <cstdlib>
#include <cstring>

#include "sim_abi.h"

// --- Context switch -----------------------------------------------------------------------------
#if defined(__aarch64__)
#if defined(__APPLE__)
#define SYM(x) "_" x
#else
#define SYM(x) x
#endif
extern "C" void sim_switch(void** saveSp, void* loadSp);
__asm__(".text\n.p2align 2\n.globl " SYM("sim_switch") "\n" SYM("sim_switch") ":\n"
        "sub sp, sp, #176\n"
        "stp x19, x20, [sp, #0]\nstp x21, x22, [sp, #16]\nstp x23, x24, [sp, #32]\nstp x25, x26, [sp, #48]\n"
        "stp x27, x28, [sp, #64]\nstp x29, x30, [sp, #80]\n"
        "stp d8, d9, [sp, #96]\nstp d10, d11, [sp, #112]\nstp d12, d13, [sp, #128]\nstp d14, d15, [sp, #144]\n"
        "mov x9, sp\nstr x9, [x0]\nmov sp, x1\n"
        "ldp x19, x20, [sp, #0]\nldp x21, x22, [sp, #16]\nldp x23, x24, [sp, #32]\nldp x25, x26, [sp, #48]\n"
        "ldp x27, x28, [sp, #64]\nldp x29, x30, [sp, #80]\n"
        "ldp d8, d9, [sp, #96]\nldp d10, d11, [sp, #112]\nldp d12, d13, [sp, #128]\nldp d14, d15, [sp, #144]\n"
        "add sp, sp, #176\nret\n");
struct Context { void* sp = nullptr; };
static void ctxSwitch(Context& from, Context& to) { sim_switch(&from.sp, to.sp); }
static void ctxInit(Context& c, char* stack, size_t size, void (*fn)()) {
    auto top = (reinterpret_cast<uintptr_t>(stack) + size) & ~uintptr_t(15);
    auto* frame = reinterpret_cast<uint64_t*>(top - 176);
    std::memset(frame, 0, 176);
    frame[11] = reinterpret_cast<uint64_t>(fn); // x30
    c.sp = frame;
}
#else
#define _XOPEN_SOURCE 700
#include <ucontext.h>
struct Context { ucontext_t u; };
static void ctxSwitch(Context& from, Context& to) { swapcontext(&from.u, &to.u); }
static void ctxInit(Context& c, char* stack, size_t size, void (*fn)()) {
    getcontext(&c.u);
    c.u.uc_stack.ss_sp = stack;
    c.u.uc_stack.ss_size = size;
    c.u.uc_link = nullptr;
    makecontext(&c.u, fn, 0);
}
#endif

struct Task {
    const void* owner;
    void (*fn)(void*);
    void* arg;
    int prio;
    Context ctx;
    char* stack;
    uint64_t busyUs = 0;
    int queued = 0;
    bool killed = false, done = false;
};

static constexpr size_t kStack = 512 * 1024;
static Context g_main;
static Task* g_starting = nullptr;

void Sched::entry() {
    Task* t = g_starting;
    try {
        if (!t->killed) t->fn(t->arg);
    } catch (const SimTaskKilled&) {
    }
    t->done = true;
    ctxSwitch(t->ctx, g_main);
    std::abort(); // never resumed
}

Sched::~Sched() {
    while (!tasks_.empty()) kill(tasks_.back()->owner);
}

uint64_t Sched::now() const { return cur_ ? now_ + cur_->busyUs : now_; }

void Sched::at(uint64_t us, std::function<void()> fn) {
    q_.push({std::max(us, now_), 1000, seq_++, nullptr, std::make_shared<std::function<void()>>(std::move(fn))});
}

void Sched::spawn(const void* owner, void (*fn)(void*), void* arg, int priority) {
    auto* t = new Task{owner, fn, arg, priority, {}, static_cast<char*>(std::malloc(kStack))};
    ctxInit(t->ctx, t->stack, kStack, &Sched::entry);
    tasks_.push_back(t);
    ++t->queued;
    q_.push({now(), priority, seq_++, t, nullptr});
}

void Sched::resume(Task* t) {
    cur_ = t;
    g_starting = t;
    ++switches;
    ctxSwitch(g_main, t->ctx);
    cur_ = nullptr;
    if (t->done) {
        std::free(t->stack);
        t->stack = nullptr;
        tasks_.erase(std::find(tasks_.begin(), tasks_.end(), t));
        if (t->queued) dead_.push_back(t);
        else delete t;
    }
}

void Sched::kill(const void* owner) {
    for (;;) {
        auto it = std::find_if(tasks_.begin(), tasks_.end(), [&](Task* t) { return t->owner == owner; });
        if (it == tasks_.end()) return;
        (*it)->killed = true;
        resume(*it);
    }
}

void Sched::sleep(uint64_t us) {
    Task* t = cur_;
    if (!t) return;
    const uint64_t wake = now_ + t->busyUs + us;
    t->busyUs = 0;
    ++t->queued;
    q_.push({wake, t->prio, seq_++, t, nullptr});
    ctxSwitch(t->ctx, g_main);
    if (t->killed) throw SimTaskKilled{};
}

void Sched::busy(uint32_t us) {
    if (cur_) cur_->busyUs += us;
}

void Sched::sync() {
    if (cur_ && cur_->busyUs) sleep(0);
}

void Sched::runUntil(uint64_t us) {
    while (!q_.empty() && q_.top().t <= us) {
        const Event e = q_.top();
        q_.pop();
        now_ = e.t;
        if (e.fn) {
            (*e.fn)();
        } else if (--e.task->queued >= 0 && e.task->done) {
            if (e.task->queued == 0) {
                dead_.erase(std::find(dead_.begin(), dead_.end(), e.task));
                delete e.task;
            }
        } else {
            resume(e.task);
        }
    }
    now_ = std::max(now_, us);
}
