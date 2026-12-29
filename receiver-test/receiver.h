// SPDX-License-Identifier: GPL-3.0-or-later
// Uses the SensusCarPlay 1.0.11-beta front-end API. No receiver startup,
// pairing, audio, display ownership or system-wide input from this client.
#pragma once
#include "gesture.h"
namespace trial {
inline U read(const U &v) { return __atomic_load_n(&v,__ATOMIC_ACQUIRE); }
enum Reason { NoReceiver, NoView, OtherView, NoPicture, Decoder, Geometry, Visible };
struct Snapshot {
    State state;
    U reason;
    U picture;
};
static Snapshot sample(U now, bool foreground, bool decoderOK) {
    Snapshot r={};
    if(!shared::area) return r;
    auto &a=*shared::area;
    const auto &s=a.status;
    State &state=r.state;
    state.run=read(s.run);
    state.session=read(s.session);
    state.written=read(a.fingers);
    if(read(s.magic)!=check::Magic || read(a.queue[0])!=projection::Queue::Magic ||
       !state.run || !state.session || read(a.stop) || read(s.step)!=check::StepLive ||
       !read(s.now) || !read(s.live) || !read(s.events) || now+20-(state.run+read(s.ms))>520 ||
       state.run!=read(s.run) || state.session!=read(s.session)) return r;
    state.alive=true;
    r.picture=read(s.main);
    if(!foreground) r.reason=NoView;
    else if(read(a.seen) && now+20-read(a.window)<1520) r.reason=OtherView;
    else if(!decoderOK) r.reason=Decoder;
    else if(!r.picture || !read(s.mainWidth) || !read(s.mainHeight)) r.reason=NoPicture;
    else if(read(s.mainWidth)!=748 || read(s.mainHeight)!=856) r.reason=Geometry;
    else r.reason=Visible;
    return r;
}

// Only enable a press after the feed advanced and a new frame was actually
// painted while this view had focus. Cached frames cannot arm the button.
struct Feed {
    U run=0, session=0, picture=0, rendered=0, lastPaint=0;
    bool active=false, advanced=false, shown=false;
    void update(Snapshot &s, U now, U drawn) {
        if(s.reason!=Visible) { active=advanced=shown=false; return; }
        if(!active || run!=s.state.run || session!=s.state.session) {
            run=s.state.run; session=s.state.session;
            active=true; advanced=shown=false; picture=s.picture; rendered=drawn;
        }
        if(!advanced && picture!=s.picture) { advanced=true; rendered=drawn; }
        if(advanced && drawn!=rendered) { rendered=drawn; lastPaint=now; shown=true; }
        s.state.eligible=shown && now-lastPaint<=1200;
        if(!s.state.eligible) s.reason=NoPicture;
    }
};

struct Port {
    // Double-check session and producer just before using the same touch()
    // function as the receiver's ordinary QML front end.
    bool submit(const State &bound,U x,U y,U flags) {
        if(x<254 || x>494 || y!=428 || (flags!=0 && flags!=1 && flags!=3)) return false;
        auto r=sample(GetTickCount(),true,true);
        const State &v=r.state;
        if(!v.alive || v.run!=bound.run || v.session!=bound.session || v.written!=bound.written ||
           (flags && r.reason!=Visible)) return false;
        shared::touch(x | (y<<10) | (flags<<20));
        return true;
    }
};
}
