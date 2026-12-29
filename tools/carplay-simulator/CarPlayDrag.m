// Apple CarPlay Simulator only. The keyboard is never monitored for text.
#import <AppKit/AppKit.h>
#import <ApplicationServices/ApplicationServices.h>
#import <Security/Security.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "drag.h"

static volatile sig_atomic_t interrupted;
static void stop(int signo) { interrupted = signo; }
static double now(void *unused) { (void)unused; return clock_gettime_nsec_np(CLOCK_MONOTONIC) / 1e6; }
static void wait_until(void *unused, double deadline)
{
    (void)unused;
    while (!interrupted) {
        double left = deadline - now(NULL);
        if (left <= 0) return;
        usleep((useconds_t)fmin(10000, ceil(1000 * left)));
    }
}

static CGEventFlags modifiers(void)
{
    return CGEventSourceFlagsState(kCGEventSourceStateHIDSystemState) &
        (kCGEventFlagMaskShift | kCGEventFlagMaskAlternate | kCGEventFlagMaskCommand | kCGEventFlagMaskControl);
}
static bool button_held(void)
{
    for (int b = 0; b <= 2; ++b)
        if (CGEventSourceButtonState(kCGEventSourceStateHIDSystemState, (CGMouseButton)b)) return true;
    return false;
}

// AX screen coordinates and Quartz event coordinates both start at the top left.
static id attribute(id element, CFStringRef name)
{
    CFTypeRef value = NULL;
    if (!element || AXUIElementCopyAttributeValue((__bridge AXUIElementRef)element, name, &value) != kAXErrorSuccess)
        return nil;
    return CFBridgingRelease(value);
}
static bool frame_of(id window, CGRect *rect)
{
    id p = attribute(window, kAXPositionAttribute), s = attribute(window, kAXSizeAttribute);
    return p && s && CFGetTypeID((__bridge CFTypeRef)p) == AXValueGetTypeID() &&
        CFGetTypeID((__bridge CFTypeRef)s) == AXValueGetTypeID() &&
        AXValueGetValue((__bridge AXValueRef)p, kAXValueTypeCGPoint, &rect->origin) &&
        AXValueGetValue((__bridge AXValueRef)s, kAXValueTypeCGSize, &rect->size);
}
static bool apple_simulator(pid_t pid)
{
    SecCodeRef code = NULL;
    SecRequirementRef requirement = NULL;
    NSDictionary *attributes = @{(__bridge NSString *)kSecGuestAttributePid : @(pid)};
    bool ok = SecCodeCopyGuestWithAttributes(NULL, (__bridge CFDictionaryRef)attributes, kSecCSDefaultFlags, &code) == errSecSuccess &&
        SecRequirementCreateWithString(CFSTR("anchor apple and identifier \"com.apple.CarPlaySimulator\""),
            kSecCSDefaultFlags, &requirement) == errSecSuccess &&
        SecCodeCheckValidity(code, kSecCSDefaultFlags, requirement) == errSecSuccess;
    if (requirement) CFRelease(requirement);
    if (code) CFRelease(code);
    return ok;
}

@interface Target : NSObject
@property(strong) id system, window;
@property(strong) NSRunningApplication *app;
@property(copy) NSString *title;
@property CGRect frame;
@property BOOL live;
@property(strong) id source, down, drag, up;
@property BOOL emergencyUp;
@end
@implementation Target
@end

static pid_t owner(id element)
{
    pid_t pid = -1;
    if (element && AXUIElementGetPid((__bridge AXUIElementRef)element, &pid) == kAXErrorSuccess) return pid;
    return -1;
}

static bool select_window(Target *t)
{
    id app = attribute(t.system, kAXFocusedApplicationAttribute);
    pid_t pid = owner(app);
    if (pid <= 0 || !apple_simulator(pid)) return false;
    t.app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
    if (![t.app.bundleIdentifier isEqualToString:@"com.apple.CarPlaySimulator"]) return false;
    t.window = attribute(app, kAXFocusedWindowAttribute);
    t.title = attribute(t.window, kAXTitleAttribute);
    CGRect frame;
    if (owner(t.window) != pid || ![attribute(t.window, kAXSubroleAttribute) isEqual:@"AXStandardWindow"] ||
        ![t.title hasPrefix:@"CarPlay Simulator"] || !frame_of(t.window, &frame)) return false;
    t.frame = frame;
    return true;
}

static bool focused(Target *t)
{
    id app = attribute(t.system, kAXFocusedApplicationAttribute);
    if (!t.app || t.app.terminated || owner(app) != t.app.processIdentifier) return false;
    id current = attribute(app, kAXFocusedWindowAttribute);
    CGRect frame;
    return current && CFEqual((__bridge CFTypeRef)t.window, (__bridge CFTypeRef)current) &&
        frame_of(current, &frame) && CGRectEqualToRect(frame, t.frame) &&
        [t.title isEqual:attribute(current, kAXTitleAttribute)];
}

