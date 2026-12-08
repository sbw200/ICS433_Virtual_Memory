/* Per-process working sets over a sliding window, and a simple thrashing warning.
 *
 * A process gets a warning when all of these are true:
 *   - it has made at least `window` references (its window is full),
 *   - total demand D (sum of every running process's working set) is more than the frames,
 *   - at least `threshold` of its last `window` references were faults. */
#include <stdlib.h>
#include "vmsim.h"

int check_settings(int window, double threshold)
{
    if (window <= 0)
        return fail("window must be a positive integer");
    if (!(threshold > 0 && threshold <= 1))
        return fail("fault threshold must be greater than 0 and at most 1");
    return 0;
}

int ws_init(WorkingSets *ws, int frame_count, int window, double threshold,
            const int *pids, int process_count)
{
    int i;
    if (check_settings(window, threshold) != 0)
        return -1;
    ws->frame_count = frame_count;
    ws->window = window;
    ws->threshold = threshold;
    ws->process_count = process_count;
    ws->procs = xcalloc((size_t)process_count, sizeof(ProcessWindow));
    for (i = 0; i < process_count; i++) {
        ws->procs[i].pid = pids[i];
        ws->procs[i].pages = xcalloc((size_t)window, sizeof(int));
        ws->procs[i].faults = xcalloc((size_t)window, sizeof(int));
    }
    ws->transitions = NULL;
    ws->transition_count = 0;
    ws->transition_capacity = 0;
    return 0;
}

void ws_free(WorkingSets *ws)
{
    int i;
    for (i = 0; i < ws->process_count; i++) {
        free(ws->procs[i].pages);
        free(ws->procs[i].faults);
    }
    free(ws->procs);
    free(ws->transitions);
    ws->procs = NULL;
    ws->transitions = NULL;
    ws->process_count = 0;
    ws->transition_count = 0;
}

ProcessWindow *ws_find(WorkingSets *ws, int pid)
{
    int i;
    for (i = 0; i < ws->process_count; i++)
        if (ws->procs[i].pid == pid)
            return &ws->procs[i];
    return NULL;
}

/* Adds one reference to the process's window, pushing out the oldest when it is full. */
void ws_record(WorkingSets *ws, int pid, int page, int fault)
{
    ProcessWindow *p = ws_find(ws, pid);
    p->seen = 1;
    p->active = 1;
    p->pages[p->next] = page;
    p->faults[p->next] = fault ? 1 : 0;
    p->next = (p->next + 1) % ws->window;
    if (p->count < ws->window)
        p->count++;
}

/* Number of different pages in the window. */
int working_set_size(const ProcessWindow *p)
{
    int i, j, distinct = 0;
    for (i = 0; i < p->count; i++) {
        for (j = 0; j < i; j++)
            if (p->pages[j] == p->pages[i])
                break;
        if (j == i)
            distinct++;
    }
    return distinct;
}

double window_fault_rate(const ProcessWindow *p)
{
    int i, faults = 0;
    if (p->count == 0)
        return 0;
    for (i = 0; i < p->count; i++)
        faults += p->faults[i];
    return (double)faults / p->count;
}

static void add_transition(WorkingSets *ws, int step, int stage, int pid, int on, int demand)
{
    Transition *t;
    if (ws->transition_count == ws->transition_capacity) {
        ws->transition_capacity = ws->transition_capacity ? ws->transition_capacity * 2 : 16;
        ws->transitions = realloc(ws->transitions, sizeof(Transition) * (size_t)ws->transition_capacity);
        if (ws->transitions == NULL) {
            fprintf(stderr, "vmsim: out of memory\n");
            exit(1);
        }
    }
    t = &ws->transitions[ws->transition_count++];
    t->step = step;
    t->stage = stage;
    t->pid = pid;
    t->warning = on;
    t->demand = demand;
}

/* Turns each process's warning on or off and logs every change. Returns total demand D. */
int ws_evaluate(WorkingSets *ws, int step, int stage)
{
    int i, demand = 0;

    for (i = 0; i < ws->process_count; i++)
        if (ws->procs[i].active)
            demand += working_set_size(&ws->procs[i]);

    for (i = 0; i < ws->process_count; i++) {
        ProcessWindow *p = &ws->procs[i];
        int on;
        if (!p->seen)
            continue;
        on = p->active && p->count == ws->window && demand > ws->frame_count
             && window_fault_rate(p) >= ws->threshold;
        if (on != p->warning) {
            add_transition(ws, step, stage, p->pid, on, demand);
            p->warning = on;
        }
    }
    return demand;
}

void ws_finish(WorkingSets *ws, int pid)
{
    ws_find(ws, pid)->active = 0;
}
