// SPDX-License-Identifier: GPL-3.0-or-later
// Run from receiver-test with c++ -std=c++17 tests/gesture.cpp -o /tmp/drag-test && /tmp/drag-test
// Only the CE APIs and the mapping are replaced. Inspect the real shared::touch ring.
#ifdef TEST_ARM
// The ARM runner stops on the first error and reports the source line.
extern "C" void *memset(void *dst,int fill,unsigned n) {
    auto *d=static_cast<unsigned char*>(dst);
    for(unsigned i=0;i<n;i++) d[i]=(unsigned char)fill;
    return dst;
}
extern "C" void *memcpy(void *dst,const void *src,unsigned n) {
    auto *d=static_cast<unsigned char*>(dst);
    auto *s=static_cast<const unsigned char*>(src);
    for(unsigned i=0;i<n;i++) d[i]=s[i];
    return dst;
}
[[noreturn]] static void failure(unsigned line) {
    *(volatile unsigned*)0x7000000=line;
    __builtin_trap();
}
#define abort() failure(__LINE__)
#define CHECK(test) do { if(!(test)) failure(__LINE__); } while(0)
#else
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#endif

#define TEST
using HANDLE = void *;
using DWORD = unsigned;
static const HANDLE INVALID_HANDLE_VALUE = nullptr;
enum { GENERIC_READ, GENERIC_WRITE, FILE_SHARE_READ=1, FILE_SHARE_WRITE=2,
       OPEN_EXISTING, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL };
static void wsprintfW(...) { abort(); }
static HANDLE CreateFileW(...) { abort(); }
static bool ReadFile(...) { abort(); }
static bool WriteFile(...) { abort(); }
static void CloseHandle(...) { abort(); }
static unsigned clockMs;
static unsigned GetTickCount() { return clockMs; }

#include "../vendor/src/shared.h"
#include "../receiver.h"

static shared::Area memory;
static bool shared::open() { area=&memory; return true; }
using namespace trial;
#ifndef TEST_ARM
#define CHECK(test) do { if(!(test)) { fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#test); exit(1); } } while(0)
#endif

struct Rig {
    Gesture gesture;
    Feed feed;
    Port port;
    U drawn=17;
    check::Status &s=memory.status;

    explicit Rig(U start=10000) {
        memset(&memory,0,sizeof memory);
        shared::open();
        shared::clear();
        clockMs=start;
        s.run=start-5000; s.ms=5000; s.session=9;
        s.magic=check::Magic; s.step=check::StepLive; s.now=s.live=s.events=1;
        s.main=30; s.mainWidth=748; s.mainHeight=856;
    }
    Snapshot readFeed(bool front=true, bool decoder=true) {
        auto snap=sample(clockMs,front,decoder);
        feed.update(snap,clockMs,drawn);
        return snap;
    }
    Snapshot frame(U elapsed) {
        clockMs+=elapsed;
        s.ms=clockMs-s.run;
        ++s.main; ++drawn;
        return readFeed();
    }
    void tick(U elapsed, int action=0) {
        auto snap=frame(elapsed);
        gesture.process(clockMs,snap.state,action,port);
    }
    void ready() {
        tick(0,Arm);  CHECK(gesture.phase==Waiting);
        tick(20,Arm); CHECK(gesture.phase==Waiting);
        tick(20,Arm); CHECK(gesture.phase==Ready);
    }
    void arm() {
        ready();
        tick(0,Arm);
        CHECK(gesture.phase==Countdown && gesture.seconds(clockMs)==2);
    }
    void down() {
        arm();
        for(int i=0;i<20;i++) tick(100);
        CHECK(gesture.phase==Dragging && gesture.down && memory.fingers==1);
    }
    void terminal(Phase phase, U count) {
        CHECK(gesture.phase==phase && !gesture.down && !gesture.busy());
        for(int i=0;i<40;i++) tick(100);
        gesture.cancel(port); tick(0,Stop); tick(0,Arm);
        CHECK(memory.fingers==count && gesture.phase==phase);
        tick(0,Reset);
        CHECK(gesture.phase==Ready && !gesture.moves && memory.fingers==count);
    }
};

static U packed(U x,U flags) { return x | (428u<<10) | (flags<<20); }

