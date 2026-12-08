/* Runs a trace through one replacement policy with global, demand-paged memory.
 * A page belongs to one process, so the same page number in two processes is two pages. */
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "vmsim.h"

/* Finds the frame holding this process's page, or -1 if it is not in memory.
 * Memory is small, so the frame table is searched directly (an inverted page table). */
static int find_frame(const Memory *m, int pid, int page)
{
    int i;
    for (i = 0; i < m->frame_count; i++)
        if (m->frames[i].used && m->frames[i].pid == pid && m->frames[i].page == page)
            return i;
    return -1;
}

static int process_index(const RunResult *r, int pid)
{
    int i;
    for (i = 0; i < r->process_count; i++)
        if (r->pids[i] == pid)
            return i;
    return -1;
}

static int occupied_frames(const Memory *m)
{
    int i, used = 0;
    for (i = 0; i < m->frame_count; i++)
        used += m->frames[i].used;
    return used;
}

static int any_warning(const WorkingSets *ws)
{
    int i;
    for (i = 0; i < ws->process_count; i++)
        if (ws->procs[i].warning)
            return 1;
    return 0;
}

/* Sanity checks after every step: no page loaded twice, counts add up. */
static void check_invariants(const Memory *m, const RunResult *r)
{
    int i, j;
    for (i = 0; i < m->frame_count; i++)
        for (j = i + 1; j < m->frame_count; j++)
            assert(!(m->frames[i].used && m->frames[j].used
                     && m->frames[i].pid == m->frames[j].pid
                     && m->frames[i].page == m->frames[j].page));
    for (i = 0; i < r->process_count; i++) {
        assert(r->counts[i].hits + r->counts[i].faults == r->counts[i].references);
        assert(r->counts[i].page_ins == r->counts[i].faults);
    }
}

static void handle_hit(Memory *m, int index, const Ref *ref, Counters *c)
{
    c->hits++;
    if (ref->op == 'W')
        m->frames[index].dirty = 1;
    policy_hit(m, index);
}

/* Loads the page into the lowest free frame, or evicts a victim if memory is full. */
static int handle_fault(Memory *m, RunResult *r, const Ref *ref, Counters *c, Event *e)
{
    int i, index = -1;

    c->faults++;
    c->page_ins++;
    for (i = 0; i < m->frame_count && index < 0; i++)
        if (!m->frames[i].used)
            index = i;

    if (index < 0) {
        Frame *old;
        index = policy_victim(m);
        old = &m->frames[index];
        e->victim_pid = old->pid;
        e->victim_page = old->page;
        e->victim_dirty = old->dirty;
        if (old->dirty) {
            r->counts[process_index(r, old->pid)].eviction_writebacks++;   /* charged to the owner */
            e->eviction_writebacks = 1;
        }
    }

    m->frames[index].used = 1;
    m->frames[index].pid = ref->pid;
    m->frames[index].page = ref->page;
    m->frames[index].dirty = ref->op == 'W';
    policy_insert(m, index);
    return index;
}

/* Frees every frame of a finished process. Dirty pages are flushed to disk. */
static void release(Memory *m, int pid, Counters *c, Event *e)
{
    int i;
    e->freed = xmalloc(sizeof(int) * (size_t)m->frame_count);
    for (i = 0; i < m->frame_count; i++) {
        if (m->frames[i].used && m->frames[i].pid == pid) {
            if (m->frames[i].dirty) {
                c->completion_flushes++;
                e->completion_flushes++;
            }
            memset(&m->frames[i], 0, sizeof(Frame));
            e->freed[e->freed_count++] = i;
        }
    }
}

static int compare_ints(const void *a, const void *b)
{
    int x = *(const int *)a, y = *(const int *)b;
    return (x > y) - (x < y);
}

/* Sorted list of the different PIDs in the trace. */
static void collect_pids(const Trace *t, RunResult *r)
{
    int i, n = 0;
    int *all = xmalloc(sizeof(int) * (size_t)t->count);
    for (i = 0; i < t->count; i++)
        all[i] = t->refs[i].pid;
    qsort(all, (size_t)t->count, sizeof(int), compare_ints);
    for (i = 0; i < t->count; i++)
        if (i == 0 || all[i] != all[i - 1])
            all[n++] = all[i];
    r->pids = all;
    r->process_count = n;
}

