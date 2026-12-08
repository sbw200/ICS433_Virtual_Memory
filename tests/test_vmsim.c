/* Automated tests for vmsim. Build and run with "make test" (or see README).
 * Each test is listed in TESTS at the bottom with its group:
 *   A = analysis (working sets, warnings), E = engine and policies, C = files and command line
 * and its category: NORMAL, BOUNDARY or ERROR. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../src/vmsim.h"

static int failures;

#define CHECK(cond) do { \
        if (!(cond)) { \
            printf("      failed at line %d: %s\n", __LINE__, #cond); \
            failures++; \
        } \
    } while (0)

static const Policy POLICIES[3] = {FIFO, LRU, CLOCK};
#define TMP "tests/tmp"

/* ---------- helpers ---------- */

/* Builds a trace from text such as "1,0,W 2,0,R". */
static Trace make_trace(const char *spec)
{
    Trace t;
    int pid, page, used;
    char op;
    trace_init(&t);
    while (sscanf(spec, " %d,%d,%c%n", &pid, &page, &op, &used) == 3) {
        trace_add(&t, pid, page, op);
        spec += used;
    }
    return t;
}

/* Process 1 reading the given pages. */
static Trace reads(const int *pages, int n)
{
    Trace t;
    int i;
    trace_init(&t);
    for (i = 0; i < n; i++)
        trace_add(&t, 1, pages[i], 'R');
    return t;
}

static RunResult run(const Trace *t, int frames, Policy p)
{
    RunResult r;
    int status = simulate(t, frames, p, DEFAULT_WINDOW, DEFAULT_THRESHOLD, &r);
    CHECK(status == 0);
    return r;
}

static int counts_are(const RunResult *r, long hits, long faults, long eviction, long completion)
{
    const Counters *c = &r->summary.total;
    return c->hits == hits && c->faults == faults && c->eviction_writebacks == eviction
           && c->completion_flushes == completion && c->page_ins == faults
           && r->summary.final_occupied_frames == 0;
}

static WorkingSets new_ws(int frames, int window, double threshold, int process_count)
{
    WorkingSets ws;
    int pids[2] = {1, 2};
    CHECK(ws_init(&ws, frames, window, threshold, pids, process_count) == 0);
    return ws;
}

static int warning_of(WorkingSets *ws, int pid)
{
    return ws_find(ws, pid)->warning;
}

static int cli(const char *line)
{
    char buffer[1024], *argv[64];
    int argc = 0;
    char *word;
    snprintf(buffer, sizeof buffer, "vmsim %s", line);
    for (word = strtok(buffer, " "); word && argc < 64; word = strtok(NULL, " "))
        argv[argc++] = word;
    return cli_main(argc, argv);
}

static void write_file(const char *path, const char *text)
{
    FILE *f = fopen(path, "wb");
    fputs(text, f);
    fclose(f);
}

static char *read_file(const char *path)
{
    static char text[200000];
    FILE *f = fopen(path, "rb");
    size_t n;
    text[0] = '\0';
    if (f == NULL)
        return text;
    n = fread(text, 1, sizeof text - 1, f);
    text[n] = '\0';
    fclose(f);
    return text;
}

static int file_exists(const char *path)
{
    FILE *f = fopen(path, "rb");
    if (f)
        fclose(f);
    return f != NULL;
}

static int read_ok(const char *text)
{
    Trace t;
    int status;
    write_file(TMP "/input.csv", text);
    status = read_trace(TMP "/input.csv", &t);
    trace_free(&t);
    return status == 0;
}

static int same_trace(const Trace *a, const Trace *b)
{
    int i;
    if (a->count != b->count)
        return 0;
    for (i = 0; i < a->count; i++)
        if (a->refs[i].pid != b->refs[i].pid || a->refs[i].page != b->refs[i].page
            || a->refs[i].op != b->refs[i].op)
            return 0;
    return 1;
}

/* A random trace for the oracle tests. */
static Trace random_trace(uint32_t seed, int n, int processes, int pages, int writes)
{
    Rng rng;
    Trace t;
    int i;
    rng_seed(&rng, seed);
    trace_init(&t);
    for (i = 0; i < n; i++) {
        int pid = 1 + rng_below(&rng, processes);
        int page = rng_below(&rng, pages);
        char op = writes && rng_below(&rng, 2) ? 'W' : 'R';
        trace_add(&t, pid, page, op);
    }
    return t;
}

static int last_index_of(const Trace *t, int pid)
{
    int i, last = -1;
    for (i = 0; i < t->count; i++)
        if (t->refs[i].pid == pid)
            last = i;
    return last;
}

/* ================= A: working sets and warnings ================= */

static void test_nineteen_vs_twenty_references(void)
{
    WorkingSets a = new_ws(1, 20, 0.5, 1);
    int i;
    for (i = 0; i < 19; i++)
        ws_record(&a, 1, i, 1);
    ws_evaluate(&a, 19, STAGE_REFERENCE);
    CHECK(!warning_of(&a, 1));
    ws_record(&a, 1, 19, 1);
    ws_evaluate(&a, 20, STAGE_REFERENCE);
    CHECK(warning_of(&a, 1));
    ws_free(&a);
}

static void test_demand_equal_vs_greater_than_frames(void)
{
    int frames[2] = {2, 1}, expected[2] = {0, 1}, k, i;
    for (k = 0; k < 2; k++) {
        WorkingSets a = new_ws(frames[k], 20, 0.5, 1);
        for (i = 0; i < 20; i++)
            ws_record(&a, 1, i % 2, 1);
        CHECK(ws_evaluate(&a, 20, STAGE_REFERENCE) == 2);
        CHECK(warning_of(&a, 1) == expected[k]);
        ws_free(&a);
    }
}

