// SPDX-License-Identifier: GPL-3.0-or-later
// One CP29 B gesture for the SensusCarPlay front end. This has no timer
// thread. The view supplies a current snapshot once per GUI tick.
#pragma once
namespace trial {
using U = unsigned;
enum Phase { Waiting, Ready, Countdown, Dragging, Submitted, Stopped, Error };
enum Action { Arm=1, Stop, Reset };
enum { Steps=20, Distance=240, StepMs=50, MaxLateMs=150, DelayMs=2000 };
struct State {
    U run, session, written;
    bool alive, eligible;
};
struct Gesture {
    Phase phase=Waiting;
    U moves=0, pressedAt=0, previous=0;
    State bound={};
    bool down=false;
    bool busy() const { return phase==Countdown || phase==Dragging; }
    int seconds(U now) const {
        return phase==Countdown && now-pressedAt<DelayMs ?
            int((DelayMs-(now-pressedAt)+999)/1000) : 0;
    }
    bool same(const State &s) const {
        return s.alive && s.run==bound.run && s.session==bound.session && s.written==bound.written;
    }
    // A missing receiver or a different producer invalidates our stream.
    // Never deliver a delayed release to the next session or next writer.
    template<class Sink> bool send(Sink &sink, U flags) {
        const U x=(748-Distance)/2 + moves*Distance/Steps;
        if(!sink.submit(bound,x,428,flags)) return false;
        ++bound.written;
        down=flags!=0;
        return true;
    }
    template<class Sink> void cancel(Sink &sink, bool error=false) {
        if(!busy()) return;
        if(down && !send(sink,0)) error=true;
        down=false;
        phase=error ? Error : Stopped;
    }
    template<class Sink> void process(U now, const State &s, int action, Sink &sink) {
        if(!busy()) {
            if(action==Reset) { phase=Waiting; moves=0; }
            if(phase==Waiting || phase==Ready) {
                bool canArm=phase==Ready && s.eligible && s.alive && same(s);
                if(action==Arm && canArm) {
                    phase=Countdown; pressedAt=previous=now;
                } else {
                    // If the session changes between the hold and release,
                    // revoke the earlier acknowledgement for at least a tick.
                    bool changed=phase==Ready && !same(s);
                    bound=s;
                    phase=s.eligible && s.alive && !changed ? Ready : Waiting;
                }
            }
            return;
        }
        if(action!=0 || !s.eligible || !same(s) || now-previous>MaxLateMs) {
            cancel(sink,!same(s) || now-previous>MaxLateMs);
            return;
        }
        if(phase==Countdown) {
            previous=now;
            if(now-pressedAt<DelayMs) return;
            if(!send(sink,1)) { phase=Error; return; }
            phase=Dragging;
            return;
        }
        if(now-previous<StepMs) return;
        // Exactly one sample per tick. No catch-up loop after delayed frames.
        previous=now;
        if(moves<Steps) {
            ++moves;
            if(!send(sink,3)) { --moves; cancel(sink,true); }
        } else {
            bool ok=send(sink,0);
            down=false; phase=ok ? Submitted : Error;
        }
    }
};
}