static bool on_display(Target *t, Point2 point)
{
    AXUIElementRef raw = NULL;
    if (AXUIElementCopyElementAtPosition((__bridge AXUIElementRef)t.system,
        (float)point.x, (float)point.y, &raw) != kAXErrorSuccess || !raw) return false;
    id hit = CFBridgingRelease(raw);
    if (owner(hit) != t.app.processIdentifier) return false;
    id role = attribute(hit, kAXRoleAttribute);
    if (!role || ![@[@"AXWindow", @"AXGroup", @"AXImage", @"AXUnknown", @"AXLayoutArea",
                      @"AXScrollArea", @"AXSplitGroup"] containsObject:role]) return false;
    id window = [role isEqual:@"AXWindow"] ? hit : attribute(hit, kAXWindowAttribute);
    return window && CFEqual((__bridge CFTypeRef)window, (__bridge CFTypeRef)t.window);
}

static bool safe(void *ctx, Point2 point)
{
    Target *t = (__bridge Target *)ctx;
    return !interrupted && !modifiers() && !button_held() && AXIsProcessTrusted() &&
        (!t.live || CGPreflightPostEventAccess()) && focused(t) && on_display(t, point) &&
        !interrupted && !modifiers() && !button_held();
}

static id mouse_event(Target *t, CGEventType type, Point2 p)
{
    CGEventRef e = CGEventCreateMouseEvent((__bridge CGEventSourceRef)t.source, type,
                                           CGPointMake(p.x, p.y), kCGMouseButtonLeft);
    if (!e) return nil;
    CGEventSetFlags(e, 0);
    CGEventSetIntegerValueField(e, kCGMouseEventClickState, 1);
    return CFBridgingRelease(e);
}
static void post(void *ctx, Sample s)
{
    Target *t = (__bridge Target *)ctx;
    id event = s.phase == PRESS ? t.down : s.phase == MOVE ? t.drag : t.up;
    CGEventRef e = (__bridge CGEventRef)event;
    CGEventSetLocation(e, CGPointMake(s.screen.x, s.screen.y));
    CGEventSetTimestamp(e, clock_gettime_nsec_np(CLOCK_UPTIME_RAW));
    CGEventPost(kCGSessionEventTap, e);
}
static void cancel_up(void *ctx, Point2 p)
{
    Target *t = (__bridge Target *)ctx;
    pid_t pid = t.app.processIdentifier;
    if (t.app.terminated || !apple_simulator(pid)) return;
    CGEventRef e = (__bridge CGEventRef)t.up;
    CGEventSetLocation(e, CGPointMake(p.x, p.y));
    CGEventSetTimestamp(e, clock_gettime_nsec_np(CLOCK_UPTIME_RAW));
    // Losing focus must never release into whatever just took the foreground.
    CGEventPostToPid(pid, e);
    t.emergencyUp = YES;
}

// The preview panel neither activates nor accepts clicks. Remove it completely
// before the final hit tests so the system resolves the actual target at each point.
@interface Track : NSView
@property(copy) NSString *caption;
@end
@implementation Track
- (void)drawRect:(NSRect)dirty
{
    (void)dirty;
    NSRect box = self.bounds;
    CGFloat w = NSWidth(box), y = NSMidY(box);
    CGFloat length = w * MOVES * STRIDE / VIEW_W, start = (w - length) / 2;
    NSColor *ink = [NSColor colorWithRed:0.08 green:0.92 blue:0.83 alpha:1];
    [ink setStroke];
    [NSBezierPath strokeRect:NSInsetRect(box, 1, 1)];
    [[NSColor colorWithWhite:0 alpha:0.75] setFill];
    [[NSBezierPath bezierPathWithRoundedRect:NSMakeRect(start-14, y-12, length+28, 24)
                                      xRadius:12 yRadius:12] fill];
    [ink setFill];
    NSRectFill(NSMakeRect(start, y-1, length, 2));
    for (int i = 0; i <= MOVES; ++i) {
        CGFloat x = start + length * i / MOVES;
        CGFloat r = i == 0 ? 5 : 2;
        [[NSBezierPath bezierPathWithOvalInRect:NSMakeRect(x-r, y-r, 2*r, 2*r)] fill];
    }
    NSBezierPath *arrow = [NSBezierPath bezierPath];
    [arrow moveToPoint:NSMakePoint(start+length-4, y+6)];
    [arrow lineToPoint:NSMakePoint(start+length+4, y)];
    [arrow lineToPoint:NSMakePoint(start+length-4, y-6)];
    [arrow fill];
    NSDictionary *attributes = @{ NSFontAttributeName : [NSFont boldSystemFontOfSize:13],
                                 NSForegroundColorAttributeName : NSColor.whiteColor };
    NSSize size = [self.caption sizeWithAttributes:attributes];
    NSRect label = NSMakeRect((w-size.width)/2, y+24, size.width, size.height);
    [[NSColor colorWithWhite:0 alpha:0.85] setFill];
    [[NSBezierPath bezierPathWithRoundedRect:NSInsetRect(label, -10, -6) xRadius:8 yRadius:8] fill];
    [self.caption drawInRect:label withAttributes:attributes];
}
@end