static void test_fault_threshold_below_vs_equal(void)
{
    int faults[2] = {9, 10}, expected[2] = {0, 1}, k, i;
    for (k = 0; k < 2; k++) {
        WorkingSets a = new_ws(1, 20, 0.5, 1);
        for (i = 0; i < 20; i++)
            ws_record(&a, 1, i % 2, i < faults[k]);
        ws_evaluate(&a, 20, STAGE_REFERENCE);
        CHECK(warning_of(&a, 1) == expected[k]);
        ws_free(&a);
    }
}

static void test_windows_are_per_process(void)
{
    WorkingSets a = new_ws(1, 20, 0.5, 2);
    int i;
    for (i = 0; i < 19; i++)
        ws_record(&a, 1, i, 1);
    for (i = 0; i < 40; i++)
        ws_record(&a, 2, i, 1);
    ws_evaluate(&a, 59, STAGE_REFERENCE);
    CHECK(ws_find(&a, 1)->count == 19);
    CHECK(!warning_of(&a, 1));
    CHECK(warning_of(&a, 2));
    ws_free(&a);
}

static void test_cleanup_clears_other_process_warning(void)
{
    WorkingSets a = new_ws(3, 20, 0.5, 2);
    int p, i;
    for (p = 1; p <= 2; p++)
        for (i = 0; i < 20; i++)
            ws_record(&a, p, i % 2, 1);
    CHECK(ws_evaluate(&a, 40, STAGE_REFERENCE) == 4);
    CHECK(warning_of(&a, 1) && warning_of(&a, 2));
    ws_finish(&a, 2);
    CHECK(ws_evaluate(&a, 40, STAGE_CLEANUP) == 2);
    CHECK(!warning_of(&a, 1) && !warning_of(&a, 2));
    CHECK(a.transition_count == 4);
    CHECK(a.transitions[3].stage == STAGE_CLEANUP);
    ws_free(&a);
}

static void test_new_process_can_enable_other_warning(void)
{
    WorkingSets a = new_ws(2, 20, 0.5, 2);
    int i;
    for (i = 0; i < 20; i++)
        ws_record(&a, 1, i % 2, 1);
    ws_evaluate(&a, 20, STAGE_REFERENCE);
    CHECK(!warning_of(&a, 1));
    ws_record(&a, 2, 0, 1);
    ws_evaluate(&a, 21, STAGE_REFERENCE);
    CHECK(warning_of(&a, 1));
    CHECK(!warning_of(&a, 2));
    ws_free(&a);
}

static void test_only_transitions_logged(void)
{
    WorkingSets a = new_ws(1, 20, 0.5, 1);
    int i;
    for (i = 0; i < 20; i++)
        ws_record(&a, 1, i % 2, 1);
    for (i = 20; i < 25; i++)
        ws_evaluate(&a, i, STAGE_REFERENCE);
    CHECK(a.transition_count == 1);
    ws_free(&a);
}

static void test_defaults_match_proposal(void)
{
    CHECK(DEFAULT_WINDOW == 20);
    CHECK(DEFAULT_THRESHOLD == 0.50);
}

static void test_custom_window_size(void)
{
    WorkingSets a = new_ws(1, 5, 0.5, 1);
    int i;
    for (i = 0; i < 4; i++)
        ws_record(&a, 1, i, 1);
    ws_evaluate(&a, 4, STAGE_REFERENCE);
    CHECK(!warning_of(&a, 1));
    ws_record(&a, 1, 4, 1);
    ws_evaluate(&a, 5, STAGE_REFERENCE);
    CHECK(warning_of(&a, 1));
    for (i = 0; i < 10; i++)
        ws_record(&a, 1, 0, 0);
    CHECK(working_set_size(ws_find(&a, 1)) == 1);
    CHECK(ws_find(&a, 1)->count == 5);
    ws_free(&a);
}

static void test_custom_threshold(void)
{
    /* 15 faults of 20 = 0.75: warns at threshold 0.75 but not at 0.80. */
    double limits[2] = {0.75, 0.80};
    int expected[2] = {1, 0}, k, i;
    for (k = 0; k < 2; k++) {
        WorkingSets a = new_ws(1, 20, limits[k], 1);
        for (i = 0; i < 20; i++)
            ws_record(&a, 1, i % 2, i < 15);
        ws_evaluate(&a, 20, STAGE_REFERENCE);
        CHECK(warning_of(&a, 1) == expected[k]);
        ws_free(&a);
    }
}

static void test_invalid_analysis_settings(void)
{
    int windows[6] = {0, -1, 20, 20, 20, 20};
    double limits[6] = {0.5, 0.5, 0, 1.5, -0.1, NAN};
    int pid = 1, k;
    for (k = 0; k < 6; k++) {
        WorkingSets a;
        CHECK(ws_init(&a, 1, windows[k], limits[k], &pid, 1) == -1);
    }
}

static void test_working_set_forgets_old_pages(void)
{
    WorkingSets a = new_ws(4, 20, 0.5, 1);
    int i;
    for (i = 0; i < 20; i++)
        ws_record(&a, 1, i, 1);
    for (i = 0; i < 20; i++)
        ws_record(&a, 1, i % 2, 0);
    ws_evaluate(&a, 40, STAGE_REFERENCE);
    CHECK(working_set_size(ws_find(&a, 1)) == 2);
    CHECK(window_fault_rate(ws_find(&a, 1)) == 0);
    ws_free(&a);
}

/* ================= E: engine and policies ================= */

static void test_one_frame_clean_evictions(void)
{
    int pages[3] = {0, 1, 0}, k;
    Trace t = reads(pages, 3);
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 1, POLICIES[k]);
        CHECK(counts_are(&r, 0, 3, 0, 0));
        free_result(&r);
    }
    trace_free(&t);
}