// Check every tick against an independent schedule, including the time before
// down and after up. The 20 ms GUI timer services a 50 ms minimum at 60 ms.
static void trajectory(U start,U tickMs,U spacing) {
    Rig r(start);
    const U initial=~8u; // wrap both the 64-slot ring and the producer count
    memory.fingers=initial;
    r.arm();
    U armed=clockMs, count=0;
    for(U t=tickMs;t<=3400;t+=tickMs) {
        r.tick(tickMs);
        CHECK(clockMs-armed==t);
        CHECK(r.gesture.seconds(clockMs)==(t<1000 ? 2 : t<2000 ? 1 : 0));
        if(count<22 && t==2000+count*spacing) {
            const U x=254+12*(count<20 ? count : 20);
            const U flags=count==0 ? 1 : count==21 ? 0 : 3;
            CHECK(memory.finger[(initial+count)%64]==packed(x,flags));
            ++count;
        }
        CHECK(memory.fingers==initial+count);
        CHECK(r.gesture.phase==(count==0 ? Countdown : count<22 ? Dragging : Submitted));
        r.tick(0);
        CHECK(memory.fingers==initial+count);
    }
    CHECK(count==22 && r.gesture.moves==20 && memory.keys==0);
    r.terminal(Submitted,initial+22);
}

static void gating() {
    Rig r;
    auto &s=r.s;
    auto reason=[] { return sample(clockMs,true,true).reason; };
    shared::area=nullptr;
    CHECK(reason()==NoReceiver);
    shared::open();
    U *fields[]={ &s.magic,&memory.queue[0],&s.run,&s.session,&s.step,&s.now,&s.live,&s.events };
    for(U *p : fields) {
        U saved=*p; *p=0;
        CHECK(reason()==NoReceiver);
        *p=saved;
    }
    memory.stop=1; CHECK(reason()==NoReceiver); memory.stop=0;
    s.ms=4500; CHECK(reason()==Visible);
    s.ms=4499; CHECK(reason()==NoReceiver);
    s.ms=5020; CHECK(reason()==Visible);
    s.ms=5021; CHECK(reason()==NoReceiver);
    s.ms=5000;
    CHECK(sample(clockMs,false,true).reason==NoView);
    CHECK(sample(clockMs,true,false).reason==Decoder);
    memory.seen=1; memory.window=clockMs-1499; CHECK(reason()==OtherView);
    memory.window=clockMs-1500; CHECK(reason()==Visible);
    s.mainWidth=0; CHECK(reason()==NoPicture);
    s.mainWidth=747; CHECK(reason()==Geometry);
    s.mainWidth=748; s.mainHeight=857; CHECK(reason()==Geometry);
    s.mainHeight=856; s.main=0; CHECK(reason()==NoPicture);
    s.main=1;
    State bound=sample(clockMs,true,true).state;
    CHECK(!r.port.submit(bound,253,428,1) && !r.port.submit(bound,495,428,1));
    CHECK(!r.port.submit(bound,254,427,3) && !r.port.submit(bound,254,428,2));
    memory.window=clockMs;
    CHECK(!r.port.submit(bound,254,428,1) && memory.fingers==0);
}

static void freshness() {
    Rig r;
    CHECK(!r.readFeed().state.eligible);
    ++r.drawn; CHECK(!r.readFeed().state.eligible); // old image painted
    ++r.s.main; CHECK(!r.readFeed().state.eligible); // new input, no new paint
    ++r.drawn; CHECK(r.readFeed().state.eligible);
    clockMs+=1200; r.s.ms+=1200;
    CHECK(r.readFeed().state.eligible);
    ++clockMs; ++r.s.ms; ++r.s.main;
    auto expired=r.readFeed();
    CHECK(!expired.state.eligible && expired.reason==NoPicture);
    ++r.drawn; CHECK(r.readFeed().state.eligible);
    CHECK(!r.readFeed(false).state.eligible);
    CHECK(!r.frame(20).state.eligible && !r.frame(20).state.eligible);
    CHECK(r.frame(20).state.eligible);
    ++r.s.session;
    CHECK(!r.frame(20).state.eligible && !r.frame(20).state.eligible);
    CHECK(r.frame(20).state.eligible);
    CHECK(!r.readFeed(true,false).state.eligible && !r.feed.active);
}