static void pump(void)
{
    @autoreleasepool {
        [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.02]];
    }
}

// Option down then up, with no click. Shift cancels even when Terminal is behind.
static bool mark(Target *t, Point2 *corner)
{
    bool first = !t.app, pressed = false;
    double deadline = now(NULL) + 45000;
    while (!interrupted && now(NULL) < deadline) {
        @autoreleasepool {
            CGEventFlags keys = modifiers();
            if (keys & kCGEventFlagMaskShift) return false;
            if ((!first || pressed) && (button_held() || !focused(t))) return false;
            if (!pressed && keys == kCGEventFlagMaskAlternate && !button_held()) {
                if (first && !select_window(t)) return false;
                if (corner) {
                    CGEventRef pointer = CGEventCreate(NULL);
                    if (!pointer) return false;
                    CGPoint p = CGEventGetLocation(pointer);
                    CFRelease(pointer);
                    *corner = (Point2){p.x, p.y};
                    if (!on_display(t, *corner)) return false;
                }
                pressed = true;
            } else if (pressed && !keys) {
                return focused(t);
            }
            pump();
        }
    }
    return false;
}

static bool preview(Target *t, View view)
{
    NSRect rect = NSMakeRect(view.top.x, CGDisplayBounds(CGMainDisplayID()).size.height - view.bottom.y,
                             view.bottom.x - view.top.x, view.bottom.y - view.top.y);
    NSPanel *panel = [[NSPanel alloc] initWithContentRect:rect styleMask:NSWindowStyleMaskNonactivatingPanel
                                                  backing:NSBackingStoreBuffered defer:NO];
    if (!panel) return false;
    panel.opaque = NO;
    panel.backgroundColor = NSColor.clearColor;
    panel.level = NSFloatingWindowLevel;
    panel.ignoresMouseEvents = YES;
    panel.hidesOnDeactivate = NO;
    Track *track = [[Track alloc] initWithFrame:NSMakeRect(0, 0, rect.size.width, rect.size.height)];
    panel.contentView = track;
    track.caption = t.live ? @"⌥ 한 번 더 누르면 시작  ·  ⇧ 취소" : @"미리보기  ·  입력 없음";
    [panel orderFrontRegardless];
    [panel display];
    bool ok = !t.live || mark(t, NULL);
    for (int n = 3; ok && n > 0; --n) {
        if (t.live) {
            track.caption = [NSString stringWithFormat:@"%d초 후 드래그  ·  ⇧ 취소", n];
            [track display];
        }
        double end = now(NULL) + 1000;
        do {
            pump();
            ok = !interrupted && !modifiers() && !button_held() && focused(t);
        } while (ok && now(NULL) < end);
        if (now(NULL) > end + LIMIT_MS) ok = false;
    }
    [panel orderOut:nil];
    pump();
    return ok;
}

static int fail(const char *why)
{
    fprintf(stderr, "중단 · %s\n", why);
    return 1;
}