static void test_repeated_page_dirty_preserved_on_read(void)
{
    Trace t = make_trace("1,0,R 1,0,W 1,0,R");
    int k;
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 1, POLICIES[k]);
        CHECK(counts_are(&r, 2, 1, 0, 1));
        CHECK(r.events[2].frames[0].dirty);
        free_result(&r);
    }
    trace_free(&t);
}

static void test_dirty_eviction(void)
{
    Trace t = make_trace("1,0,W 1,1,R");
    int k;
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 1, POLICIES[k]);
        CHECK(counts_are(&r, 0, 2, 1, 0));
        free_result(&r);
    }
    trace_free(&t);
}

static void test_multiple_writes_only_one_writeback(void)
{
    Trace t = make_trace("1,0,W 1,0,W 1,0,W 1,0,W 1,1,R");
    RunResult r = run(&t, 1, FIFO);
    CHECK(counts_are(&r, 3, 2, 1, 0));
    free_result(&r);
    trace_free(&t);
}

static void test_fifo_vs_lru(void)
{
    int pages[5] = {0, 1, 0, 2, 0};
    Trace t = reads(pages, 5);
    RunResult fifo = run(&t, 2, FIFO), lru = run(&t, 2, LRU);
    CHECK(counts_are(&fifo, 1, 4, 0, 0));
    CHECK(counts_are(&lru, 2, 3, 0, 0));
    free_result(&fifo);
    free_result(&lru);
    trace_free(&t);
}

static void test_clock_bits_and_hand(void)
{
    int pages[5] = {0, 1, 0, 2, 1};
    Trace t = reads(pages, 5);
    RunResult r = run(&t, 2, CLOCK);
    const Event *before = &r.events[2], *after = &r.events[3];
    CHECK(counts_are(&r, 2, 3, 0, 0));
    CHECK(before->hand == 0);
    CHECK(before->frames[0].referenced == 1 && before->frames[1].referenced == 1);
    CHECK(after->victim_page == 0);
    CHECK(after->hand == 1);
    CHECK(after->frames[0].referenced == 1 && after->frames[1].referenced == 0);
    CHECK(r.events[4].frames[1].referenced == 1);
    free_result(&r);
    trace_free(&t);
}

static void test_separate_page_identities(void)
{
    Trace t = make_trace("1,0,R 2,0,R 1,0,R 2,0,R");
    int k;
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 2, POLICIES[k]);
        CHECK(counts_are(&r, 2, 2, 0, 0));
        CHECK(r.counts[0].faults == 1 && r.counts[1].faults == 1);
        free_result(&r);
    }
    trace_free(&t);
}

static void test_completion_frees_before_next_process(void)
{
    Trace t = make_trace("1,0,W 2,0,R");
    int k;
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 1, POLICIES[k]);
        CHECK(counts_are(&r, 0, 2, 0, 1));
        CHECK(r.events[0].freed_count == 1 && r.events[0].freed[0] == 0);
        CHECK(r.events[1].victim_pid == 0);
        CHECK(r.events[0].demand_post == 0);
        free_result(&r);
    }
    trace_free(&t);
}

static void test_writeback_attributed_to_page_owner(void)
{
    Trace t = make_trace("1,0,W 2,0,R 1,1,R 2,0,R");
    RunResult r = run(&t, 1, FIFO);
    CHECK(r.counts[0].eviction_writebacks == 1);
    CHECK(r.counts[1].eviction_writebacks == 0);
    CHECK(r.events[1].victim_pid == 1);
    free_result(&r);
    trace_free(&t);
}

static void test_clock_hand_retained_and_lowest_free_frame(void)
{
    Trace t = make_trace("1,0,R 2,0,R 1,1,R 2,1,R 2,0,R");
    RunResult r = run(&t, 3, CLOCK);
    CHECK(r.events[2].freed_count == 2 && r.events[2].freed[0] == 0 && r.events[2].freed[1] == 2);
    CHECK(r.events[3].frame == 0);
    CHECK(r.events[3].hand == 1);
    free_result(&r);
    trace_free(&t);
}

static void test_clock_cleanup_does_not_reset_hand(void)
{
    Trace t = make_trace("1,0,R 2,0,R 1,0,R 2,0,R");
    RunResult r = run(&t, 3, CLOCK);
    CHECK(r.events[2].hand == 2);
    CHECK(r.events[3].hand == 2);
    free_result(&r);
    trace_free(&t);
}

static void test_empty_trace(void)
{
    Trace t;
    int k;
    trace_init(&t);
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 2, POLICIES[k]);
        CHECK(counts_are(&r, 0, 0, 0, 0));
        CHECK(r.summary.total.references == 0);
        CHECK(r.event_count == 0);
        free_result(&r);
    }
}

static void test_invalid_frame_counts(void)
{
    int frames[2] = {0, -1}, k;
    Trace t;
    trace_init(&t);
    for (k = 0; k < 2; k++) {
        RunResult r;
        CHECK(simulate(&t, frames[k], FIFO, DEFAULT_WINDOW, DEFAULT_THRESHOLD, &r) == -1);
        free_result(&r);
    }
}

static void test_invalid_policy(void)
{
    Policy p;
    CHECK(parse_policy("random", &p) == -1);
    CHECK(parse_policy("FIFO", &p) == -1);
    CHECK(parse_policy("lru", &p) == 0 && p == LRU);
}

static void test_invalid_reference(void)
{
    const char *bad[3] = {"0,0,R", "1,-1,R", "1,0,r"};
    int k;
    for (k = 0; k < 3; k++) {
        Trace t = make_trace(bad[k]);
        RunResult r;
        CHECK(t.count == 1);
        CHECK(simulate(&t, 1, FIFO, DEFAULT_WINDOW, DEFAULT_THRESHOLD, &r) == -1);
        free_result(&r);
        trace_free(&t);
    }
}