int simulate(const Trace *t, int frame_count, Policy policy, int window, double threshold,
             RunResult *out)
{
    Memory m;
    RunResult *r = out;
    int *last_step;
    long used_total = 0;
    int peak = 0, step, i;

    memset(r, 0, sizeof *r);
    if (frame_count <= 0)
        return fail("frame count must be a positive integer");
    if (check_settings(window, threshold) != 0)
        return -1;
    for (i = 0; i < t->count; i++) {
        const Ref *ref = &t->refs[i];
        if (ref->pid <= 0 || ref->page < 0 || (ref->op != 'R' && ref->op != 'W'))
            return fail("reference %d is invalid (PID must be positive, page nonnegative, op R or W)", i + 1);
    }

    collect_pids(t, r);
    r->counts = xcalloc((size_t)r->process_count, sizeof(Counters));
    r->events = xcalloc((size_t)t->count, sizeof(Event));
    r->event_count = t->count;
    ws_init(&r->ws, frame_count, window, threshold, r->pids, r->process_count);

    m.frames = xcalloc((size_t)frame_count, sizeof(Frame));
    m.frame_count = frame_count;
    m.policy = policy;
    m.hand = 0;
    m.tick = 0;

    /* The step at which each process makes its last reference. */
    last_step = xcalloc((size_t)r->process_count, sizeof(int));
    for (i = 0; i < t->count; i++)
        last_step[process_index(r, t->refs[i].pid)] = i + 1;

    for (step = 1; step <= t->count; step++) {
        const Ref *ref = &t->refs[step - 1];
        int p = process_index(r, ref->pid);
        Counters *c = &r->counts[p];
        Event *e = &r->events[step - 1];
        int index;

        c->references++;
        e->step = step;
        e->pid = ref->pid;
        e->page = ref->page;
        e->op = ref->op;

        /* 1. Hit or fault. */
        index = find_frame(&m, ref->pid, ref->page);
        e->fault = index < 0;
        if (e->fault)
            index = handle_fault(&m, r, ref, c, e);
        else
            handle_hit(&m, index, ref, c);
        e->frame = index;

        /* 2. Update working sets and warnings, then record the state before cleanup. */
        ws_record(&r->ws, ref->pid, ref->page, e->fault);
        e->demand_pre = ws_evaluate(&r->ws, step, STAGE_REFERENCE);
        e->warning_pre = any_warning(&r->ws);
        e->occupied = occupied_frames(&m);
        e->hand = m.hand;
        used_total += e->occupied;
        if (e->occupied > peak)
            peak = e->occupied;
        e->frames = xmalloc(sizeof(Frame) * (size_t)frame_count);
        memcpy(e->frames, m.frames, sizeof(Frame) * (size_t)frame_count);
        e->procs = xcalloc((size_t)r->process_count, sizeof(ProcessSnapshot));
        for (i = 0; i < r->process_count; i++) {
            ProcessWindow *w = &r->ws.procs[i];
            ProcessSnapshot *s = &e->procs[i];
            int f;
            if (!w->active)
                continue;
            s->active = 1;
            s->working_set = working_set_size(w);
            s->window_references = w->count;
            s->window_fault_rate = window_fault_rate(w);
            s->warning = w->warning;
            for (f = 0; f < frame_count; f++)
                if (m.frames[f].used && m.frames[f].pid == w->pid)
                    s->resident_frames++;
        }
        check_invariants(&m, r);

        /* 3. If this was the process's last reference, free its frames. */
        if (last_step[p] == step) {
            e->completed_pid = ref->pid;
            release(&m, ref->pid, c, e);
            ws_finish(&r->ws, ref->pid);
        }
        e->demand_post = ws_evaluate(&r->ws, step, STAGE_CLEANUP);
        e->warning_post = any_warning(&r->ws);
        e->occupied_post = occupied_frames(&m);
        check_invariants(&m, r);
    }

    /* Totals are sums over processes, so the system fault rate is total faults / total references. */
    r->summary.policy = policy;
    r->summary.frames = frame_count;
    r->summary.window = window;
    r->summary.threshold = threshold;
    for (i = 0; i < r->process_count; i++) {
        r->summary.total.references += r->counts[i].references;
        r->summary.total.hits += r->counts[i].hits;
        r->summary.total.faults += r->counts[i].faults;
        r->summary.total.page_ins += r->counts[i].page_ins;
        r->summary.total.eviction_writebacks += r->counts[i].eviction_writebacks;
        r->summary.total.completion_flushes += r->counts[i].completion_flushes;
    }
    if (t->count > 0) {
        r->summary.mean_utilization = (double)used_total / ((double)t->count * frame_count);
        r->summary.peak_utilization = (double)peak / frame_count;
    }
    for (i = 0; i < t->count; i++)
        r->summary.warning_reference_steps += r->events[i].warning_pre;
    for (i = 0; i < r->ws.transition_count; i++)
        r->summary.warning_on_transitions += r->ws.transitions[i].warning;
    r->summary.final_occupied_frames = occupied_frames(&m);
    assert(r->summary.final_occupied_frames == 0);

    free(last_step);
    free(m.frames);
    return 0;
}

void free_result(RunResult *r)
{
    int i;
    for (i = 0; i < r->event_count; i++) {
        free(r->events[i].frames);
        free(r->events[i].procs);
        free(r->events[i].freed);
    }
    free(r->events);
    free(r->pids);
    free(r->counts);
    ws_free(&r->ws);
    memset(r, 0, sizeof *r);
}