static int guide(void)
{
    puts("CarPlay Simulator · 0.1.30\n"
         "실제 iPhone과 연결한 독립 실행형 CarPlay Simulator에 지도를 띄우세요.\n"
         "가운데 빈 곳에서 오른쪽으로 한 번, 240 / 748 너비만큼 이동합니다.\n"
         "Return은 미리보기만 합니다. 실제 시험을 원하면 DRAG를 입력한 뒤 Return을 누르세요.");
    if (!isatty(STDIN_FILENO)) return fail("터미널에서 직접 실행하세요.");
    char input[16];
    if (!fgets(input, sizeof input, stdin)) return 1;
    Target *t = [Target new];
    t.live = strcmp(input, "DRAG\n") == 0;
    if (!t.live && strcmp(input, "\n")) return fail("입력은 빈 줄 또는 DRAG만 허용합니다.");
    if (!AXIsProcessTrusted()) {
        NSDictionary *options = @{(__bridge NSString *)kAXTrustedCheckOptionPrompt : @YES};
        AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)options);
        return fail("손쉬운 사용 권한을 확인하고 터미널을 다시 연 뒤 실행하세요.");
    }
    if (t.live && !CGPreflightPostEventAccess()) {
        CGRequestPostEventAccess();
        return fail("macOS에서 포인터 이벤트 전송을 허용하지 않았습니다.");
    }
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
    [NSApp finishLaunching];
    t.system = CFBridgingRelease(AXUIElementCreateSystemWide());
    if (!t.system || AXUIElementSetMessagingTimeout((__bridge AXUIElementRef)t.system, 0.08) != kAXErrorSuccess)
        return fail("창 확인을 시작할 수 없습니다.");
    puts("① 시뮬레이터 제목 막대를 클릭해 맨 앞으로 가져오세요.\n"
         "② CarPlay 영상의 왼쪽 위 안쪽에 포인터를 놓고 ⌥ Option을 눌렀다 떼세요.\n"
         "③ 오른쪽 아래 안쪽에서도 ⌥를 눌렀다 떼세요. 테두리와 조작 패널은 제외하세요.\n"
         "각 단계는 45초입니다. ⇧ Shift를 누르면 취소합니다.");
    if (t.live) puts("④ 경로를 보고 ⌥를 한 번 더 눌렀다 떼면 3초 뒤에 실행합니다.");
    View v;
    if (!mark(t, &v.top)) return fail("첫 지점을 확인하지 못했습니다. Apple의 독립 실행형 CarPlay Simulator 창을 확인하세요.");
    puts("✓ 왼쪽 위 확인. 오른쪽 아래에서 ⌥를 눌렀다 떼세요.");
    if (!mark(t, &v.bottom)) return fail("같은 창에서 오른쪽 아래를 확인하지 못했습니다.");
    View window = {{CGRectGetMinX(t.frame), CGRectGetMinY(t.frame)}, {CGRectGetMaxX(t.frame), CGRectGetMaxY(t.frame)}};
    Sample plan[EVENTS];
    if (!make_plan(window, v, plan)) return fail("한 창 안에서 왼쪽 위부터 최소 240 × 180 pt를 선택하세요.");
    Driver driver = {(__bridge void *)t, now, wait_until, safe, post, cancel_up};
    if (run_plan(plan, false, driver).outcome != PREVIEW)
        return fail("경로가 가려졌거나 창 또는 입력 상태가 바뀌었습니다.");
    printf("선택 영역 %.1f × %.1f pt  ·  기준 (254,428) → (494,428)\n", v.bottom.x-v.top.x, v.bottom.y-v.top.y);
    if (!preview(t, v)) return fail("확인이 취소됐습니다. 입력을 보내지 않았습니다.");
    if (!t.live) {
        puts("미리보기 완료 · 입력 0회. 실행하려면 다시 열고 DRAG를 입력하세요.");
        return 0;
    }
    t.source = CFBridgingRelease(CGEventSourceCreate(kCGEventSourceStatePrivate));
    if (!t.source) return fail("포인터 이벤트를 준비하지 못했습니다.");
    t.down = mouse_event(t, kCGEventLeftMouseDown, plan[0].screen);
    t.drag = mouse_event(t, kCGEventLeftMouseDragged, plan[1].screen);
    t.up = mouse_event(t, kCGEventLeftMouseUp, plan[MOVES].screen);
    if (!t.down || !t.drag || !t.up) return fail("포인터 이벤트를 준비하지 못했습니다.");
    Result result = run_plan(plan, true, driver);
    puts("     기준 위치       목표 ms   요청 ms");
    for (int i = 0; i < result.posted; ++i)
        printf("%2d   (%3.0f, %3.0f)    %5d    %7.1f\n", i+1, plan[i].image.x, plan[i].image.y,
               plan[i].ms, result.times[i]-result.times[0]);
    if (result.outcome != COMPLETE) {
        if (result.posted) puts(t.emergencyUp ? "원래 시뮬레이터에 해제를 요청했습니다." :
                                               "원래 프로세스를 확인하지 못해 해제를 보내지 못했습니다.");
        return fail(result.outcome == LATE ? "이벤트 간격이 허용 범위를 벗어났습니다." :
                                            "창, 권한 또는 입력 상태가 바뀌었습니다.");
    }
    puts("요청 완료 · 누름 1회, 이동 20회, 해제 1회. 지도 반응은 화면에서 확인하세요.");
    return 0;
}

int main(void)
{
    @autoreleasepool {
        setvbuf(stdout, NULL, _IONBF, 0);
        signal(SIGINT, stop);
        signal(SIGHUP, stop);
        signal(SIGTERM, stop);
        return guide();
    }
}