static void test_fifo_anomaly(void)
{
    Trace t;
    RunResult three, four;
    anomaly(&t);
    three = run(&t, 3, FIFO);
    four = run(&t, 4, FIFO);
    CHECK(counts_are(&three, 3, 9, 0, 0));
    CHECK(counts_are(&four, 2, 10, 0, 0));
    free_result(&three);
    free_result(&four);
    trace_free(&t);
}

static void test_utilization_sampled_before_cleanup(void)
{
    int pages[2] = {0, 1};
    Trace t = reads(pages, 2);
    RunResult r = run(&t, 4, FIFO);
    CHECK(r.summary.mean_utilization == 0.375);
    CHECK(r.summary.peak_utilization == 0.5);
    CHECK(r.events[1].occupied_post == 0);
    free_result(&r);
    trace_free(&t);
}

static void test_rates_weighted_by_counts(void)
{
    Trace t = make_trace("1,0,R 1,0,R 1,0,R 1,0,R 1,0,R 1,0,R 1,0,R 1,0,R 1,0,R 2,0,R");
    RunResult r = run(&t, 2, LRU);
    double rate = (double)r.summary.total.faults / r.summary.total.references;
    double average = ((double)r.counts[0].faults / r.counts[0].references
                      + (double)r.counts[1].faults / r.counts[1].references) / 2;
    CHECK(rate == 0.2);
    CHECK(rate != average);
    free_result(&r);
    trace_free(&t);
}

static void test_runs_reset_all_state(void)
{
    Trace a, b = make_trace("1,8,R 1,9,R 1,8,R");
    int k, i;
    anomaly(&a);
    for (k = 0; k < 3; k++) {
        RunResult first = run(&a, 3, POLICIES[k]), other = run(&b, 1, POLICIES[k]);
        RunResult again = run(&a, 3, POLICIES[k]);
        CHECK(first.summary.total.faults == again.summary.total.faults);
        CHECK(first.summary.total.hits == again.summary.total.hits);
        for (i = 0; i < first.event_count; i++)
            CHECK(first.events[i].frame == again.events[i].frame
                  && first.events[i].victim_page == again.events[i].victim_page
                  && first.events[i].hand == again.events[i].hand);
        free_result(&first);
        free_result(&other);
        free_result(&again);
    }
    trace_free(&a);
    trace_free(&b);
}

static void test_phase_change_recovery(void)
{
    Trace t;
    int k, i;
    phase_change(&t);
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 4, POLICIES[k]);
        int early = 0, middle = 1, late = 0;
        for (i = 0; i < 80; i++) early |= r.events[i].warning_pre;
        for (i = 100; i < 240; i++) middle &= r.events[i].warning_pre;
        for (i = 260; i < 320; i++) late |= r.events[i].warning_pre;
        CHECK(!early);
        CHECK(middle);
        CHECK(r.events[259].procs[0].working_set == 2);
        CHECK(!r.events[259].warning_pre);
        CHECK(!late);
        free_result(&r);
    }
    trace_free(&t);
}

/* Independent FIFO/LRU model: a list of (pid, page) keys, oldest or least recent first. */
static long list_model_faults(const Trace *t, int frames, int lru)
{
    int keys_pid[16], keys_page[16], n = 0, i, j, k;
    long faults = 0;
    for (i = 0; i < t->count; i++) {
        const Ref *ref = &t->refs[i];
        int found = -1;
        for (j = 0; j < n; j++)
            if (keys_pid[j] == ref->pid && keys_page[j] == ref->page)
                found = j;
        if (found >= 0 && lru) {          /* move to the end */
            for (k = found; k < n - 1; k++) {
                keys_pid[k] = keys_pid[k + 1];
                keys_page[k] = keys_page[k + 1];
            }
            keys_pid[n - 1] = ref->pid;
            keys_page[n - 1] = ref->page;
        } else if (found < 0) {
            faults++;
            if (n == frames) {             /* drop the first one */
                for (k = 0; k < n - 1; k++) {
                    keys_pid[k] = keys_pid[k + 1];
                    keys_page[k] = keys_page[k + 1];
                }
                n--;
            }
            keys_pid[n] = ref->pid;
            keys_page[n] = ref->page;
            n++;
        }
        if (i == last_index_of(t, ref->pid)) {   /* process finished: remove its keys */
            for (j = 0, k = 0; j < n; j++)
                if (keys_pid[j] != ref->pid) {
                    keys_pid[k] = keys_pid[j];
                    keys_page[k] = keys_page[j];
                    k++;
                }
            n = k;
        }
    }
    return faults;
}

static void test_against_independent_fifo_lru_oracle(void)
{
    int frames[4] = {1, 2, 4, 8}, seed, f, lru;
    for (seed = 0; seed < 12; seed++) {
        Trace t = random_trace((uint32_t)seed, 90, 3, 7, 0);
        for (f = 0; f < 4; f++)
            for (lru = 0; lru <= 1; lru++) {
                RunResult r = run(&t, frames[f], lru ? LRU : FIFO);
                CHECK(r.summary.total.faults == list_model_faults(&t, frames[f], lru));
                free_result(&r);
            }
        trace_free(&t);
    }
}

static void test_randomized_accounting_for_all_policies(void)
{
    Trace t = random_trace(23, 150, 4, 9, 1);
    int frames[3] = {1, 3, 8}, k, f, i;
    long writes = 0;
    for (i = 0; i < t.count; i++)
        writes += t.refs[i].op == 'W';
    for (k = 0; k < 3; k++)
        for (f = 0; f < 3; f++) {
            RunResult r = run(&t, frames[f], POLICIES[k]);
            long faults = 0;
            CHECK(r.summary.total.references == t.count);
            for (i = 0; i < r.process_count; i++)
                faults += r.counts[i].faults;
            CHECK(faults == r.summary.total.faults);
            CHECK(r.summary.total.eviction_writebacks + r.summary.total.completion_flushes <= writes);
            for (i = 0; i < r.event_count; i++)
                CHECK(r.events[i].occupied <= frames[f]);
            free_result(&r);
        }
    trace_free(&t);
}

