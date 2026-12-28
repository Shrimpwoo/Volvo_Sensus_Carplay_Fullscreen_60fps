/* GUI consumes fixed-size snapshots under timing_lock. No file writes,
 * allocation, screen contents, locations, memory addresses or touch data.
 * All three delays refer to the SAME accepted, newly swapped pictures.
 * Qt frameSwapped is not a physical panel timestamp. */
#if S90_TRACE
typedef struct { u32 count, sum, max; } latency;
typedef struct {
  u32 session, interval, stream, first, last, route[ROUTES], invalid;
  latency delay[3];
} trace_row;
static trace_row trace;
static u32 next_session;

static void observe(latency *d, u32 ms)
{
  ++d->count;
  d->sum += ms;
  if (ms > d->max) d->max = ms;
}

static void trace_frame(u32 stream, u32 number, u32 route, u32 valid, u32 received,
                        u32 decoded, u32 submitted, u32 swapped)
{
  if (!trace.session) return;
  if (!trace.stream) { trace.stream = stream; trace.first = number; }
  if (trace.stream != stream) trace.stream = ~0u;   /* mixed window, not one stream */
  trace.last = number;
  ++trace.route[route];
  u32 dec = decoded-received, gl = submitted-received, qt = swapped-received;
  if (!valid || dec > gl || gl > qt || qt > 5000) { ++trace.invalid; return; }
  observe(&trace.delay[0],dec);
  observe(&trace.delay[1],gl);
  observe(&trace.delay[2],qt);
}

static void trace_report(const trace_row *s, const screen_timing *t)
{
  u32 opt[6];
  video_options(opt);
  const u32 *p = s->route;
  u32 total = p[0]+p[1]+p[2]+p[3]+p[4];
  LOG("[s90] session=%u window=%u stream=%u first=%u last=%u row=%u pad=%u dir=%u shared=%u import=%u swaps=%u match=%u invalid=%u request=%u actual=%u min=%u reorder=%u pool=%u original=%u",
      s->session,s->interval,s->stream,s->first,s->last,p[0],p[1],p[2],p[3],p[4],t->swaps,
      total == t->swaps && p[0]+p[1] == t->copies && p[2] == t->direct &&
      p[3] == t->shared && p[4] == t->imported,s->invalid,opt[0],opt[1],opt[2],opt[3],opt[4],opt[5]);
  const latency *d = s->delay;
#define SUMMARY(x) (x).count, (x).count ? (int)(((x).sum + (x).count/2)/(x).count) : -1, (x).count ? (int)(x).max : -1
  LOG("[s90-lag] session=%u window=%u decode=%u/%d/%d gl=%u/%d/%d qt=%u/%d/%d",
      s->session,s->interval,SUMMARY(d[0]),SUMMARY(d[1]),SUMMARY(d[2]));
#undef SUMMARY
}
#endif