static void cancellations() {
    {
        Rig r; r.arm();
        for(int i=0;i<19;i++) r.tick(100);
        r.tick(100,Stop); // right when down would have been due
        r.terminal(Stopped,0);
    }
    {
        Rig r; r.arm(); r.tick(151);
        r.terminal(Error,0);
    }
    const int actions[]={ Stop,Reset,Arm,0 };
    for(int action : actions) {
        Rig r; r.down(); r.tick(50);
        if(action) r.tick(1,action);
        else r.gesture.cancel(r.port); // window teardown
        CHECK(memory.finger[2]==packed(266,0));
        r.terminal(Stopped,3);
    }
    {
        Rig r; r.down();
        r.tick(150); CHECK(memory.fingers==2 && r.gesture.moves==1);
        r.tick(49); CHECK(memory.fingers==2);
        r.tick(1); CHECK(memory.fingers==3);
        r.tick(151); CHECK(memory.finger[3]==packed(278,0));
        r.terminal(Error,4);
    }
    {
        Rig r; r.down();
        auto lost=r.readFeed(false);
        r.gesture.process(clockMs,lost.state,0,r.port);
        CHECK(memory.finger[1]==packed(254,0));
        r.terminal(Stopped,2);
    }
    {
        Rig r; r.arm();
        for(int i=0;i<15;i++) r.tick(100);
        for(int i=0;i<25;i++) {
            clockMs+=50; r.s.ms+=50;
            auto stalled=r.readFeed();
            r.gesture.process(clockMs,stalled.state,0,r.port);
        }
        CHECK(!r.readFeed().state.eligible && r.gesture.moves==14);
        CHECK(memory.finger[15]==packed(422,0));
        r.terminal(Stopped,16);
    }
}

static void ownership() {
    {
        Rig r; r.ready(); r.s.events=0; r.tick(0,Arm);
        CHECK(r.gesture.phase==Waiting && memory.fingers==0);
        r.s.events=1;
        r.ready(); // new frames, new acknowledgement required
    }
    {
        Rig r; r.ready(); shared::touch(123);
        r.tick(0,Arm);
        CHECK(r.gesture.phase==Waiting && memory.fingers==1);
        r.tick(20,Arm);
        CHECK(r.gesture.phase==Ready);
    }
    {
        Rig r; r.down(); ++r.s.session; r.tick(50);
        r.terminal(Error,1); // no up in another session
    }
    {
        Rig r; r.down(); shared::touch(123); r.tick(50);
        CHECK(memory.finger[1]==123);
        r.terminal(Error,2);
    }
    // Race after the GUI sample and before Port::submit. Both a move and
    // any cleanup release must fail closed when ownership has changed.
    for(int change=0;change<4;change++) {
        Rig r; r.down();
        auto snap=r.frame(50);
        if(change==0) ++r.s.run;
        if(change==1) ++r.s.session;
        if(change==2) shared::touch(123);
        if(change==3) r.s.ms-=501;
        r.gesture.process(clockMs,snap.state,0,r.port);
        CHECK(r.gesture.moves==0);
        r.terminal(Error,change==2 ? 2 : 1);
    }
    {
        Rig r; r.arm();
        for(int i=0;i<19;i++) r.tick(100);
        auto snap=r.frame(100);
        memory.seen=1; memory.window=clockMs;
        r.gesture.process(clockMs,snap.state,0,r.port);
        r.terminal(Error,0); // another view appeared just before down
    }
    {
        Rig r; r.down();
        for(int i=0;i<20;i++) r.tick(50);
        auto snap=r.frame(50);
        ++r.s.session;
        r.gesture.process(clockMs,snap.state,0,r.port);
        r.terminal(Error,21); // lost the session just before up
    }
}

#ifdef TEST_ARM
extern "C" unsigned check_arm() {
#else
int main() {
#endif
    gating(); freshness();
    trajectory(10000,1,50);
    trajectory(~1200u,20,60);
    cancellations(); ownership();
#ifdef TEST_ARM
    return 0x30600d;
#else
    puts("PASS: receiver gates, frame freshness, 22 packed samples, timing, cancellation and ownership");
#endif
}