/* Independent second-chance model, written without the engine's code. */
static long clock_model_faults(const Trace *t, int frames)
{
    int slot_pid[8] = {0}, slot_page[8], bits[8] = {0}, hand = 0, i, j;
    long faults = 0;
    for (i = 0; i < t->count; i++) {
        const Ref *ref = &t->refs[i];
        int found = -1, target = -1;
        for (j = 0; j < frames; j++)
            if (slot_pid[j] == ref->pid && slot_page[j] == ref->page)
                found = j;
        if (found >= 0) {
            bits[found] = 1;
        } else {
            faults++;
            for (j = 0; j < frames && target < 0; j++)
                if (slot_pid[j] == 0)
                    target = j;
            if (target < 0) {
                while (bits[hand]) {
                    bits[hand] = 0;
                    hand = (hand + 1) % frames;
                }
                target = hand;
            }
            slot_pid[target] = ref->pid;
            slot_page[target] = ref->page;
            bits[target] = 1;
            hand = (target + 1) % frames;
        }
        if (i == last_index_of(t, ref->pid))
            for (j = 0; j < frames; j++)
                if (slot_pid[j] == ref->pid)
                    slot_pid[j] = bits[j] = 0;
    }
    return faults;
}

static void test_against_independent_clock_oracle(void)
{
    int frames[4] = {1, 2, 4, 8}, seed, f;
    for (seed = 0; seed < 12; seed++) {
        Trace t = random_trace((uint32_t)(100 + seed), 90, 3, 7, 0);
        for (f = 0; f < 4; f++) {
            RunResult r = run(&t, frames[f], CLOCK);
            CHECK(r.summary.total.faults == clock_model_faults(&t, frames[f]));
            free_result(&r);
        }
        trace_free(&t);
    }
}

static void test_default_settings_recorded(void)
{
    Trace t;
    RunResult r;
    anomaly(&t);
    r = run(&t, 3, FIFO);
    CHECK(r.summary.window == 20 && r.summary.threshold == 0.5);
    free_result(&r);
    trace_free(&t);
}

static int first_warning(const RunResult *r)
{
    int i;
    for (i = 0; i < r->event_count; i++)
        if (r->events[i].warning_pre)
            return r->events[i].step;
    return -1;
}

static void test_window_changes_warning_but_not_replacement(void)
{
    Trace t;
    RunResult base, shorter;
    phase_change(&t);
    base = run(&t, 4, LRU);
    CHECK(simulate(&t, 4, LRU, 10, 0.5, &shorter) == 0);
    CHECK(base.summary.total.faults == shorter.summary.total.faults);
    CHECK(first_warning(&shorter) < first_warning(&base));
    free_result(&base);
    free_result(&shorter);
    trace_free(&t);
}

static void test_invalid_settings_rejected(void)
{
    int windows[3] = {0, 20, 20}, k;
    double limits[3] = {0.5, 0, 2};
    Trace t;
    anomaly(&t);
    for (k = 0; k < 3; k++) {
        RunResult r;
        CHECK(simulate(&t, 3, FIFO, windows[k], limits[k], &r) == -1);
        free_result(&r);
    }
    trace_free(&t);
}

static WorkloadSettings skewed_settings(void)
{
    WorkloadSettings s;
    memset(&s, 0, sizeof s);
    s.process_count = 2;
    s.skewed = 1;
    s.counts[0] = 40; s.counts[1] = 30;
    s.hot[0] = 2; s.hot[1] = 3;
    s.cold[0] = 5; s.cold[1] = 0;
    s.hot_probability = 0.7;
    s.write_probability = 0.3;
    s.seed = 4;
    return s;
}

static void test_reproducible_and_in_range(void)
{
    WorkloadSettings s = skewed_settings();
    Trace a, b, c;
    int i, ok1 = 1, ok2 = 1;
    make_workload(&s, &a);
    make_workload(&s, &b);
    s.seed = 5;
    make_workload(&s, &c);
    CHECK(same_trace(&a, &b));
    CHECK(!same_trace(&a, &c));
    CHECK(a.count == 70);
    for (i = 0; i < a.count; i++) {
        if (a.refs[i].pid == 1 && a.refs[i].page >= 7) ok1 = 0;
        if (a.refs[i].pid == 2 && a.refs[i].page >= 3) ok2 = 0;
    }
    CHECK(ok1 && ok2);
    trace_free(&a);
    trace_free(&b);
    trace_free(&c);
}

static void test_hot_probability_endpoints(void)
{
    WorkloadSettings s;
    Trace hot, cold;
    int i, all_hot = 1, all_cold = 1;
    memset(&s, 0, sizeof s);
    s.process_count = 1;
    s.skewed = 1;
    s.counts[0] = 50;
    s.hot[0] = 2;
    s.cold[0] = 6;
    s.write_probability = 0.3;
    s.seed = 11;
    s.hot_probability = 1;
    make_workload(&s, &hot);
    s.hot_probability = 0;
    make_workload(&s, &cold);
    for (i = 0; i < 50; i++) {
        if (hot.refs[i].page >= 2) all_hot = 0;
        if (cold.refs[i].page < 2 || cold.refs[i].page >= 8) all_cold = 0;
    }
    CHECK(all_hot);
    CHECK(all_cold);
    trace_free(&hot);
    trace_free(&cold);
}

static void test_invalid_settings(void)
{
    WorkloadSettings s;
    Trace t;
    s = skewed_settings(); s.process_count = 0;       CHECK(make_workload(&s, &t) == -1);
    s = skewed_settings(); s.hot[0] = 0;              CHECK(make_workload(&s, &t) == -1);
    s = skewed_settings(); s.cold[0] = -1;            CHECK(make_workload(&s, &t) == -1);
    s = skewed_settings(); s.counts[1] = 0;           CHECK(make_workload(&s, &t) == -1);
    s = skewed_settings(); s.hot_probability = 1.5;   CHECK(make_workload(&s, &t) == -1);
}

