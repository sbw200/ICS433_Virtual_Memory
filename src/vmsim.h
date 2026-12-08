/* vmsim: a virtual memory and page replacement simulator (ICS433).
 * Every module shares the types and functions declared here.
 * No real process or kernel memory is touched: it only replays a list of page requests. */
#ifndef VMSIM_H
#define VMSIM_H

#include <stdint.h>
#include <stdio.h>

#define VMSIM_VERSION "2.0.0"
#define DEFAULT_WINDOW 20         /* working-set and fault-rate window, from the proposal */
#define DEFAULT_THRESHOLD 0.50    /* window fault rate that counts as "faulting too much" */
#define MAX_PROCESSES 64          /* most processes a generated workload can have */

/* ---------- errors (util.c) ---------- */

/* Functions that can fail return -1 and store a message here. */
extern char vm_error[512];
int fail(const char *format, ...);
void *xmalloc(size_t size);       /* malloc that stops the program if memory runs out */
void *xcalloc(size_t count, size_t size);

/* ---------- trace: the list of page requests (trace.c) ---------- */

typedef struct {
    int pid;      /* process ID, 1 or more */
    int page;     /* virtual page number, 0 or more */
    char op;      /* 'R' (read) or 'W' (write) */
} Ref;

typedef struct {
    Ref *refs;
    int count;
    int capacity;
} Trace;

void trace_init(Trace *t);
void trace_add(Trace *t, int pid, int page, char op);
void trace_free(Trace *t);
int read_trace(const char *path, Trace *t);
int write_trace(const char *path, const Trace *t);

/* ---------- random numbers (rng.c) ---------- */

/* Mersenne Twister, the same generator Python's random module uses. */
typedef struct {
    uint32_t mt[624];
    int index;
} Rng;

void rng_seed(Rng *r, uint32_t seed);
double rng_random(Rng *r);        /* a number in [0, 1) */
int rng_below(Rng *r, int n);     /* a whole number from 0 to n - 1 */

/* ---------- workloads (workload.c) ---------- */

typedef struct {
    int process_count;
    int counts[MAX_PROCESSES];    /* references per process */
    int hot[MAX_PROCESSES];       /* cyclic: pages looped over; skewed: hot pages */
    int cold[MAX_PROCESSES];      /* skewed only: rarely used pages */
    int skewed;                   /* 0 = cyclic, 1 = skewed (hot/cold) */
    double hot_probability;
    double write_probability;
    uint32_t seed;
} WorkloadSettings;

int make_workload(const WorkloadSettings *s, Trace *t);
void phase_change(Trace *t);
void anomaly(Trace *t);
/* Fills t with a built-in workload and writes its settings as JSON text into settings_json. */
int preset(const char *name, uint32_t seed, double write_probability, Trace *t,
           char *settings_json, size_t size);
void workload_json(const char *name, const WorkloadSettings *s, char *out, size_t size);

/* ---------- memory and replacement policies (policy.c) ---------- */

typedef enum { FIFO, LRU, CLOCK } Policy;

typedef struct {
    int used;         /* 0 = free frame */
    int pid;
    int page;
    int dirty;        /* written since it was loaded */
    int referenced;   /* Clock's reference bit */
    long stamp;       /* FIFO: when it was loaded; LRU: when it was last used */
} Frame;

typedef struct {
    Frame *frames;
    int frame_count;
    Policy policy;
    int hand;         /* Clock hand */
    long tick;        /* counts loads and uses, to fill in stamps */
} Memory;

int parse_policy(const char *name, Policy *out);
const char *policy_name(Policy p);
void policy_hit(Memory *m, int index);
void policy_insert(Memory *m, int index);
int policy_victim(Memory *m);

/* ---------- working sets and the thrashing warning (analysis.c) ---------- */

typedef struct {
    int pid;
    int *pages;       /* last `window` pages this process used (circular buffer) */
    int *faults;      /* 1 if that reference was a fault */
    int count;        /* how many slots are filled, up to window */
    int next;         /* where the next reference goes */
    int seen;         /* has made at least one reference */
    int active;       /* still running */
    int warning;
} ProcessWindow;

enum { STAGE_REFERENCE, STAGE_CLEANUP };

typedef struct {
    int step;
    int stage;
    int pid;
    int warning;      /* 1 = turned on, 0 = turned off */
    int demand;
} Transition;

typedef struct {
    int frame_count;
    int window;
    double threshold;
    ProcessWindow *procs;
    int process_count;
    Transition *transitions;
    int transition_count;
    int transition_capacity;
} WorkingSets;

int check_settings(int window, double threshold);
int ws_init(WorkingSets *ws, int frame_count, int window, double threshold,
            const int *pids, int process_count);
void ws_free(WorkingSets *ws);
ProcessWindow *ws_find(WorkingSets *ws, int pid);
void ws_record(WorkingSets *ws, int pid, int page, int fault);
int ws_evaluate(WorkingSets *ws, int step, int stage);
void ws_finish(WorkingSets *ws, int pid);
int working_set_size(const ProcessWindow *p);
double window_fault_rate(const ProcessWindow *p);

/* ---------- the simulation (engine.c) ---------- */

typedef struct {
    long references;
    long hits;
    long faults;
    long page_ins;
    long eviction_writebacks;   /* dirty page written to disk when evicted */
    long completion_flushes;    /* dirty page written to disk when its process ends */
} Counters;

typedef struct {
    int active;
    int working_set;
    int window_references;
    double window_fault_rate;
    int resident_frames;
    int warning;
} ProcessSnapshot;

/* What happened at one step. Memory is copied before the finished process is cleaned up. */
typedef struct {
    int step, pid, page;
    char op;
    int fault;
    int frame;
    int victim_pid;             /* 0 if nothing was evicted */
    int victim_page;
    int victim_dirty;
    int eviction_writebacks;
    int occupied;
    int demand_pre;
    int warning_pre;
    int hand;
    Frame *frames;              /* copy of memory */
    ProcessSnapshot *procs;     /* one per process */
    int completed_pid;          /* 0 if no process finished at this step */
    int *freed;
    int freed_count;
    int completion_flushes;
    int demand_post;
    int warning_post;
    int occupied_post;
} Event;

typedef struct {
    Policy policy;
    int frames;
    Counters total;
    int window;
    double threshold;
    double mean_utilization;    /* only meaningful when total.references > 0 */
    double peak_utilization;
    int warning_reference_steps;
    int warning_on_transitions;
    int final_occupied_frames;
} Summary;

typedef struct {
    Summary summary;
    int process_count;
    int *pids;                  /* sorted */
    Counters *counts;           /* one per process, same order as pids */
    Event *events;
    int event_count;
    WorkingSets ws;             /* holds the warning transitions */
} RunResult;

int simulate(const Trace *t, int frame_count, Policy policy, int window, double threshold,
             RunResult *out);
void free_result(RunResult *r);

/* ---------- output files (output.c) ---------- */

void format_number(double value, char *out, size_t size);
int make_dirs(const char *path);
void write_summary_header(FILE *f);
void write_summary_row(FILE *f, const Summary *s);
int save_run(const RunResult *r, const char *dir, const char *trace_path);
void print_summary(const RunResult *r);
void print_steps(FILE *f, const RunResult *r);

/* ---------- command line (cli.c) ---------- */

int cli_main(int argc, char **argv);
extern int cli_quiet;

#endif
