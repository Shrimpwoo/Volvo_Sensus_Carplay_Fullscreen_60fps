/* Optional thread CPU time around a fresh GLES upload. Only the render
 * callback uses begin/end. Wall time is still measured by screen.c. */
#include "internal.h"

static HANDLE (*current_thread)(void);
static BOOL (*thread_times)(HANDLE, FILETIME *, FILETIME *, FILETIME *, FILETIME *);
static HANDLE active;
static u32 started;
static struct cpu_time { u64 kernel, user; } before;
static unsigned empty_reads;

void upload_clock_init(void)
{
  HANDLE dll = LoadLibraryW(L"coredll.dll");
  if (!dll) return;
  current_thread = GetProcAddressW(dll, L"GetCurrentThread");
  thread_times = GetProcAddressW(dll, L"GetThreadTimes");
  if (!current_thread) thread_times = 0;
}

static int read_cpu(HANDLE thread, struct cpu_time *out)
{
  FILETIME created = {0}, exited = {0}, kernel = {0}, user = {0};
  if (!thread_times(thread, &created, &exited, &kernel, &user)) return 0;
  out->kernel = ((u64)kernel.hi << 32) | kernel.lo;
  out->user = ((u64)user.hi << 32) | user.lo;
  return 1;
}

void upload_clock_begin(void)
{
  active = 0;
  if (!thread_times) return;
  /* The OS supplies the calling thread's handle. Use it only within this
   * callback, even if Qt uses a different thread for the next frame. */
  HANDLE thread = current_thread();
  if (!thread || thread == INVALID_HANDLE_VALUE) { thread_times = 0; return; }
  started = GetTickCount();
  if (!read_cpu(thread, &before)) { thread_times = 0; return; }
  active = thread;
}

int upload_clock_end(void)
{
  HANDLE thread = active;
  active = 0;
  if (!thread) return -1;
  struct cpu_time after;
  if (!read_cpu(thread, &after)) { thread_times = 0; return -1; }
  u32 wall = GetTickCount() - started;
  /* Some implementations report success with no accounting data. Allow a
   * new thread to accumulate a tick, then stop probing a silent clock. */
  if (!after.kernel && !after.user) {
    if (++empty_reads >= 64) thread_times = 0;
    return -1;
  }
  empty_reads = 0;
  if (wall > 2500 || after.kernel < before.kernel || after.user < before.user) return -1;
  /* FILETIME is in 100 ns units. Allow one millisecond of clock rounding.
   * Bound both differences before converting to avoid a 64-bit divide. */
  u64 k = after.kernel - before.kernel, u = after.user - before.user;
  u32 limit = (wall + 1) * 10000u;
  if (k > limit || u > limit || k + u > limit) return -1;
  return (int)(((u32)(k + u) + 5000u) / 10000u);
}