static void test_policies_differ_on_skewed_workload(void)
{
    Trace t;
    char json[2048];
    long faults[3];
    int k;
    preset("skewed", 11, 0.30, &t, json, sizeof json);
    for (k = 0; k < 3; k++) {
        RunResult r = run(&t, 12, POLICIES[k]);
        faults[k] = r.summary.total.faults;
        free_result(&r);
    }
    /* Recency-aware policies exploit the hot set; FIFO ignores reuse. */
    CHECK(faults[1] < faults[2]);
    CHECK(faults[2] < faults[0]);
    trace_free(&t);
}

/* ================= C: files and command line ================= */

static void test_header_only(void)
{
    Trace t;
    write_file(TMP "/input.csv", "pid,page,op\n");
    CHECK(read_trace(TMP "/input.csv", &t) == 0 && t.count == 0);
    trace_free(&t);
}

static void test_missing_wrong_headers(void)
{
    CHECK(!read_ok(""));
    CHECK(!read_ok("PID,page,op\n"));
    CHECK(!read_ok("pid,page,op,extra\n"));
    CHECK(!read_ok("1,0,R\n"));
}

static void test_invalid_rows(void)
{
    const char *rows[12] = {"\n", "1,0\n", "1,0,R,extra\n", "0,0,R\n", "-1,0,R\n", "1,-1,R\n",
                            "1,0,X\n", "1,0,r\n", "1.5,0,R\n", "1, 0,R\n", "one,0,R\n", "1,0,\"R\n"};
    char text[64];
    int k;
    for (k = 0; k < 12; k++) {
        snprintf(text, sizeof text, "pid,page,op\n%s", rows[k]);
        CHECK(!read_ok(text));
    }
}

static void test_csv_roundtrip(void)
{
    Trace a = make_trace("1,0,R 2,7,W"), b;
    CHECK(write_trace(TMP "/trace.csv", &a) == 0);
    CHECK(read_trace(TMP "/trace.csv", &b) == 0);
    CHECK(same_trace(&a, &b));
    trace_free(&a);
    trace_free(&b);
}

static WorkloadSettings cyclic_settings(int c1, int c2, int p1, int p2, double write_p, uint32_t seed)
{
    WorkloadSettings s;
    memset(&s, 0, sizeof s);
    s.process_count = c2 ? 2 : 1;
    s.counts[0] = c1; s.counts[1] = c2;
    s.hot[0] = p1; s.hot[1] = p2;
    s.write_probability = write_p;
    s.seed = seed;
    return s;
}

static void test_generator_reproducible(void)
{
    WorkloadSettings s = cyclic_settings(30, 20, 2, 4, 0.3, 11);
    Trace a, b, c;
    make_workload(&s, &a);
    make_workload(&s, &b);
    s.seed = 12;
    make_workload(&s, &c);
    CHECK(same_trace(&a, &b));
    CHECK(!same_trace(&a, &c));
    trace_free(&a);
    trace_free(&b);
    trace_free(&c);
}

static void test_generator_unequal_lifetimes(void)
{
    WorkloadSettings s = cyclic_settings(2, 4, 2, 3, 0, 11);
    Trace t;
    int expected[6] = {1, 2, 1, 2, 2, 2}, i, ok = 1;
    make_workload(&s, &t);
    CHECK(t.count == 6);
    for (i = 0; i < t.count && i < 6; i++)
        if (t.refs[i].pid != expected[i] || t.refs[i].op != 'R')
            ok = 0;
    CHECK(ok);
    trace_free(&t);

    s = cyclic_settings(3, 0, 2, 0, 1, 11);
    make_workload(&s, &t);
    for (i = 0, ok = 1; i < t.count; i++)
        if (t.refs[i].op != 'W')
            ok = 0;
    CHECK(ok);
    trace_free(&t);
}

static void test_generator_invalid_settings(void)
{
    WorkloadSettings s;
    Trace t;
    s = cyclic_settings(2, 0, 2, 0, 0.3, 11); s.process_count = 0; CHECK(make_workload(&s, &t) == -1);
    s = cyclic_settings(2, 0, 0, 0, 0.3, 11);                      CHECK(make_workload(&s, &t) == -1);
    s = cyclic_settings(0, 0, 2, 0, 0.3, 11);                      CHECK(make_workload(&s, &t) == -1);
    s = cyclic_settings(2, 0, 2, 0, 1.1, 11);                      CHECK(make_workload(&s, &t) == -1);
    CHECK(cli("generate --workload custom --counts 2 3 --pages 2 --out " TMP "/x.csv") == 2);
}

static void test_cli_run_writes_outputs(void)
{
    const char *names[6] = {"events.csv", "warnings.csv", "processes.csv", "summary.csv",
                            "pressure.csv", "trace.txt"};
    char path[256];
    int k;
    write_file(TMP "/input.csv", "pid,page,op\n1,0,W\n1,1,R\n");
    CHECK(cli("run --trace " TMP "/input.csv --frames 1 --policy fifo --out " TMP "/output") == 0);
    CHECK(strstr(read_file(TMP "/output/summary.json"), "\"eviction_writebacks\": 1,") != NULL);
    for (k = 0; k < 6; k++) {
        snprintf(path, sizeof path, TMP "/output/%s", names[k]);
        CHECK(file_exists(path));
    }
}

static void test_invalid_trace_creates_no_partial_output(void)
{
    write_file(TMP "/bad.csv", "pid,page,op\n1,0,R\n1,1,X\n");
    CHECK(cli("run --trace " TMP "/bad.csv --frames 2 --policy lru --out " TMP "/never_created") == 2);
    CHECK(!file_exists(TMP "/never_created/summary.csv"));
}

static void test_cli_rejects_invalid_frames(void)
{
    CHECK(cli("run --trace unused.csv --frames 0 --policy fifo") == 2);
    CHECK(cli("run --trace unused.csv --frames -2 --policy fifo") == 2);
    CHECK(cli("run --trace unused.csv --frames 1.5 --policy fifo") == 2);
}

static void test_cli_generate_custom_metadata(void)
{
    Trace t;
    CHECK(cli("generate --workload custom --counts 3 5 --pages 2 4 --out " TMP "/custom.csv") == 0);
    CHECK(read_trace(TMP "/custom.csv", &t) == 0 && t.count == 8);
    CHECK(strstr(read_file(TMP "/custom.json"), "\"seed\": 11") != NULL);
    trace_free(&t);
}

static void test_cli_generate_extension_validation(void)
{
    CHECK(cli("generate --workload phase --out " TMP "/wrong.json") == 2);
}

static void test_empty_run_files(void)
{
    write_file(TMP "/empty.csv", "pid,page,op\n");
    CHECK(cli("run --trace " TMP "/empty.csv --frames 2 --policy clock --out " TMP "/empty_run") == 0);
    CHECK(strstr(read_file(TMP "/empty_run/summary.csv"), "N/A") != NULL);
    CHECK(strncmp(read_file(TMP "/empty_run/events.csv"), "step,pid,page", 13) == 0);
}

static void test_cli_generate_skewed_presets(void)
{
    Trace t;
    char *json;
    CHECK(cli("generate --workload skewed --out " TMP "/skewed.csv") == 0);
    CHECK(read_trace(TMP "/skewed.csv", &t) == 0 && t.count == 450);
    trace_free(&t);
    json = read_file(TMP "/skewed.json");
    CHECK(strstr(json, "\"workload\": \"skewed\"") != NULL);
    CHECK(strstr(json, "\"hot_probability\": 0.8,") != NULL);
    CHECK(cli("generate --workload custom-skewed --counts 10 6 --pages 2 3 --cold-pages 4 0 "
              "--hot-probability 0.5 --out " TMP "/custom_skewed.csv") == 0);
    CHECK(read_trace(TMP "/custom_skewed.csv", &t) == 0 && t.count == 16);
    trace_free(&t);
}

static void test_cli_custom_skewed_requires_cold_pages(void)
{
    CHECK(cli("generate --workload custom-skewed --counts 5 --pages 2 --out " TMP "/x.csv") == 2);
}

static void test_cli_window_and_threshold_recorded(void)
{
    char text[512] = "pid,page,op\n", *json, *steps;
    int i;
    for (i = 0; i < 12; i++)
        sprintf(text + strlen(text), "1,%d,R\n", i % 3);
    write_file(TMP "/input.csv", text);
    CHECK(cli("run --trace " TMP "/input.csv --frames 2 --policy lru --window 4 --threshold 0.75 "
              "--out " TMP "/output") == 0);
    json = read_file(TMP "/output/summary.json");
    CHECK(strstr(json, "\"window\": 4,") != NULL);
    CHECK(strstr(json, "\"fault_threshold\": 0.75,") != NULL);
    steps = strstr(json, "\"warning_reference_steps\": ");
    CHECK(steps != NULL && atoi(steps + 27) > 0);
}

static void test_cli_rejects_invalid_analysis_settings(void)
{
    const char *options[5] = {"--window 0", "--window x", "--threshold 0", "--threshold 1.5",
                              "--threshold abc"};
    char line[256];
    int k;
    for (k = 0; k < 5; k++) {
        snprintf(line, sizeof line, "run --trace unused.csv --frames 2 --policy fifo %s", options[k]);
        CHECK(cli(line) == 2);
    }
}

static void test_anomaly_detection_adjacent_sorted_counts(void)
{
    Trace t;
    anomaly(&t);
    write_trace(TMP "/anomaly.csv", &t);
    trace_free(&t);
    /* Frame counts given out of order: they are sorted, then neighbours are compared. */
    CHECK(cli("compare --trace " TMP "/anomaly.csv --frames 4 3 --out " TMP "/anomaly") == 0);
    CHECK(strstr(read_file(TMP "/anomaly/fifo_anomalies.json"),
                 "{\"smaller_frames\": 3, \"larger_frames\": 4, \"smaller_faults\": 9, \"larger_faults\": 10}") != NULL);
}

/* ================= test list and runner ================= */

typedef enum { NORMAL, BOUNDARY, ERROR } Category;

static const struct {
    char group;
    const char *name;
    Category category;
    void (*run)(void);
} TESTS[] = {
    {'A', "nineteen_vs_twenty_references", BOUNDARY, test_nineteen_vs_twenty_references},
    {'A', "demand_equal_vs_greater_than_frames", BOUNDARY, test_demand_equal_vs_greater_than_frames},
    {'A', "fault_threshold_below_vs_equal", BOUNDARY, test_fault_threshold_below_vs_equal},
    {'A', "windows_are_per_process", NORMAL, test_windows_are_per_process},
    {'A', "cleanup_clears_other_process_warning", NORMAL, test_cleanup_clears_other_process_warning},
    {'A', "new_process_can_enable_other_warning", NORMAL, test_new_process_can_enable_other_warning},
    {'A', "only_transitions_logged", NORMAL, test_only_transitions_logged},
    {'A', "defaults_match_proposal", NORMAL, test_defaults_match_proposal},
    {'A', "custom_window_size", BOUNDARY, test_custom_window_size},
    {'A', "custom_threshold", BOUNDARY, test_custom_threshold},
    {'A', "invalid_analysis_settings", ERROR, test_invalid_analysis_settings},
    {'A', "working_set_forgets_old_pages", NORMAL, test_working_set_forgets_old_pages},

    {'E', "one_frame_clean_evictions", BOUNDARY, test_one_frame_clean_evictions},
    {'E', "repeated_page_dirty_preserved_on_read", NORMAL, test_repeated_page_dirty_preserved_on_read},
    {'E', "dirty_eviction", NORMAL, test_dirty_eviction},
    {'E', "multiple_writes_only_one_writeback", NORMAL, test_multiple_writes_only_one_writeback},
    {'E', "fifo_vs_lru", NORMAL, test_fifo_vs_lru},
    {'E', "clock_bits_and_hand", NORMAL, test_clock_bits_and_hand},
    {'E', "separate_page_identities", NORMAL, test_separate_page_identities},
    {'E', "completion_frees_before_next_process", BOUNDARY, test_completion_frees_before_next_process},
    {'E', "writeback_attributed_to_page_owner", NORMAL, test_writeback_attributed_to_page_owner},
    {'E', "clock_hand_retained_and_lowest_free_frame", BOUNDARY, test_clock_hand_retained_and_lowest_free_frame},
    {'E', "clock_cleanup_does_not_reset_hand", BOUNDARY, test_clock_cleanup_does_not_reset_hand},
    {'E', "empty_trace", BOUNDARY, test_empty_trace},
    {'E', "invalid_frame_counts", ERROR, test_invalid_frame_counts},
    {'E', "invalid_policy", ERROR, test_invalid_policy},
    {'E', "invalid_reference", ERROR, test_invalid_reference},
    {'E', "fifo_anomaly", NORMAL, test_fifo_anomaly},
    {'E', "utilization_sampled_before_cleanup", BOUNDARY, test_utilization_sampled_before_cleanup},
    {'E', "rates_weighted_by_counts", NORMAL, test_rates_weighted_by_counts},
    {'E', "runs_reset_all_state", NORMAL, test_runs_reset_all_state},
    {'E', "phase_change_recovery", NORMAL, test_phase_change_recovery},
    {'E', "against_independent_fifo_lru_oracle", NORMAL, test_against_independent_fifo_lru_oracle},
    {'E', "randomized_accounting_for_all_policies", NORMAL, test_randomized_accounting_for_all_policies},
    {'E', "against_independent_clock_oracle", NORMAL, test_against_independent_clock_oracle},
    {'E', "default_settings_recorded", NORMAL, test_default_settings_recorded},
    {'E', "window_changes_warning_but_not_replacement", NORMAL, test_window_changes_warning_but_not_replacement},
    {'E', "invalid_settings_rejected", ERROR, test_invalid_settings_rejected},
    {'E', "reproducible_and_in_range", NORMAL, test_reproducible_and_in_range},
    {'E', "hot_probability_endpoints", BOUNDARY, test_hot_probability_endpoints},
    {'E', "invalid_settings", ERROR, test_invalid_settings},
    {'E', "policies_differ_on_skewed_workload", NORMAL, test_policies_differ_on_skewed_workload},

    {'C', "header_only", BOUNDARY, test_header_only},
    {'C', "missing_wrong_headers", ERROR, test_missing_wrong_headers},
    {'C', "invalid_rows", ERROR, test_invalid_rows},
    {'C', "csv_roundtrip", NORMAL, test_csv_roundtrip},
    {'C', "generator_reproducible", NORMAL, test_generator_reproducible},
    {'C', "generator_unequal_lifetimes", BOUNDARY, test_generator_unequal_lifetimes},
    {'C', "generator_invalid_settings", ERROR, test_generator_invalid_settings},
    {'C', "cli_run_writes_outputs", NORMAL, test_cli_run_writes_outputs},
    {'C', "invalid_trace_creates_no_partial_output", ERROR, test_invalid_trace_creates_no_partial_output},
    {'C', "cli_rejects_invalid_frames", ERROR, test_cli_rejects_invalid_frames},
    {'C', "cli_generate_custom_metadata", NORMAL, test_cli_generate_custom_metadata},
    {'C', "cli_generate_extension_validation", ERROR, test_cli_generate_extension_validation},
    {'C', "empty_run_files", BOUNDARY, test_empty_run_files},
    {'C', "cli_generate_skewed_presets", NORMAL, test_cli_generate_skewed_presets},
    {'C', "cli_custom_skewed_requires_cold_pages", ERROR, test_cli_custom_skewed_requires_cold_pages},
    {'C', "cli_window_and_threshold_recorded", NORMAL, test_cli_window_and_threshold_recorded},
    {'C', "cli_rejects_invalid_analysis_settings", ERROR, test_cli_rejects_invalid_analysis_settings},
    {'C', "anomaly_detection_adjacent_sorted_counts", NORMAL, test_anomaly_detection_adjacent_sorted_counts},
};

int main(void)
{
    static const char *CATEGORY_NAMES[3] = {"normal", "boundary", "error"};
    int total = (int)(sizeof TESTS / sizeof TESTS[0]);
    int passed = 0, by_category[3] = {0, 0, 0}, i;

    cli_quiet = 1;
    if (make_dirs(TMP) != 0) {
        printf("cannot create %s: %s\n", TMP, vm_error);
        return 1;
    }
    for (i = 0; i < total; i++) {
        int before = failures;
        TESTS[i].run();
        by_category[TESTS[i].category]++;
        if (failures == before)
            passed++;
        printf("%-4s %c: %-45s (%s)\n", failures == before ? "ok" : "FAIL", TESTS[i].group,
               TESTS[i].name, CATEGORY_NAMES[TESTS[i].category]);
    }
    printf("\n%d tests (%d normal, %d boundary, %d error): %d passed, %d failed\n", total,
           by_category[NORMAL], by_category[BOUNDARY], by_category[ERROR], passed, total - passed);
    return passed == total ? 0 : 1;
}
